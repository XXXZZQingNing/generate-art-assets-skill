"""RunningHub image / GIF generation and AI-app cutout.

Mirrors the photobooth client: Bearer auth against ``{base}/openapi/v2``,
submit to the model's path, poll ``/query`` until ``SUCCESS``, then download the
first result URL immediately (RunningHub result URLs expire in ~24h).
"""

import time
from math import gcd
from pathlib import Path

from .http_client import HttpClient
from .metadata import write_metadata
from . import provider_http as ph


# Fallback model -> submit path, used when the dispatcher does not pass ``path``.
NB21_T2I_MODEL = "rhart-image-n-nb21-official-text-to-image"
NB21_T2I_PATH = "rhart-image-n-nb21-official/text-to-image"
NB21_ASPECT_RATIOS = {
    "1:1",
    "16:9",
    "9:16",
    "4:3",
    "3:4",
    "3:2",
    "2:3",
    "5:4",
    "4:5",
    "21:9",
    "1:4",
    "4:1",
    "1:8",
    "8:1",
}
NB21_RESOLUTIONS = {"1k", "2k", "4k"}
NB21_THINKING_LEVELS = {"minimal", "medium", "high"}
NB21_MAX_PROMPT_LEN = 20000

MODEL_PATHS = {
    "rhart-image-g-2.5-official-token-flare-edit": "rhart-image-g-2.5-official-token/flare/edit",
    "rhart-image-g-2.5-official-token-sunburst-edit": "rhart-image-g-2.5-official-token/sunburst/edit",
    "rhart-image-g-2.5-flare-image-to-image": "rhart-image-g-2.5/flare/image-to-image",
    "dola-seedream-5.0-flash-image-to-image": "dola-Seedream-5.0-flash/image-to-image",
    "rhart-image-g-2.6-official-token-flare-edit": "rhart-image-g-2.6-official-token/flare/edit",
    NB21_T2I_MODEL: NB21_T2I_PATH,
    NB21_T2I_PATH: NB21_T2I_PATH,
}

CUTOUT_APP_ID = "1873566699474571266"


def is_nb21_t2i(model_or_path):
    text = (model_or_path or "").lower()
    return "rhart-image-n-nb21-official" in text and "text-to-image" in text


def _is_text_to_image(path):
    return (path or "").lower().rstrip("/").endswith("/text-to-image")


def _api(config):
    api = config.get("runninghub") or {}
    if not api.get("api_key"):
        raise RuntimeError("Missing runninghub.api_key in config")
    return api


def _root(api):
    return api.get("base_url", "https://www.runninghub.ai").rstrip("/") + "/openapi/v2"


def _headers(api):
    return {"Authorization": f"Bearer {api['api_key']}"}


def _ratio_from_size(size):
    parsed = _parse_size(size)
    if not parsed:
        return None
    width, height = parsed
    divisor = gcd(width, height) or 1
    return f"{width // divisor}:{height // divisor}"


def _parse_size(size):
    text = str(size or "").lower().strip()
    if "x" not in text:
        return None
    left, _, right = text.partition("x")
    if left.isdigit() and right.isdigit():
        return int(left), int(right)
    return None


def generate_image(
    prompt,
    target_path,
    config,
    http=None,
    model=None,
    path=None,
    gif=False,
    size=None,
    aspect_ratio=None,
    resolution=None,
    quality=None,
    background=None,
    output_format=None,
    frame_count=None,
    frame_duration_ms=None,
    complexity=None,
    thinking_level=None,
    image_url=None,
    image_file=None,
    image_urls=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=3,
    timeout_seconds=None,
    **kwargs,
):
    api = _api(config)
    params = api.get("params") or {}
    options = dict(provider_options or {})
    model = model or options.get("model") or api.get("image_model")
    if not model:
        raise RuntimeError("RunningHub requires a model id")
    path = path or options.get("path") or MODEL_PATHS.get(model)
    if not path:
        raise RuntimeError(f"Unknown RunningHub model path for {model}; pass --path or add it to catalog.json")
    gif = gif or bool(options.get("gif"))

    if is_nb21_t2i(path):
        prompt_text = str(prompt or "")
        if not prompt_text.strip() or len(prompt_text) > NB21_MAX_PROMPT_LEN:
            raise ValueError(
                f"RunningHub NB2.1 prompt length must be 1..{NB21_MAX_PROMPT_LEN}, got {len(prompt_text)}"
            )
        body = {"prompt": prompt_text}
        body.update(
            _nb21_t2i_fields(
                params=params,
                size=size or options.get("size"),
                aspect_ratio=aspect_ratio or options.get("aspect_ratio"),
                resolution=resolution or options.get("resolution"),
                thinking_level=(
                    thinking_level
                    if thinking_level is not None
                    else (options.get("thinking_level") if options.get("thinking_level") is not None else options.get("thinkingLevel"))
                ),
                webhook_url=kwargs.get("webhook_url") or options.get("webhook_url") or options.get("webhookUrl"),
            )
        )
    else:
        body = {"prompt": prompt}
        if not _is_text_to_image(path):
            images = list(image_urls or options.get("image_urls") or [])
            single = ph.to_input_url(image_url or options.get("image_url"), image_file or options.get("image_file"))
            if single:
                images.append(single)
            body["imageUrls"] = images
        body.update(
            _submit_fields(
                path=path,
                gif=gif,
                params=params,
                size=size or options.get("size"),
                aspect_ratio=aspect_ratio or options.get("aspect_ratio"),
                resolution=resolution or options.get("resolution"),
                quality=quality or options.get("quality"),
                background=background or options.get("background"),
                output_format=output_format or options.get("output_format"),
                frame_count=frame_count if frame_count is not None else options.get("frame_count"),
                frame_duration_ms=frame_duration_ms if frame_duration_ms is not None else options.get("frame_duration_ms"),
                complexity=complexity or options.get("complexity"),
            )
        )

    client = http or HttpClient()
    timeout = int(timeout_seconds or api.get("timeout_sec", 90))
    task_id = _submit(client, api, path, body, timeout)
    result = _poll(client, api, task_id, timeout, poll_interval)
    url, out_ext = _first_result(result, default_ext="gif" if gif else (output_format or params.get("output_format") or "png"))
    target = _apply_ext(Path(target_path), out_ext)
    ph.download_to(client, url, target)
    record = {
        "provider": "runninghub",
        "model": model,
        "prompt": prompt,
        "task_id": task_id,
        "output_paths": [str(target)],
    }
    if body.get("resolution"):
        record["resolution"] = body["resolution"]
    if body.get("aspectRatio"):
        record["aspect_ratio"] = body["aspectRatio"]
    if body.get("thinkingLevel"):
        record["thinking_level"] = body["thinkingLevel"]
    return write_metadata(record, metadata_dir or target.parent)


def generate_gif(prompt, target_path, config, **kwargs):
    kwargs["gif"] = True
    return generate_image(prompt, target_path, config, **kwargs)


def _is_image_26(path):
    return "image-g-2.6" in (path or "")


def _size_for_26(size, aspect_ratio):
    """Image 2.6 takes ``size`` (``auto`` or ``WxH``) and does not accept resolution/aspectRatio."""
    from .apiyi_models import RATIO_PIXELS, canonical_size, is_ratio_token

    pixels = canonical_size(size) if size else None
    if pixels:
        return pixels
    ratio = None
    if aspect_ratio and is_ratio_token(aspect_ratio):
        ratio = aspect_ratio
    elif size and is_ratio_token(size):
        ratio = size
    if ratio and ratio in RATIO_PIXELS:
        return RATIO_PIXELS[ratio]
    return "auto"


def _nb21_t2i_fields(params, size, aspect_ratio, resolution, thinking_level, webhook_url=None):
    resolved_res = resolution
    resolved_ratio = aspect_ratio
    if size:
        token = str(size).strip()
        lower = token.lower()
        if not resolved_res and lower in NB21_RESOLUTIONS:
            resolved_res = lower
        elif not resolved_ratio and token in NB21_ASPECT_RATIOS:
            resolved_ratio = token
        elif not resolved_ratio:
            parsed_ratio = _ratio_from_size(token)
            if parsed_ratio:
                resolved_ratio = parsed_ratio

    raw_res = resolved_res or params.get("resolution") or "2k"
    norm_res = str(raw_res).strip().lower()
    if norm_res not in NB21_RESOLUTIONS:
        raise ValueError(f"RunningHub NB2.1 resolution must be one of {sorted(NB21_RESOLUTIONS)}, got: {raw_res}")

    fields = {"resolution": norm_res}

    if resolved_ratio:
        norm_ratio = str(resolved_ratio).strip()
        if norm_ratio not in NB21_ASPECT_RATIOS:
            raise ValueError(
                f"RunningHub NB2.1 aspectRatio must be one of {sorted(NB21_ASPECT_RATIOS)}, got: {resolved_ratio}"
            )
        fields["aspectRatio"] = norm_ratio

    if thinking_level is not None and str(thinking_level).strip() != "":
        norm_thinking = str(thinking_level).strip().lower()
        if norm_thinking not in NB21_THINKING_LEVELS:
            raise ValueError(
                f"RunningHub NB2.1 thinkingLevel must be one of {sorted(NB21_THINKING_LEVELS)}, got: {thinking_level}"
            )
        fields["thinkingLevel"] = norm_thinking

    if webhook_url:
        fields["webhookUrl"] = str(webhook_url).strip()

    return fields


def plan_nb21_image(item, model, config, skybox=False):
    options = dict(item.get("provider_options") or {})
    params = (config.get("runninghub") or {}).get("params") or {}
    size = item.get("size") or options.get("size")
    aspect_ratio = options.get("aspect_ratio")
    if skybox and not aspect_ratio:
        if not size or str(size).strip().lower() in NB21_RESOLUTIONS:
            aspect_ratio = "21:9"
    thinking_level = (
        options.get("thinking_level")
        if options.get("thinking_level") is not None
        else options.get("thinkingLevel")
    )
    plan = {
        "provider": "runninghub",
        "model": model or NB21_T2I_MODEL,
        "protocol": "runninghub-image",
        "size": item.get("size"),
        "prompt": item.get("prompt"),
    }
    try:
        prompt_text = str(item.get("prompt") or "")
        if not prompt_text.strip() or len(prompt_text) > NB21_MAX_PROMPT_LEN:
            raise ValueError(
                f"RunningHub NB2.1 prompt length must be 1..{NB21_MAX_PROMPT_LEN}, got {len(prompt_text)}"
            )
        fields = _nb21_t2i_fields(
            params=params,
            size=size,
            aspect_ratio=aspect_ratio,
            resolution=options.get("resolution"),
            thinking_level=thinking_level,
            webhook_url=options.get("webhook_url") or options.get("webhookUrl"),
        )
        plan["resolution"] = fields["resolution"]
        if "aspectRatio" in fields:
            plan["aspect_ratio"] = fields["aspectRatio"]
        if "thinkingLevel" in fields:
            plan["thinking_level"] = fields["thinkingLevel"]
    except ValueError as exc:
        plan["validation_error"] = str(exc)
    return plan


def _submit_fields(path, gif, params, size, aspect_ratio, resolution, quality, background, output_format, frame_count, frame_duration_ms, complexity):
    economy = "image-to-image" in path
    if gif or _is_image_26(path):
        fields = {
            "size": _size_for_26(size, aspect_ratio) if not gif else (size or "auto"),
            "outputFormat": "gif" if gif else (output_format or params.get("output_format") or "png"),
        }
        fields.update(_common_quality(params, quality, background, economy=False))
        if gif:
            count = frame_count if frame_count is not None else params.get("frame_count")
            if count:
                fields["frameCount"] = int(count)
            duration = frame_duration_ms if frame_duration_ms is not None else params.get("frame_duration_ms")
            if duration:
                fields["frameDurationMs"] = int(duration)
        if complexity:
            fields["complexity"] = complexity
        return fields

    fields = {"resolution": (resolution or params.get("resolution") or "2k")}
    ratio = aspect_ratio or _ratio_from_size(size)
    if ratio:
        fields["aspectRatio"] = ratio
    if economy:
        # Economy image-to-image only accepts imageUrls/prompt/resolution/aspectRatio.
        if "seedream" in path.lower():
            fields["outputFormat"] = output_format or params.get("output_format") or "png"
        return fields
    fields["outputFormat"] = output_format or params.get("output_format") or "png"
    fields.update(_common_quality(params, quality, background, economy=economy))
    return fields


def _common_quality(params, quality, background, economy):
    out = {}
    chosen_quality = quality or params.get("quality")
    if chosen_quality and chosen_quality != "auto":
        out["quality"] = chosen_quality
    chosen_bg = background or params.get("background")
    if chosen_bg:
        out["background"] = chosen_bg
    return out


def _submit(client, api, path, body, timeout):
    data, _ = ph.post_json(client, _root(api) + "/" + path, _headers(api), body, timeout)
    _check_code(data)
    inner = data.get("data") if isinstance(data.get("data"), dict) else data
    if (inner.get("status") or data.get("status") or "").upper() == "FAILED":
        reason = inner.get("failedReason") or inner.get("errorMessage") or data.get("msg") or data
        raise RuntimeError(f"RunningHub submit failed: {reason}")
    task_id = inner.get("taskId") or data.get("taskId")
    if not task_id:
        raise RuntimeError(f"RunningHub did not return a task id: {data}")
    return task_id


def _poll(client, api, task_id, timeout, poll_interval):
    deadline = time.time() + max(timeout, 1) * 20
    while time.time() < deadline:
        data, _ = ph.post_json(client, _root(api) + "/query", _headers(api), {"taskId": task_id}, timeout)
        _check_code(data)
        inner = data.get("data") if isinstance(data.get("data"), dict) else data
        status = (inner.get("status") or data.get("status") or "").upper()
        results = inner.get("results") or data.get("results")
        if status == "SUCCESS" or (results and status not in {"FAILED", "QUEUED", "RUNNING"}):
            return inner
        if status == "FAILED":
            reason = inner.get("failedReason") or inner.get("errorMessage") or data.get("msg") or data
            raise RuntimeError(f"RunningHub task failed: {reason}")
        time.sleep(poll_interval)
    raise TimeoutError("RunningHub task timed out")


def _first_result(result, default_ext):
    results = result.get("results") or []
    for item in results:
        url = item.get("url")
        if url:
            ext = ph.ext_from_url(url) or item.get("outputType") or default_ext
            return url, (ext or default_ext)
    raise RuntimeError(f"RunningHub task had no result url: {result}")


def _apply_ext(target, ext):
    if not ext:
        return target
    ext = ext.lower().lstrip(".")
    if ext == "jpeg":
        ext = "jpg"
    if target.suffix.lower().lstrip(".") == ext:
        return target
    return target.with_suffix("." + ext)


def _check_code(data):
    code = data.get("code")
    if code not in (None, 0, "0"):
        message = data.get("msg") or data.get("message") or data.get("errorMessage") or str(data)
        raise RuntimeError(f"RunningHub error {code}: {message}")
    error_code = data.get("errorCode")
    if error_code not in (None, "", 0, "0"):
        message = data.get("errorMessage") or data.get("msg") or data.get("message") or str(data)
        raise RuntimeError(f"RunningHub error {error_code}: {message}")


def remove_background(
    target_path,
    config,
    http=None,
    image_url=None,
    image_file=None,
    app_id=None,
    metadata_dir=None,
    poll_interval=3,
    timeout_seconds=None,
    provider_options=None,
    **kwargs,
):
    api = _api(config)
    client = http or HttpClient()
    timeout = int(timeout_seconds or api.get("timeout_sec", 90))
    options = dict(provider_options or {})
    app_id = app_id or options.get("app_id") or CUTOUT_APP_ID

    field_value = image_url or options.get("image_url")
    if image_file or options.get("image_file"):
        field_value = _upload(client, api, Path(image_file or options.get("image_file")), timeout)
    if not field_value:
        raise RuntimeError("RunningHub cutout needs image_file or image_url")

    body = {
        "nodeInfoList": [
            {"nodeId": "3", "fieldName": "image", "fieldValue": field_value, "description": "Upload image"}
        ],
        "instanceType": "default",
        "usePersonalQueue": "false",
    }
    data, _ = ph.post_json(client, _root(api) + "/run/ai-app/" + app_id, _headers(api), body, timeout)
    _check_code(data)
    inner = data.get("data") if isinstance(data.get("data"), dict) else data
    task_id = inner.get("taskId") or data.get("taskId")
    if not task_id:
        raise RuntimeError(f"RunningHub cutout did not return a task id: {data}")
    result = _poll(client, api, task_id, timeout, poll_interval)
    url, ext = _first_result(result, default_ext="png")
    target = _apply_ext(Path(target_path), ext)
    ph.download_to(client, url, target)
    return write_metadata(
        {"provider": "runninghub", "model": "cutout", "task_id": task_id, "output_paths": [str(target)]},
        metadata_dir or target.parent,
    )


def _upload(client, api, image_file, timeout):
    data, _ = client.request_form(
        "POST",
        _root(api) + "/media/upload/binary",
        _headers(api),
        fields={},
        files={"file": Path(image_file)},
        timeout=timeout,
    )
    _check_code(data)
    inner = data.get("data") if isinstance(data.get("data"), dict) else data
    return inner.get("fileName") or inner.get("download_url") or inner.get("downloadUrl")
