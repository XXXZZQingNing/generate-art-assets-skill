import time
from pathlib import Path

from .http_client import HttpClient
from .metadata import write_metadata


def generate_3d(prompt, target_path, config, http=None, refine=True, image_url=None, metadata_dir=None, **kwargs):
    api, client = config["meshy"], http or HttpClient()
    if not api.get("api_key"):
        raise RuntimeError("Missing meshy.api_key in config")
    options = dict(kwargs.get("provider_options") or {})
    formats = kwargs.get("target_formats") or options.get("target_formats") or api.get("target_formats", ["fbx", "glb"])
    ai_model = kwargs.get("ai_model") or options.get("ai_model") or api.get("ai_model", "latest")
    task_id = _create_generation(client, api, prompt, image_url, options, ai_model, formats)
    task = _poll(client, api, _generation_endpoint(image_url), task_id, kwargs.get("timeout_seconds", 1800), kwargs.get("poll_interval", 5))
    if refine and not image_url:
        task_id = _create_refine(client, api, task_id, formats)
        task = _poll(client, api, "/openapi/v2/text-to-3d", task_id, kwargs.get("timeout_seconds", 1800), kwargs.get("poll_interval", 5))
    paths = _download_formats(client, task, Path(target_path), formats)
    return write_metadata(
        {"provider": "meshy", "model": ai_model, "prompt": prompt, "task_id": task_id, "output_paths": [str(p) for p in paths]},
        metadata_dir or Path(target_path).parent,
    )


def rig(target_path, config, http=None, model_url=None, input_task_id=None, height_meters=None, metadata_dir=None):
    payload = {k: v for k, v in {"model_url": model_url, "input_task_id": input_task_id, "height_meters": height_meters}.items() if v}
    return _run_meshy_job(config, http, "/openapi/v1/rigging", payload, target_path, metadata_dir)


def animate(target_path, config, http=None, rig_task_id=None, action_id=1, fps=30, metadata_dir=None):
    payload = {"rig_task_id": rig_task_id, "action_id": int(action_id), "post_process": True, "fps": int(fps)}
    return _run_meshy_job(config, http, "/openapi/v1/animations", payload, target_path, metadata_dir)


def convert(target_path, config, http=None, model_url=None, input_task_id=None, target_formats=None, metadata_dir=None):
    formats = target_formats or config["meshy"].get("target_formats", ["fbx", "glb"])
    payload = {"target_formats": formats, **{k: v for k, v in {"model_url": model_url, "input_task_id": input_task_id}.items() if v}}
    return _run_meshy_job(config, http, "/openapi/v1/convert", payload, target_path, metadata_dir)


def _create_generation(client, api, prompt, image_url, options, ai_model, formats):
    endpoint = _generation_endpoint(image_url)
    payload = {key: value for key, value in options.items() if key not in {"ai_model", "target_formats"}}
    payload["ai_model"] = ai_model
    if image_url:
        payload.update({"image_url": image_url, "should_texture": True, "enable_pbr": True})
    else:
        payload.update({"mode": "preview", "prompt": prompt, "should_remesh": True, "target_formats": formats})
    data, _ = client.request_json("POST", api["base_url"].rstrip("/") + endpoint, _headers(api), payload, timeout=120)
    return data["result"]


def _create_refine(client, api, preview_task_id, formats):
    payload = {"mode": "refine", "preview_task_id": preview_task_id, "enable_pbr": True, "target_formats": formats}
    data, _ = client.request_json("POST", api["base_url"].rstrip("/") + "/openapi/v2/text-to-3d", _headers(api), payload, timeout=120)
    return data["result"]


def _run_meshy_job(config, http, endpoint, payload, target_path, metadata_dir):
    api, client = config["meshy"], http or HttpClient()
    data, _ = client.request_json("POST", api["base_url"].rstrip("/") + endpoint, _headers(api), payload, timeout=120)
    task_id = data["result"]
    task = _poll(client, api, endpoint, task_id, 1800, 5)
    paths = _download_formats(client, task, Path(target_path), payload.get("target_formats") or api.get("target_formats", ["fbx", "glb"]))
    return write_metadata({"provider": "meshy", "model": api.get("ai_model", "latest"), "task_id": task_id, "output_paths": [str(p) for p in paths]}, metadata_dir or Path(target_path).parent)


def _poll(client, api, endpoint, task_id, timeout_seconds, poll_interval):
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        task, _ = client.request_json("GET", f"{api['base_url'].rstrip('/')}{endpoint}/{task_id}", {"Authorization": f"Bearer {api['api_key']}"}, timeout=30)
        status = task.get("status")
        if status == "SUCCEEDED":
            return task
        if status in {"FAILED", "CANCELED"}:
            error = task.get("task_error") or task
            raise RuntimeError(error.get("message") if isinstance(error, dict) else str(error))
        time.sleep(poll_interval)
    raise TimeoutError("Meshy task timed out")


def _download_formats(client, task, target, formats):
    urls = task.get("model_urls") or {}
    paths = []
    target.parent.mkdir(parents=True, exist_ok=True)
    for fmt in formats:
        url = urls.get(fmt) if isinstance(urls, dict) else None
        if not url:
            continue
        out = target if target.suffix.lstrip(".").lower() == fmt.lower() else target.with_suffix("." + fmt)
        out.write_bytes(client.download(url, timeout=120))
        paths.append(out)
    if not paths:
        raise RuntimeError(f"Meshy response has no requested format URLs: {formats}")
    return paths


def _headers(api):
    return {"Authorization": f"Bearer {api['api_key']}", "Content-Type": "application/json"}


def _generation_endpoint(image_url):
    return "/openapi/v1/image-to-3d" if image_url else "/openapi/v2/text-to-3d"
