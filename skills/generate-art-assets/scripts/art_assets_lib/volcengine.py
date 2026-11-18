"""Volcengine Ark (\u706b\u5c71\u5f15\u64ce) image generation with doubao-seedream models.

Bearer auth against ``{base}/api/v3/images/generations``, returns base64 images.
"""

import base64
from pathlib import Path

from .http_client import HttpClient
from .metadata import write_metadata
from . import provider_http as ph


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


def generate_image(
    prompt,
    target_path,
    config,
    http=None,
    model=None,
    variant=None,
    size=None,
    output_format=None,
    image_url=None,
    image_file=None,
    metadata_dir=None,
    provider_options=None,
    timeout_seconds=240,
    **kwargs,
):
    api = _api(config)
    params = api.get("params") or {}
    options = dict(provider_options or {})
    model = model or options.get("model") or api.get("model")
    if not model:
        raise RuntimeError("Volcengine requires a model id (e.g. doubao-seedream-4-5-251128)")
    variant = variant or options.get("variant") or ""

    body = {
        "model": model,
        "prompt": prompt,
        "size": size or options.get("size") or params.get("size") or "2K",
        "response_format": "b64_json",
        "watermark": bool(options.get("watermark", params.get("watermark", False))),
    }
    image = ph.to_input_url(image_url or options.get("image_url"), image_file or options.get("image_file"))
    if image:
        body["image"] = image
    fmt = output_format or options.get("output_format") or params.get("output_format")
    if fmt and "5-0" in model:
        body["output_format"] = fmt
    if variant in {"seedream-4.0", "seedream-4.5"} or "-4-" in model:
        body["sequential_image_generation"] = "disabled"

    client = http or HttpClient()
    data, _ = ph.post_json(client, _root(api) + "/images/generations", _headers(api), body, int(timeout_seconds))
    _check_error(data)
    content, ext = _extract_image(data, client, fmt or "png")
    target = _apply_ext(Path(target_path), ext)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return write_metadata(
        {"provider": "volcengine", "model": model, "prompt": prompt, "output_paths": [str(target)]},
        metadata_dir or target.parent,
    )


def _headers(api):
    return {"Authorization": f"Bearer {api['api_key']}"}


def _check_error(data):
    error = data.get("error")
    if isinstance(error, dict) and error.get("message"):
        raise RuntimeError(f"Volcengine error: {error['message']}")


def _extract_image(data, client, fmt):
    items = data.get("data") or []
    if not items:
        raise RuntimeError(f"Volcengine returned no image: {data}")
    item = items[0]
    if isinstance(item.get("error"), dict) and item["error"].get("message"):
        raise RuntimeError(f"Volcengine error: {item['error']['message']}")
    if item.get("b64_json"):
        value = item["b64_json"].split(",", 1)[-1]
        raw = base64.b64decode(value)
        return raw, _sniff_ext(raw, fmt)
    if item.get("url"):
        ext = ph.ext_from_url(item["url"]) or fmt
        return client.download(item["url"], timeout=120), ext
    raise RuntimeError(f"Volcengine response missing b64_json/url: {data}")


def _sniff_ext(raw, fallback):
    if raw[:4] == b"\x89PNG":
        return "png"
    if raw[:3] == b"\xff\xd8\xff":
        return "jpg"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "webp"
    return fallback if fallback != "jpeg" else "jpg"


def _apply_ext(target, ext):
    ext = (ext or "png").lower().lstrip(".")
    if ext == "jpeg":
        ext = "jpg"
    if target.suffix.lower().lstrip(".") == ext:
        return target
    return target.with_suffix("." + ext)
