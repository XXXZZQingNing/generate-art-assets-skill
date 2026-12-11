"""Volcengine Ark (火山引擎) video generation with Doubao-Seedance 2.0 / 2.5 models.

Bearer auth against ``{base}/api/v3/contents/generations/tasks``.
Supports all 5 Seedance models:
- Seedance 2.5: ``doubao-seedance-2-5-260628`` (480p/720p/1080p-10bit/4k-10bit, 4-30s/-1, mp4/mov, 30 img + 10 vid + 10 aud, draft mode)
- Seedance 2.5 Flash: ``doubao-seedance-2-5-flash-261115`` (480p/720p, 4-30s/-1, mp4/mov, 10 img + 5 vid + 5 aud)
- Seedance 2.0: ``doubao-seedance-2-0-260128`` (480p/720p/1080p/4k-10bit, 4-15s/-1, mp4, 9 img + 3 vid + 3 aud)
- Seedance 2.0 Fast: ``doubao-seedance-2-0-fast-260128`` (480p/720p, 4-15s/-1, mp4, 9 img + 3 vid + 3 aud)
- Seedance 2.0 Mini: ``doubao-seedance-2-0-mini-260615`` (480p/720p, 4-15s/-1, mp4, 9 img + 3 vid + 3 aud)
"""

import time
import urllib.parse
from pathlib import Path

from .http_client import HttpClient
from .metadata import write_metadata
from . import provider_http as ph


SEEDANCE_25_MODEL = "doubao-seedance-2-5-260628"
SEEDANCE_25_FLASH_MODEL = "doubao-seedance-2-5-flash-261115"
SEEDANCE_20_MODEL = "doubao-seedance-2-0-260128"
SEEDANCE_20_FAST_MODEL = "doubao-seedance-2-0-fast-260128"
SEEDANCE_20_MINI_MODEL = "doubao-seedance-2-0-mini-260615"

SEEDANCE_MODELS = {
    SEEDANCE_25_MODEL: {
        "series": "2.5",
        "resolutions": ("480p", "720p", "1080p", "4k"),
        "max_duration": 30,
        "output_formats": ("mp4", "mov"),
        "max_images": 30,
        "max_videos": 10,
        "max_audios": 10,
        "supports_draft": True,
        "supports_pure_audio": True,
    },
    SEEDANCE_25_FLASH_MODEL: {
        "series": "2.5",
        "resolutions": ("480p", "720p"),
        "max_duration": 30,
        "output_formats": ("mp4", "mov"),
        "max_images": 10,
        "max_videos": 5,
        "max_audios": 5,
        "supports_draft": False,
        "supports_pure_audio": True,
    },
    SEEDANCE_20_MODEL: {
        "series": "2.0",
        "resolutions": ("480p", "720p", "1080p", "4k"),
        "max_duration": 15,
        "output_formats": ("mp4",),
        "max_images": 9,
        "max_videos": 3,
        "max_audios": 3,
        "supports_draft": False,
        "supports_pure_audio": False,
    },
    SEEDANCE_20_FAST_MODEL: {
        "series": "2.0",
        "resolutions": ("480p", "720p"),
        "max_duration": 15,
        "output_formats": ("mp4",),
        "max_images": 9,
        "max_videos": 3,
        "max_audios": 3,
        "supports_draft": False,
        "supports_pure_audio": False,
    },
    SEEDANCE_20_MINI_MODEL: {
        "series": "2.0",
        "resolutions": ("480p", "720p"),
        "max_duration": 15,
        "output_formats": ("mp4",),
        "max_images": 9,
        "max_videos": 3,
        "max_audios": 3,
        "supports_draft": False,
        "supports_pure_audio": False,
    },
}

_VIDEO_MODEL_ALIASES = {
    "seedance-2.5": SEEDANCE_25_MODEL,
    "doubao-seedance-2.5": SEEDANCE_25_MODEL,
    "doubao-seedance-2-5": SEEDANCE_25_MODEL,
    "seedance-2.5-flash": SEEDANCE_25_FLASH_MODEL,
    "doubao-seedance-2.5-flash": SEEDANCE_25_FLASH_MODEL,
    "doubao-seedance-2-5-flash": SEEDANCE_25_FLASH_MODEL,
    "seedance-2.0": SEEDANCE_20_MODEL,
    "doubao-seedance-2.0": SEEDANCE_20_MODEL,
    "doubao-seedance-2-0": SEEDANCE_20_MODEL,
    "seedance-2.0-fast": SEEDANCE_20_FAST_MODEL,
    "doubao-seedance-2.0-fast": SEEDANCE_20_FAST_MODEL,
    "doubao-seedance-2-0-fast": SEEDANCE_20_FAST_MODEL,
    "seedance-2.0-mini": SEEDANCE_20_MINI_MODEL,
    "doubao-seedance-2.0-mini": SEEDANCE_20_MINI_MODEL,
    "doubao-seedance-2-0-mini": SEEDANCE_20_MINI_MODEL,
}

VALID_RATIOS = ("21:9", "16:9", "4:3", "1:1", "3:4", "9:16", "adaptive")
VALID_TASK_TYPES = ("auto", "reference", "edit", "extend")
VALID_DRAFT_PROMOTE_RESOLUTIONS = ("1080p", "4k")
_TERMINAL_FAILURE_STATUSES = {"failed", "cancelled", "expired"}


def resolve_video_model_id(model):
    if not model:
        return SEEDANCE_25_MODEL
    text = str(model).strip()
    return _VIDEO_MODEL_ALIASES.get(text.lower(), text)


def get_video_model_spec(model, variant=""):
    resolved = resolve_video_model_id(model)
    if resolved in SEEDANCE_MODELS:
        return SEEDANCE_MODELS[resolved]
    hint = f"{resolved} {variant}".lower()
    if "2-0-mini" in hint or "2.0-mini" in hint:
        return SEEDANCE_MODELS[SEEDANCE_20_MINI_MODEL]
    if "2-0-fast" in hint or "2.0-fast" in hint:
        return SEEDANCE_MODELS[SEEDANCE_20_FAST_MODEL]
    if "2-0" in hint or "2.0" in hint:
        return SEEDANCE_MODELS[SEEDANCE_20_MODEL]
    if "2-5-flash" in hint or "2.5-flash" in hint:
        return SEEDANCE_MODELS[SEEDANCE_25_FLASH_MODEL]
    return SEEDANCE_MODELS[SEEDANCE_25_MODEL]


def _api(config):
    api = config.get("volcengine") or {}
    if not api.get("api_key"):
        raise RuntimeError("Missing volcengine.api_key in config")
    return api


def _root(api):
    base = api.get("base_url", "https://ark.cn-beijing.volces.com").rstrip("/")
    if not base.endswith("/api/v3"):
        base = base + "/api/v3"
    return base


def _headers(api):
    return {"Authorization": f"Bearer {api['api_key']}"}


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [item for item in value if item is not None and str(item).strip()]
    text = str(value).strip()
    return [value] if text else []


def _is_remote_or_asset(value):
    text = str(value).strip()
    return text.startswith(("http://", "https://", "asset://", "data:"))


def _normalize_media_url(value, allow_local=True, media_kind="image", inline_files=True):
    text = str(value).strip()
    if _is_remote_or_asset(text):
        return text
    if not allow_local:
        raise ValueError(
            f"Volcengine {media_kind} inputs must be public http(s) URLs or asset:// IDs "
            f"(local file path is not supported by Ark Video API): {text}"
        )
    if not inline_files:
        return f"<local:{text}>"
    return ph.data_uri(text)


def _normalize_resolution(value):
    if value is None:
        return None
    text = str(value).strip().lower()
    return text or None


def _normalize_output_format(value):
    if value is None:
        return None
    text = str(value).strip().lower().lstrip(".")
    return text or None


def build_video_request(
    prompt=None,
    config=None,
    model=None,
    variant="",
    resolution=None,
    ratio=None,
    duration=None,
    output_format=None,
    generate_audio=None,
    watermark=None,
    return_last_frame=None,
    web_search=None,
    task_type=None,
    first_frame=None,
    last_frame=None,
    reference_images=None,
    reference_videos=None,
    reference_audios=None,
    draft=None,
    draft_task_id=None,
    service_tier=None,
    execution_expires_after=None,
    priority=None,
    callback_url=None,
    safety_identifier=None,
    provider_options=None,
    inline_files=True,
):
    """Validate parameters against Seedance 2.0 / 2.5 rules and build request JSON."""
    options = dict(provider_options or {})
    api_params = ((config or {}).get("volcengine") or {}).get("params") or {}

    resolved_model = resolve_video_model_id(model or options.get("model") or SEEDANCE_25_MODEL)
    spec = get_video_model_spec(resolved_model, variant or options.get("variant") or "")
    is_25 = spec["series"] == "2.5"

    effective_draft_task_id = draft_task_id or options.get("draft_task_id")
    effective_draft = draft if draft is not None else options.get("draft")
    effective_resolution = _normalize_resolution(
        resolution if resolution is not None else options.get("resolution")
    )
    effective_ratio = ratio if ratio is not None else options.get("ratio")
    effective_duration = duration if duration is not None else options.get("duration")
    effective_format = _normalize_output_format(
        output_format if output_format is not None else options.get("output_format")
    )
    effective_generate_audio = (
        generate_audio if generate_audio is not None else options.get("generate_audio")
    )
    effective_watermark = watermark if watermark is not None else options.get("watermark")
    effective_return_last_frame = (
        return_last_frame if return_last_frame is not None else options.get("return_last_frame")
    )
    effective_web_search = web_search if web_search is not None else options.get("web_search")
    effective_task_type = (
        task_type
        if task_type is not None
        else (options.get("omni_reference_task_type") or options.get("task_type"))
    )
    if effective_task_type is not None:
        effective_task_type = str(effective_task_type).strip().lower() or None

    effective_first_frame = first_frame or options.get("first_frame") or options.get("first_frame_url") or options.get("first_frame_file")
    effective_last_frame = last_frame or options.get("last_frame") or options.get("last_frame_url") or options.get("last_frame_file")

    ref_images = (
        _as_list(reference_images)
        + _as_list(options.get("reference_images"))
        + _as_list(options.get("reference_image_urls"))
        + _as_list(options.get("reference_image_files"))
    )
    ref_videos = (
        _as_list(reference_videos)
        + _as_list(options.get("reference_videos"))
        + _as_list(options.get("reference_video_urls"))
    )
    ref_audios = (
        _as_list(reference_audios)
        + _as_list(options.get("reference_audios"))
        + _as_list(options.get("reference_audio_urls"))
        + _as_list(options.get("reference_audio_files"))
    )

    passthrough = {
        "service_tier": service_tier if service_tier is not None else options.get("service_tier"),
        "execution_expires_after": (
            execution_expires_after
            if execution_expires_after is not None
            else options.get("execution_expires_after")
        ),
        "priority": priority if priority is not None else options.get("priority"),
        "callback_url": callback_url if callback_url is not None else options.get("callback_url"),
        "safety_identifier": (
            safety_identifier if safety_identifier is not None else options.get("safety_identifier")
        ),
    }

    # --- Draft Mode Step 2: promote Draft Task ID to formal 1080p / 4k video ---
    if effective_draft_task_id:
        if not spec["supports_draft"]:
            raise ValueError(
                f"Model {resolved_model} does not support draft mode; use {SEEDANCE_25_MODEL}"
            )
        if effective_draft:
            raise ValueError("Cannot set draft=True when promoting an existing draft_task_id")

        forbidden = []
        if prompt:
            forbidden.append("prompt")
        if effective_first_frame or effective_last_frame or ref_images or ref_videos or ref_audios:
            forbidden.append("media inputs")
        if effective_duration is not None:
            forbidden.append("duration")
        if effective_ratio is not None:
            forbidden.append("ratio")
        if effective_generate_audio is not None:
            forbidden.append("generate_audio")
        if effective_task_type is not None:
            forbidden.append("omni_reference_task_type")
        if effective_web_search:
            forbidden.append("web_search")
        if forbidden:
            raise ValueError(
                "Draft promotion (draft_task_id) automatically reuses Step 1 parameters and forbids passing: "
                + ", ".join(forbidden)
            )

        if effective_resolution not in VALID_DRAFT_PROMOTE_RESOLUTIONS:
            raise ValueError(
                "Draft promotion (draft_task_id) requires resolution='1080p' or '4k', "
                f"got: {effective_resolution}"
            )

        body = {
            "model": resolved_model,
            "content": [{"type": "draft_task", "draft_task": {"id": str(effective_draft_task_id)}}],
            "resolution": effective_resolution,
            "watermark": bool(
                effective_watermark
                if effective_watermark is not None
                else api_params.get("watermark", False)
            ),
        }
        if effective_format:
            if effective_format not in spec["output_formats"]:
                raise ValueError(
                    f"Model {resolved_model} output_format must be one of {spec['output_formats']}, "
                    f"got: {effective_format}"
                )
            body["output_format"] = effective_format
        if effective_return_last_frame is not None:
            body["return_last_frame"] = bool(effective_return_last_frame)
        for key, value in passthrough.items():
            if value is not None:
                body[key] = value
        return body, {
            "model": resolved_model,
            "series": spec["series"],
            "mode": "draft_promote",
            "draft_task_id": str(effective_draft_task_id),
            "resolution": effective_resolution,
            "output_format": effective_format or "mp4",
        }

    # --- Normal generation / edit / extend / Draft Step 1 ---
    has_frames = bool(effective_first_frame or effective_last_frame)
    has_omni = bool(ref_images or ref_videos or ref_audios)

    if not prompt and not has_frames and not has_omni:
        raise ValueError("Video generation requires at least a prompt or input media")

    if effective_last_frame and not effective_first_frame:
        raise ValueError("last_frame requires first_frame to be provided as well")

    if has_frames and has_omni:
        raise ValueError(
            "Do not mix first_frame/last_frame with reference_image/reference_video/reference_audio; "
            "use reference_image and specify first/last frame in the prompt instead"
        )

    if len(ref_images) > spec["max_images"]:
        raise ValueError(
            f"Model {resolved_model} supports at most {spec['max_images']} reference images, got {len(ref_images)}"
        )
    if len(ref_videos) > spec["max_videos"]:
        raise ValueError(
            f"Model {resolved_model} supports at most {spec['max_videos']} reference videos, got {len(ref_videos)}"
        )
    if len(ref_audios) > spec["max_audios"]:
        raise ValueError(
            f"Model {resolved_model} supports at most {spec['max_audios']} reference audios, got {len(ref_audios)}"
        )

    if ref_audios and not ref_images and not ref_videos and not spec["supports_pure_audio"]:
        raise ValueError(
            f"Model {resolved_model} does not support text+audio or pure-audio input; "
            f"add a reference image/video or use {SEEDANCE_25_MODEL} / {SEEDANCE_25_FLASH_MODEL}"
        )

    if effective_task_type is not None:
        if effective_task_type not in VALID_TASK_TYPES:
            raise ValueError(
                f"omni_reference_task_type must be one of {VALID_TASK_TYPES}, got: {effective_task_type}"
            )
        if has_frames:
            raise ValueError("omni_reference_task_type cannot be used with first_frame/last_frame")
        if effective_task_type in {"edit", "extend"} and not ref_videos:
            raise ValueError(
                f"Task type '{effective_task_type}' requires at least one reference_video"
            )

    if effective_web_search and (has_frames or has_omni):
        raise ValueError("web_search is only supported for text-only video generation")

    # Draft Step 1 checks
    if effective_draft:
        if not spec["supports_draft"]:
            raise ValueError(
                f"Model {resolved_model} does not support draft mode; use {SEEDANCE_25_MODEL}"
            )
        if effective_return_last_frame:
            raise ValueError("Draft mode (Step 1) does not support return_last_frame=True")
        if effective_web_search:
            raise ValueError("Draft mode (Step 1) does not support web_search=True")
        if effective_resolution is None:
            effective_resolution = "480p"
        elif effective_resolution != "480p":
            raise ValueError(
                f"Draft mode (Step 1) only supports resolution='480p', got: {effective_resolution}"
            )

    if effective_resolution is not None and effective_resolution not in spec["resolutions"]:
        raise ValueError(
            f"Model {resolved_model} supports resolutions {spec['resolutions']}, got: {effective_resolution}"
        )

    if effective_format is not None and effective_format not in spec["output_formats"]:
        raise ValueError(
            f"Model {resolved_model} supports output_format {spec['output_formats']}, got: {effective_format}"
        )

    # Seedance 2.5 locked ratio / duration constraints
    if effective_ratio is not None:
        effective_ratio = str(effective_ratio).strip()
        if effective_ratio not in VALID_RATIOS:
            raise ValueError(f"ratio must be one of {VALID_RATIOS}, got: {effective_ratio}")

    if is_25 and (has_frames or effective_task_type in {"edit", "extend"}):
        if effective_ratio is not None and effective_ratio != "adaptive":
            kind_label = "first_frame/last_frame" if has_frames else f"video {effective_task_type}"
            raise ValueError(
                f"Seedance 2.5 locks ratio='adaptive' for {kind_label} tasks (got ratio='{effective_ratio}')"
            )
        effective_ratio = "adaptive"

    if effective_duration is not None:
        try:
            effective_duration = int(effective_duration)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"duration must be an integer, got: {effective_duration}") from exc
        if effective_duration != -1 and not (4 <= effective_duration <= spec["max_duration"]):
            raise ValueError(
                f"Model {resolved_model} duration must be -1 or within [4, {spec['max_duration']}], "
                f"got: {effective_duration}"
            )

    if is_25 and effective_task_type == "edit":
        if effective_duration is not None and effective_duration != -1:
            raise ValueError(
                f"Seedance 2.5 video edit tasks require duration=-1, got: {effective_duration}"
            )
        effective_duration = -1

    # Assemble content array
    content = []
    if prompt:
        content.append({"type": "text", "text": str(prompt)})
    if effective_first_frame:
        content.append(
            {
                "type": "image_url",
                "image_url": {
                    "url": _normalize_media_url(
                        effective_first_frame, allow_local=True, media_kind="image", inline_files=inline_files
                    )
                },
                "role": "first_frame",
            }
        )
    if effective_last_frame:
        content.append(
            {
                "type": "image_url",
                "image_url": {
                    "url": _normalize_media_url(
                        effective_last_frame, allow_local=True, media_kind="image", inline_files=inline_files
                    )
                },
                "role": "last_frame",
            }
        )
    for img in ref_images:
        content.append(
            {
                "type": "image_url",
                "image_url": {
                    "url": _normalize_media_url(
                        img, allow_local=True, media_kind="image", inline_files=inline_files
                    )
                },
                "role": "reference_image",
            }
        )
    for vid in ref_videos:
        content.append(
            {
                "type": "video_url",
                "video_url": {
                    "url": _normalize_media_url(
                        vid, allow_local=False, media_kind="video", inline_files=inline_files
                    )
                },
                "role": "reference_video",
            }
        )
    for aud in ref_audios:
        content.append(
            {
                "type": "audio_url",
                "audio_url": {
                    "url": _normalize_media_url(
                        aud, allow_local=True, media_kind="audio", inline_files=inline_files
                    )
                },
                "role": "reference_audio",
            }
        )

    body = {
        "model": resolved_model,
        "content": content,
        "generate_audio": True if effective_generate_audio is None else bool(effective_generate_audio),
        "watermark": bool(
            effective_watermark
            if effective_watermark is not None
            else api_params.get("watermark", False)
        ),
    }
    if effective_resolution is not None:
        body["resolution"] = effective_resolution
    if effective_ratio is not None:
        body["ratio"] = effective_ratio
    if effective_duration is not None:
        body["duration"] = effective_duration
    if effective_format is not None and is_25:
        body["output_format"] = effective_format
    if effective_task_type is not None and is_25:
        body["omni_reference_task_type"] = effective_task_type
    if effective_draft:
        body["draft"] = True
    if effective_return_last_frame is not None:
        body["return_last_frame"] = bool(effective_return_last_frame)
    if effective_web_search:
        body["tools"] = [{"type": "web_search"}]
    for key, value in passthrough.items():
        if value is not None:
            body[key] = value

    mode = (
        "draft"
        if effective_draft
        else (
            effective_task_type
            if effective_task_type
            else (
                "first_last_frame"
                if (effective_first_frame and effective_last_frame)
                else ("first_frame" if effective_first_frame else ("omni_reference" if has_omni else "text_to_video"))
            )
        )
    )
    summary = {
        "model": resolved_model,
        "series": spec["series"],
        "mode": mode,
        "resolution": effective_resolution or "720p",
        "ratio": effective_ratio or "adaptive",
        "duration": effective_duration if effective_duration is not None else -1,
        "output_format": effective_format or "mp4",
        "draft": bool(effective_draft),
        "task_type": effective_task_type,
    }
    return body, summary


def plan_video_generation(
    prompt=None,
    config=None,
    model=None,
    variant="",
    output_format=None,
    provider_options=None,
    **kwargs,
):
    """Build a preview plan for manifest inspection without sending API requests."""
    resolved_model = resolve_video_model_id(
        model or (provider_options or {}).get("model") or SEEDANCE_25_MODEL
    )
    plan = {
        "provider": "volcengine",
        "model": resolved_model,
        "protocol": "volcengine-video",
    }
    if prompt:
        plan["prompt"] = prompt
    try:
        _body, summary = build_video_request(
            prompt=prompt,
            config=config,
            model=resolved_model,
            variant=variant,
            output_format=output_format,
            provider_options=provider_options,
            inline_files=False,
            **kwargs,
        )
        plan.update(
            {
                "resolution": summary.get("resolution"),
                "ratio": summary.get("ratio"),
                "duration": summary.get("duration"),
                "output_format": summary.get("output_format"),
                "task_type": summary.get("task_type") or summary.get("mode"),
            }
        )
        if summary.get("draft"):
            plan["draft"] = True
        if summary.get("draft_task_id"):
            plan["draft_task_id"] = summary["draft_task_id"]
    except ValueError as exc:
        plan["validation_error"] = str(exc)
    return plan


def generate_video(
    prompt,
    target_path,
    config,
    http=None,
    model=None,
    variant="",
    resolution=None,
    ratio=None,
    duration=None,
    output_format=None,
    generate_audio=None,
    watermark=None,
    return_last_frame=None,
    web_search=None,
    task_type=None,
    first_frame=None,
    last_frame=None,
    reference_images=None,
    reference_videos=None,
    reference_audios=None,
    draft=None,
    draft_task_id=None,
    service_tier=None,
    execution_expires_after=None,
    priority=None,
    callback_url=None,
    safety_identifier=None,
    last_frame_target=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=10,
    timeout_seconds=1800,
    **kwargs,
):
    """Create a Volcengine Ark video generation task, poll until completion, and download outputs."""
    api = _api(config)
    body, summary = build_video_request(
        prompt=prompt,
        config=config,
        model=model,
        variant=variant,
        resolution=resolution,
        ratio=ratio,
        duration=duration,
        output_format=output_format,
        generate_audio=generate_audio,
        watermark=watermark,
        return_last_frame=return_last_frame,
        web_search=web_search,
        task_type=task_type,
        first_frame=first_frame,
        last_frame=last_frame,
        reference_images=reference_images,
        reference_videos=reference_videos,
        reference_audios=reference_audios,
        draft=draft,
        draft_task_id=draft_task_id,
        service_tier=service_tier,
        execution_expires_after=execution_expires_after,
        priority=priority,
        callback_url=callback_url,
        safety_identifier=safety_identifier,
        provider_options=provider_options,
        inline_files=True,
    )

    client = http or HttpClient()
    tasks_url = _root(api) + "/contents/generations/tasks"
    created, _ = ph.post_json(client, tasks_url, _headers(api), body, timeout=120)
    _check_error(created)
    task_id = created.get("id")
    if not task_id:
        raise RuntimeError(f"Volcengine video task response missing id: {created}")

    task = poll_video_task(
        task_id,
        config,
        http=client,
        poll_interval=poll_interval,
        timeout_seconds=timeout_seconds,
    )
    return _download_task_outputs(
        task,
        target_path,
        client,
        prompt=prompt,
        summary=summary,
        last_frame_target=last_frame_target or (provider_options or {}).get("last_frame_target"),
        metadata_dir=metadata_dir,
    )


def get_video_task(task_id, config, http=None, timeout_seconds=60):
    api = _api(config)
    client = http or HttpClient()
    url = f"{_root(api)}/contents/generations/tasks/{urllib.parse.quote(str(task_id), safe='')}"
    data, _ = ph.get_json(client, url, _headers(api), timeout=int(timeout_seconds))
    _check_error(data)
    return data


def list_video_tasks(
    config,
    page_num=1,
    page_size=10,
    status=None,
    model=None,
    task_ids=None,
    http=None,
    timeout_seconds=60,
):
    api = _api(config)
    client = http or HttpClient()
    params = [("page_num", str(page_num)), ("page_size", str(page_size))]
    if status:
        params.append(("filter.status", str(status)))
    if model:
        params.append(("filter.model", resolve_video_model_id(model)))
    for tid in _as_list(task_ids):
        params.append(("filter.task_ids", str(tid)))
    query = urllib.parse.urlencode(params)
    url = f"{_root(api)}/contents/generations/tasks?{query}"
    data, _ = ph.get_json(client, url, _headers(api), timeout=int(timeout_seconds))
    _check_error(data)
    return data


def delete_video_task(task_id, config, http=None, timeout_seconds=60):
    api = _api(config)
    client = http or HttpClient()
    url = f"{_root(api)}/contents/generations/tasks/{urllib.parse.quote(str(task_id), safe='')}"
    data, _ = ph.delete_json(client, url, _headers(api), timeout=int(timeout_seconds))
    _check_error(data)
    return {"deleted": True, "task_id": str(task_id), "response": data}


def poll_video_task(task_id, config, http=None, poll_interval=10, timeout_seconds=1800):
    client = http or HttpClient()
    deadline = time.monotonic() + max(1, float(timeout_seconds))
    while True:
        task = get_video_task(task_id, config, http=client)
        status = str(task.get("status") or "").lower()
        if status == "succeeded":
            return task
        if status in _TERMINAL_FAILURE_STATUSES:
            err = task.get("error")
            if isinstance(err, dict):
                code = err.get("code") or ""
                msg = err.get("message") or str(err)
                detail = f"{code}: {msg}".strip(": ")
            else:
                detail = str(err or status)
            raise RuntimeError(f"Volcengine video task {task_id} {status}: {detail}")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(
                f"Volcengine video task {task_id} did not finish within {timeout_seconds}s (last status: {status})"
            )
        if poll_interval > 0:
            time.sleep(min(float(poll_interval), remaining))


def download_video_task(task_id, target_path, config, http=None, last_frame_target=None, metadata_dir=None):
    """Fetch a succeeded video task by ID and download its video (and last frame if present)."""
    client = http or HttpClient()
    task = get_video_task(task_id, config, http=client)
    status = str(task.get("status") or "").lower()
    if status != "succeeded":
        raise RuntimeError(f"Volcengine video task {task_id} is not succeeded (status={status})")
    summary = {
        "model": task.get("model") or SEEDANCE_25_MODEL,
        "output_format": None,
        "resolution": task.get("resolution"),
        "ratio": task.get("ratio"),
        "duration": task.get("duration"),
        "draft": bool(task.get("draft")),
    }
    return _download_task_outputs(
        task,
        target_path,
        client,
        prompt=None,
        summary=summary,
        last_frame_target=last_frame_target,
        metadata_dir=metadata_dir,
    )


def _download_task_outputs(task, target_path, client, prompt=None, summary=None, last_frame_target=None, metadata_dir=None):
    summary = summary or {}
    content = task.get("content") or {}
    video_url = content.get("video_url")
    if not video_url:
        raise RuntimeError(f"Volcengine video task {task.get('id')} succeeded without content.video_url: {task}")

    ext = summary.get("output_format") or ph.ext_from_url(video_url) or "mp4"
    video_target = _apply_video_ext(Path(target_path), ext)
    ph.download_to(client, video_url, video_target, timeout=300)
    output_paths = [str(video_target)]

    last_frame_url = content.get("last_frame_url")
    last_frame_path = None
    if last_frame_url:
        lf_ext = ph.ext_from_url(last_frame_url) or "png"
        if last_frame_target:
            lf_path = Path(last_frame_target)
        else:
            lf_path = video_target.with_name(f"{video_target.stem}_last_frame.{lf_ext}")
        ph.download_to(client, last_frame_url, lf_path, timeout=120)
        last_frame_path = str(lf_path)
        output_paths.append(last_frame_path)

    record = {
        "provider": "volcengine",
        "model": task.get("model") or summary.get("model"),
        "task_id": task.get("id"),
        "output_paths": output_paths,
        "resolution": task.get("resolution") or summary.get("resolution"),
        "ratio": task.get("ratio") or summary.get("ratio"),
        "duration": task.get("duration") if task.get("duration") is not None else summary.get("duration"),
        "output_format": ext,
    }
    if prompt:
        record["prompt"] = prompt
    if summary.get("mode"):
        record["mode"] = summary["mode"]
    if summary.get("draft"):
        record["draft"] = True
    if summary.get("draft_task_id"):
        record["draft_task_id"] = summary["draft_task_id"]
    if last_frame_path:
        record["last_frame_path"] = last_frame_path
    if last_frame_url:
        record["last_frame_url"] = last_frame_url
    if task.get("usage"):
        record["usage"] = task["usage"]

    return write_metadata(record, metadata_dir or video_target.parent)


def _check_error(data):
    if not isinstance(data, dict):
        return
    error = data.get("error")
    if isinstance(error, dict) and error.get("message"):
        code = error.get("code")
        prefix = f"{code}: " if code else ""
        raise RuntimeError(f"Volcengine error: {prefix}{error['message']}")


def _apply_video_ext(target, ext):
    ext = (ext or "mp4").lower().lstrip(".")
    if target.suffix.lower().lstrip(".") == ext:
        return target
    return target.with_suffix("." + ext)
