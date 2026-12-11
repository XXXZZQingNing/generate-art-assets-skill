"""Background removal / cutout orchestrator.

Dispatches on ``config["cutout"]["provider"]`` (or an explicit ``provider``) to
koukoutu (default), RunningHub AI-app, fal.ai, or PicWish.
"""

from pathlib import Path

from . import koukoutu
from . import runninghub
from . import falai
from .http_client import HttpClient
from .metadata import write_metadata
from . import provider_http as ph


def remove_background(
    target_path,
    config,
    http=None,
    image_url=None,
    image_file=None,
    provider=None,
    model=None,
    metadata_dir=None,
    poll_interval=None,
    timeout_seconds=None,
    provider_options=None,
    **kwargs,
):
    cutout_cfg = config.get("cutout") or {}
    inferred = "fal" if (model or "").lower().startswith(("fal-ai/", "google/", "bria/")) else None
    provider = (provider or inferred or cutout_cfg.get("provider") or "koukoutu").lower()
    merged_options = {**kwargs, **(provider_options or {})}
    common = {"http": http, "image_url": image_url, "image_file": image_file, "metadata_dir": metadata_dir}

    if provider == "koukoutu":
        merged = dict(config.get("koukoutu") or {})
        for key, value in (cutout_cfg.get("koukoutu") or {}).items():
            if value:
                merged[key] = value
        if model:
            merged["background_model"] = model
        ko_config = {**config, "koukoutu": merged}
        extra = {}
        if poll_interval is not None:
            extra["poll_interval"] = poll_interval
        if timeout_seconds is not None:
            extra["timeout_seconds"] = timeout_seconds
        return koukoutu.remove_background(target_path, ko_config, provider_options=merged_options, **common, **extra)

    if provider == "runninghub":
        extra = {}
        if poll_interval is not None:
            extra["poll_interval"] = poll_interval
        if timeout_seconds is not None:
            extra["timeout_seconds"] = timeout_seconds
        app_id = merged_options.get("app_id")
        return runninghub.remove_background(target_path, config, app_id=app_id, provider_options=merged_options, **common, **extra)

    if provider == "fal":
        return _fal_cutout(target_path, config, model or "fal-ai/birefnet/v2", image_url, image_file, metadata_dir, http, merged_options, poll_interval, timeout_seconds)

    if provider == "picwish":
        return _picwish_cutout(target_path, config, image_url, image_file, metadata_dir, http, merged_options)

    raise ValueError(f"Unsupported cutout provider: {provider}")


def _fal_cutout(target_path, config, endpoint, image_url, image_file, metadata_dir, http, provider_options, poll_interval, timeout_seconds):
    if "nano-banana-3" in (endpoint or "").lower() or (endpoint or "").lower().endswith("/segment"):
        return falai.segment_image(
            target_path,
            config,
            http=http,
            endpoint=endpoint,
            image_url=image_url,
            image_file=image_file,
            metadata_dir=metadata_dir,
            provider_options=provider_options,
            poll_interval=poll_interval or 5,
            timeout_seconds=timeout_seconds or 600,
        )
    api = config.get("fal") or {}
    if not api.get("api_key"):
        raise RuntimeError("Missing fal.api_key in config")
    options = dict(provider_options or {})
    image_value = ph.to_input_url(image_url or options.get("image_url"), image_file or options.get("image_file"))
    if not image_value:
        raise RuntimeError("fal cutout needs image_url or image_file")
    if "bria" in endpoint.lower():
        payload = {"image_url": image_value}
        if "rmbg-3" in endpoint.lower():
            if options.get("prompt"):
                payload["prompt"] = options["prompt"]
            if options.get("sync_mode") is not None:
                payload["sync_mode"] = bool(options["sync_mode"])
    else:
        payload = {
            "image_url": image_value,
            "model": options.get("model_variant", "General Use (Heavy)"),
            "operating_resolution": options.get("operating_resolution", "1024x1024"),
            "refine_foreground": options.get("refine_foreground", True),
            "output_format": options.get("output_format", "png"),
        }
    client = http or HttpClient()
    result = falai.submit(client, api, endpoint, payload, int(timeout_seconds or 600), int(poll_interval or 5))
    files = falai._extract_file_entries(result)
    if not files:
        raise RuntimeError(f"fal cutout returned no image: {result}")
    ext = falai._ext_for_file(files[0], fallback="png")
    target = _apply_ext(Path(target_path), ext)
    falai._download_media_to(client, files[0]["url"], target)
    return write_metadata(
        {"provider": "fal", "model": endpoint, "output_paths": [str(target)]},
        metadata_dir or target.parent,
    )


def _picwish_cutout(target_path, config, image_url, image_file, metadata_dir, http, provider_options):
    api = (config.get("cutout") or {}).get("picwish") or {}
    if not api.get("api_key"):
        raise RuntimeError("Missing cutout.picwish.api_key in config")
    options = dict(provider_options or {})
    fields = {"sync": "1", "return_type": "1", "output_type": "2", "format": "png"}
    if options.get("type"):
        fields["type"] = options["type"]
    files = None
    if image_file or options.get("image_file"):
        files = {"image_file": Path(image_file or options.get("image_file"))}
    elif image_url or options.get("image_url"):
        fields["image_url"] = image_url or options.get("image_url")
    else:
        raise RuntimeError("PicWish cutout needs image_url or image_file")
    client = http or HttpClient()
    data, _ = client.request_form(
        "POST",
        "https://techsz.aoscdn.com/api/tasks/visual/segmentation",
        {"X-API-KEY": api["api_key"]},
        fields=fields,
        files=files,
        timeout=120,
    )
    if data.get("status") not in (200, "200", None):
        raise RuntimeError(f"PicWish error: {data}")
    payload = data.get("data") or {}
    image = payload.get("image")
    if not image:
        raise RuntimeError(f"PicWish returned no image: {data}")
    ext = ph.ext_from_url(image) or "png"
    target = _apply_ext(Path(target_path), ext)
    if image.startswith("http"):
        ph.download_to(client, image, target)
    else:
        import base64

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(base64.b64decode(image.split(",", 1)[-1]))
    return write_metadata(
        {"provider": "picwish", "model": "segmentation", "output_paths": [str(target)]},
        metadata_dir or target.parent,
    )


def _apply_ext(target, ext):
    ext = (ext or "png").lower().lstrip(".")
    if ext == "jpeg":
        ext = "jpg"
    if target.suffix.lower().lstrip(".") == ext:
        return target
    return target.with_suffix("." + ext)
