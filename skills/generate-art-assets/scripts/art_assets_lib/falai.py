"""fal.ai generation (image edit, image-to-3D, and arbitrary wildcard endpoints).

Follows the image-blaster flow: raw queue API on ``queue.fal.run`` with
``Authorization: Key ...``, submit then poll ``status_url`` until ``COMPLETED``,
then read ``response_url``. Local images are inlined as ``data:`` URIs.
"""

import time
from pathlib import Path

from .http_client import HttpClient
from .metadata import write_metadata
from . import provider_http as ph


DEFAULT_IMAGE_ENDPOINT = "fal-ai/nano-banana-2/edit"
DEFAULT_3D_ENDPOINT = "fal-ai/hunyuan3d-v3/image-to-3d"


def _api(config):
    api = config.get("fal") or {}
    if not api.get("api_key"):
        raise RuntimeError("Missing fal.api_key in config")
    return api


def _headers(api):
    return {"Authorization": f"Key {api['api_key']}"}


def _queue_base(api):
    return api.get("queue_base_url", "https://queue.fal.run").rstrip("/")


def submit(client, api, endpoint, payload, timeout=600, poll_interval=5):
    submitted, _ = ph.post_json(client, _queue_base(api) + "/" + endpoint, _headers(api), payload, timeout)
    request_id = submitted.get("request_id")
    status_url = submitted.get("status_url") or (
        _queue_base(api) + f"/{endpoint}/requests/{request_id}/status"
    )
    response_url = submitted.get("response_url") or (
        _queue_base(api) + f"/{endpoint}/requests/{request_id}"
    )
    deadline = time.time() + max(timeout, 60) * 6
    while time.time() < deadline:
        status_data, _ = ph.get_json(client, status_url + ("&logs=1" if "?" in status_url else "?logs=1"), _headers(api), timeout)
        status = (status_data.get("status") or "").upper()
        if status == "COMPLETED":
            result, _ = ph.get_json(client, response_url, _headers(api), timeout)
            if isinstance(result.get("error"), (str, dict)) and result.get("error"):
                raise RuntimeError(f"fal.ai task error: {result['error']}")
            return result
        if status in {"FAILED", "ERROR", "CANCELLED"}:
            raise RuntimeError(f"fal.ai task {status}: {status_data}")
        time.sleep(poll_interval)
    raise TimeoutError("fal.ai task timed out")


def generate_image(
    prompt,
    target_path,
    config,
    http=None,
    endpoint=None,
    model=None,
    image_url=None,
    image_file=None,
    aspect_ratio=None,
    num_images=1,
    output_format=None,
    resolution=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=5,
    timeout_seconds=600,
    **kwargs,
):
    api = _api(config)
    options = dict(provider_options or {})
    endpoint = endpoint or model or options.get("endpoint") or options.get("model") or DEFAULT_IMAGE_ENDPOINT
    if endpoint == "wildcard":
        raise RuntimeError("fal.ai wildcard needs an explicit endpoint; use the wildcard() command with a confirmed id")
    image_value = ph.to_input_url(image_url or options.get("image_url"), image_file or options.get("image_file"))
    payload = _image_input(endpoint, prompt, image_value, options, aspect_ratio, num_images, output_format, resolution)

    client = http or HttpClient()
    result = submit(client, api, endpoint, payload, int(timeout_seconds), poll_interval)
    files = [f for f in ph.collect_remote_files(result) if ph.is_image_ext(ph.ext_from_url(f["url"]))]
    if not files:
        files = ph.collect_remote_files(result)
    if not files:
        raise RuntimeError(f"fal.ai returned no image url: {result}")
    ext = ph.ext_from_url(files[0]["url"]) or output_format or "png"
    target = _apply_ext(Path(target_path), ext)
    ph.download_to(client, files[0]["url"], target)
    return write_metadata(
        {"provider": "fal", "model": endpoint, "prompt": prompt, "output_paths": [str(target)]},
        metadata_dir or target.parent,
    )


def image_to_3d(
    prompt,
    target_path,
    config,
    http=None,
    endpoint=None,
    model=None,
    image_url=None,
    image_file=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=10,
    timeout_seconds=1800,
    **kwargs,
):
    api = _api(config)
    options = dict(provider_options or {})
    endpoint = endpoint or model or options.get("endpoint") or options.get("model") or DEFAULT_3D_ENDPOINT
    image_value = ph.to_input_url(image_url or options.get("image_url"), image_file or options.get("image_file"))
    if not image_value:
        raise RuntimeError("fal.ai image-to-3D needs image_url or image_file")
    payload = _model_input(endpoint, image_value, options)

    client = http or HttpClient()
    result = submit(client, api, endpoint, payload, int(timeout_seconds), poll_interval)
    files = ph.collect_remote_files(result)
    models = [f for f in files if ph.is_model_ext(ph.ext_from_url(f["url"]))]
    if not models:
        raise RuntimeError(f"fal.ai returned no model file: {result}")
    primary_ext = ph.ext_from_url(models[0]["url"]) or "glb"
    target = _apply_ext(Path(target_path), primary_ext)
    ph.download_to(client, models[0]["url"], target)
    extra = _download_extras(client, files, models[0]["url"], target.parent)
    return write_metadata(
        {
            "provider": "fal",
            "model": endpoint,
            "prompt": prompt,
            "output_paths": [str(target), *extra],
        },
        metadata_dir or target.parent,
    )


def text_to_3d(
    prompt,
    target_path,
    config,
    http=None,
    endpoint=None,
    model=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=10,
    timeout_seconds=1800,
    **kwargs,
):
    api = _api(config)
    options = dict(provider_options or {})
    endpoint = endpoint or model or options.get("endpoint") or options.get("model") or "fal-ai/meshy/v6/text-to-3d"
    ep = endpoint.lower()
    if "hunyuan" in ep:
        payload = {"prompt": prompt}
        for key in ("generate_type", "enable_pbr", "face_count"):
            if key in options:
                payload[key] = options[key]
    else:
        payload = {
            "prompt": prompt,
            "mode": options.get("mode", "full"),
            "topology": options.get("topology", "triangle"),
            "target_polycount": options.get("target_polycount", 30000),
            "symmetry_mode": options.get("symmetry_mode", "auto"),
            "should_remesh": options.get("should_remesh", True),
            "enable_pbr": options.get("enable_pbr", True),
        }
    client = http or HttpClient()
    result = submit(client, api, endpoint, payload, int(timeout_seconds), poll_interval)
    return _save_model_result(client, result, target_path, endpoint, prompt, metadata_dir)


def rig_model(
    target_path,
    config,
    http=None,
    endpoint=None,
    model_url=None,
    image_file=None,
    prompt=None,
    animate=False,
    metadata_dir=None,
    provider_options=None,
    poll_interval=10,
    timeout_seconds=1800,
    **kwargs,
):
    api = _api(config)
    options = dict(provider_options or {})
    endpoint = endpoint or options.get("model") or "fal-ai/meshy/rigging"
    ep = endpoint.lower()
    source = model_url or options.get("model_url") or ph.to_input_url(None, image_file or options.get("image_file"))
    if "hunyuan-motion" in ep:
        payload = {
            "prompt": prompt or options.get("prompt") or "A person walks forward",
            "output_format": options.get("output_format", "fbx"),
        }
        if options.get("duration") is not None:
            payload["duration"] = options["duration"]
    elif "multi-animation" in ep:
        if not source:
            raise RuntimeError("fal.ai animation needs model_url or a local model file")
        action_ids = options.get("animation_action_ids") or [int(options.get("action_id") or kwargs.get("action_id") or 92)]
        payload = {
            "model_url": source,
            "animation_action_ids": [int(item) for item in action_ids],
            "height_meters": options.get("height_meters", 1.7),
        }
    else:
        if not source:
            raise RuntimeError("fal.ai rigging needs model_url or a local model file")
        payload = {"model_url": source, "height_meters": options.get("height_meters", 1.7)}
        if animate or options.get("enable_animation"):
            payload["enable_animation"] = True
            payload["animation_action_id"] = int(options.get("action_id") or kwargs.get("action_id") or 92)
    client = http or HttpClient()
    result = submit(client, api, endpoint, payload, int(timeout_seconds), poll_interval)
    return _save_model_result(client, result, target_path, endpoint, prompt, metadata_dir)


def remesh(
    target_path,
    config,
    http=None,
    endpoint=None,
    model_url=None,
    image_file=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=10,
    timeout_seconds=1800,
    **kwargs,
):
    api = _api(config)
    options = dict(provider_options or {})
    endpoint = endpoint or options.get("model") or "tripo3d/tripo/remesh"
    source = model_url or options.get("model_url") or ph.to_input_url(None, image_file or options.get("image_file"))
    if not source:
        raise RuntimeError("fal.ai remesh needs model_url or a local model file")
    payload = {"mesh_url": source, "bake": options.get("bake", True)}
    if options.get("quad"):
        payload["quad"] = True
    if options.get("face_limit") is not None:
        payload["face_limit"] = options["face_limit"]
    client = http or HttpClient()
    result = submit(client, api, endpoint, payload, int(timeout_seconds), poll_interval)
    return _save_model_result(client, result, target_path, endpoint, None, metadata_dir)


def _save_model_result(client, result, target_path, endpoint, prompt, metadata_dir):
    files = ph.collect_remote_files(result)
    models = [item for item in files if ph.is_model_ext(ph.ext_from_url(item["url"]))] or files
    if not models:
        raise RuntimeError(f"fal.ai returned no model file: {result}")
    primary_ext = ph.ext_from_url(models[0]["url"]) or "glb"
    target = _apply_ext(Path(target_path), primary_ext)
    ph.download_to(client, models[0]["url"], target)
    extra = _download_extras(client, files, models[0]["url"], target.parent)
    return write_metadata(
        {"provider": "fal", "model": endpoint, "prompt": prompt, "output_paths": [str(target), *extra]},
        metadata_dir or target.parent,
    )


def wildcard(endpoint, input_json, target_path, config, http=None, metadata_dir=None, poll_interval=5, timeout_seconds=1800, **kwargs):
    api = _api(config)
    client = http or HttpClient()
    result = submit(client, api, endpoint, dict(input_json or {}), int(timeout_seconds), poll_interval)
    files = ph.collect_remote_files(result)
    if not files:
        raise RuntimeError(f"fal.ai wildcard returned no files: {result}")
    ext = ph.ext_from_url(files[0]["url"]) or "bin"
    target = _apply_ext(Path(target_path), ext)
    ph.download_to(client, files[0]["url"], target)
    extra = _download_extras(client, files, files[0]["url"], target.parent)
    return write_metadata(
        {"provider": "fal", "model": endpoint, "output_paths": [str(target), *extra]},
        metadata_dir or target.parent,
    )


def _image_input(endpoint, prompt, image_value, options, aspect_ratio, num_images, output_format, resolution):
    ep = endpoint.lower()
    if "gpt-image-2" in ep:
        payload = {
            "prompt": prompt,
            "image_size": options.get("image_size", "auto"),
            "quality": options.get("quality", "medium"),
            "num_images": num_images or options.get("num_images", 1),
            "output_format": output_format or options.get("output_format", "png"),
        }
        if image_value:
            payload["image_urls"] = [image_value]
        return payload
    payload = {
        "prompt": prompt,
        "num_images": num_images or options.get("num_images", 1),
        "output_format": output_format or options.get("output_format", "png"),
        "resolution": resolution or options.get("resolution", "1K"),
        "aspect_ratio": aspect_ratio or options.get("aspect_ratio", "auto"),
        "safety_tolerance": options.get("safety_tolerance", "4"),
    }
    if "/edit" in ep:
        payload["limit_generations"] = options.get("limit_generations", True)
    if image_value:
        payload["image_urls"] = [image_value]
    return payload


def _model_input(endpoint, image_value, options):
    ep = endpoint.lower()
    if "meshy" in ep:
        payload = {"image_url": image_value}
        for key in ("topology", "target_polycount", "symmetry_mode", "should_remesh", "should_texture", "enable_pbr"):
            if key in options:
                payload[key] = options[key]
        return payload
    payload = {"input_image_url": image_value}
    for key in ("generate_type", "enable_pbr", "face_count", "polygon_type"):
        if key in options:
            payload[key] = options[key]
    return payload


def _download_extras(client, files, primary_url, parent):
    saved = []
    for index, item in enumerate(files):
        if item["url"] == primary_url:
            continue
        name = item.get("file_name") or f"asset-{index}.{ph.ext_from_url(item['url']) or 'bin'}"
        path = ph.download_to(client, item["url"], Path(parent) / name)
        saved.append(str(path))
    return saved


def _apply_ext(target, ext):
    ext = (ext or "bin").lower().lstrip(".")
    if ext == "jpeg":
        ext = "jpg"
    if target.suffix.lower().lstrip(".") == ext:
        return target
    return target.with_suffix("." + ext)
