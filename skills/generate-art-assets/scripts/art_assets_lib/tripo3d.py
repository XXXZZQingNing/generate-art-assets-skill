"""Tripo3D model generation, rigging, animation retargeting, and conversion.

Bearer auth against ``https://openapi.tripo3d.ai/v3``: create a task, poll
``/tasks/{id}`` until ``success``, then download ``output.model_url``.
"""

import time
from pathlib import Path

from .http_client import HttpClient
from .metadata import write_metadata
from . import provider_http as ph


def _api(config):
    api = config.get("tripo") or {}
    if not api.get("api_key"):
        raise RuntimeError("Missing tripo.api_key in config")
    return api


def _base(api):
    return api.get("base_url", "https://openapi.tripo3d.ai/v3").rstrip("/")


def _headers(api):
    return {"Authorization": f"Bearer {api['api_key']}"}


def _model_args(api, model, options):
    return {
        "model": model or options.get("model") or api.get("model", "v3.1-20260211"),
        "texture": options.get("texture", api.get("texture", True)),
        "pbr": options.get("pbr", api.get("pbr", True)),
        "texture_quality": options.get("texture_quality", api.get("texture_quality", "detailed")),
    }


def text_to_model(
    prompt,
    target_path,
    config,
    http=None,
    model=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=2,
    timeout_seconds=1800,
    **kwargs,
):
    api = _api(config)
    options = dict(provider_options or {})
    body = {"prompt": prompt, **_model_args(api, model, options)}
    return _run(http, api, "/generation/text-to-model", body, prompt, target_path, metadata_dir, poll_interval, timeout_seconds)


def image_to_model(
    prompt,
    target_path,
    config,
    http=None,
    model=None,
    image_url=None,
    image_file=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=2,
    timeout_seconds=1800,
    **kwargs,
):
    api = _api(config)
    options = dict(provider_options or {})
    client = http or HttpClient()
    source = image_url or options.get("image_url")
    if image_file or options.get("image_file"):
        source = _upload(client, api, Path(image_file or options.get("image_file")), int(timeout_seconds))
    if not source:
        raise RuntimeError("Tripo image-to-model needs image_url or image_file")
    body = {"input": source, **_model_args(api, model, options)}
    for key in ("enable_image_autofix", "orientation"):
        if key in options:
            body[key] = options[key]
    return _run(client, api, "/generation/image-to-model", body, prompt, target_path, metadata_dir, poll_interval, timeout_seconds)


def rig_model(
    target_path,
    config,
    http=None,
    model=None,
    model_url=None,
    image_file=None,
    input_task_id=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=2,
    timeout_seconds=1800,
    **kwargs,
):
    api = _api(config)
    options = dict(provider_options or {})
    client = http or HttpClient()
    source = _model_source(client, api, options, input_task_id, model_url, image_file, timeout_seconds)
    rig_version = model if model and model not in {"animations/rig", "rig"} else (options.get("model") or "v1.0-20240301")
    out_ext = Path(target_path).suffix.lower().lstrip(".")
    out_format = options.get("out_format") or ("fbx" if out_ext == "fbx" else "glb")
    default_rig_type = "quadruped" if rig_version.startswith("v2.5") else "biped"
    body = {
        "input": source,
        "model": rig_version,
        "rig_type": options.get("rig_type", default_rig_type),
        "spec": options.get("spec", "tripo"),
        "out_format": out_format,
    }
    return _run(client, api, "/animations/rig", body, None, target_path, metadata_dir, poll_interval, timeout_seconds)


def retarget_animation(
    target_path,
    config,
    http=None,
    model=None,
    rig_task_id=None,
    input_task_id=None,
    model_url=None,
    animation=None,
    prompt=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=2,
    timeout_seconds=1800,
    **kwargs,
):
    api = _api(config)
    options = dict(provider_options or {})
    client = http or HttpClient()
    source = rig_task_id or input_task_id or options.get("rig_task_id") or options.get("input_task_id") or options.get("input") or model_url or options.get("model_url")
    if not source:
        raise RuntimeError("Tripo animation retarget needs rig_task_id (or input_task_id / model_url)")
    out_ext = Path(target_path).suffix.lower().lstrip(".")
    out_format = options.get("out_format") or ("fbx" if out_ext == "fbx" else "glb")
    body = {"input": source, "out_format": out_format}
    if options.get("animations"):
        body["animations"] = list(options["animations"])
    else:
        preset = animation or options.get("animation") or prompt or "preset:walk"
        if isinstance(preset, str) and not preset.startswith("preset:") and " " not in preset:
            preset = f"preset:{preset}"
        body["animation"] = preset if isinstance(preset, str) and preset.startswith("preset:") else "preset:walk"
    for key in ("bake_animation", "export_with_geometry", "animate_in_place"):
        if key in options:
            body[key] = options[key]
    return _run(client, api, "/animations/retarget", body, prompt, target_path, metadata_dir, poll_interval, timeout_seconds, model_name=model or "animations/retarget")


def convert_model(
    target_path,
    config,
    http=None,
    model=None,
    model_url=None,
    image_file=None,
    input_task_id=None,
    target_formats=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=2,
    timeout_seconds=1800,
    **kwargs,
):
    api = _api(config)
    options = dict(provider_options or {})
    client = http or HttpClient()
    source = _model_source(client, api, options, input_task_id, model_url, image_file, timeout_seconds)
    fmt = options.get("format")
    if not fmt and target_formats:
        fmt = str(target_formats[0]).upper()
    if not fmt:
        ext = Path(target_path).suffix.lower().lstrip(".")
        fmt = "GLTF" if ext in {"", "glb", "gltf"} else ext.upper()
    if fmt == "GLB":
        fmt = "GLTF"
    body = {"input": source, "format": fmt}
    for key in ("quad", "force_symmetry", "face_limit", "flatten_bottom", "texture_size", "texture_format", "bake", "pack_uv", "pivot_to_center_bottom", "scale_factor", "with_animation", "fbx_preset"):
        if key in options:
            body[key] = options[key]
    return _run(client, api, "/models/convert", body, None, target_path, metadata_dir, poll_interval, timeout_seconds, model_name=model or f"models/convert:{fmt}")


def _model_source(client, api, options, input_task_id, model_url, image_file, timeout_seconds):
    source = input_task_id or options.get("input_task_id") or options.get("input") or model_url or options.get("model_url")
    local_file = image_file or options.get("image_file") or options.get("model_file")
    if not source and local_file:
        source = _upload(client, api, Path(local_file), int(timeout_seconds))
    if source and not str(source).startswith(("http://", "https://", "task_", "file_")) and Path(str(source)).exists():
        source = _upload(client, api, Path(str(source)), int(timeout_seconds))
    if not source:
        raise RuntimeError("Tripo needs input_task_id, model_url, or local model file")
    return source


def _run(http, api, path, body, prompt, target_path, metadata_dir, poll_interval, timeout_seconds, model_name=None):
    client = http or HttpClient()
    data, _ = ph.post_json(client, _base(api) + path, _headers(api), body, int(timeout_seconds))
    _check_code(data)
    task_id = (data.get("data") or {}).get("task_id")
    if not task_id:
        raise RuntimeError(f"Tripo did not return a task id: {data}")
    task = _poll(client, api, task_id, poll_interval, timeout_seconds)
    url = (task.get("output") or {}).get("model_url") or (task.get("output") or {}).get("model")
    if not url:
        raise RuntimeError(f"Tripo task had no model url: {task}")
    ext = ph.ext_from_url(url) or "glb"
    target = _apply_ext(Path(target_path), ext)
    ph.download_to(client, url, target)
    return write_metadata(
        {"provider": "tripo", "model": model_name or body.get("model") or path.lstrip("/"), "prompt": prompt, "task_id": task_id, "output_paths": [str(target)]},
        metadata_dir or target.parent,
    )


def _poll(client, api, task_id, poll_interval, timeout_seconds):
    deadline = time.time() + max(int(timeout_seconds), 1)
    while time.time() < deadline:
        data, _ = ph.get_json(client, _base(api) + "/tasks/" + task_id, _headers(api), 120)
        _check_code(data)
        task = data.get("data") or {}
        status = (task.get("status") or "").lower()
        if status == "success":
            return task
        if status in {"failed", "cancelled", "banned", "error"}:
            raise RuntimeError(f"Tripo task {status}: {task}")
        time.sleep(poll_interval)
    raise TimeoutError("Tripo task timed out")


def _upload(client, api, image_file, timeout):
    data, _ = client.request_form(
        "POST",
        _base(api) + "/files",
        _headers(api),
        fields={},
        files={"file": Path(image_file)},
        timeout=timeout,
    )
    _check_code(data)
    token = (data.get("data") or {}).get("file_token")
    if not token:
        raise RuntimeError(f"Tripo upload did not return a file_token: {data}")
    return token


def _check_code(data):
    code = data.get("code")
    if code not in (None, 0, "0"):
        raise RuntimeError(f"Tripo error {code}: {data.get('message') or data}")


def _apply_ext(target, ext):
    ext = (ext or "glb").lower().lstrip(".")
    if target.suffix.lower().lstrip(".") == ext:
        return target
    return target.with_suffix("." + ext)
