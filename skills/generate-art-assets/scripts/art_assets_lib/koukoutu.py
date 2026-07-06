import time
from pathlib import Path

from .http_client import HttpClient
from .metadata import write_metadata


def remove_background(
    target_path,
    config,
    http=None,
    image_url=None,
    image_file=None,
    image_base64=None,
    poll_interval=1,
    timeout_seconds=900,
    metadata_dir=None,
    **kwargs,
):
    api = config["koukoutu"]
    if not api.get("api_key"):
        raise RuntimeError("Missing koukoutu.api_key in config")
    fields = _build_fields(api, target_path, image_url, image_base64, kwargs.get("provider_options") or {})
    files = {"image_file": Path(image_file)} if image_file else None
    client = http or HttpClient()
    created, _ = client.request_form("POST", "https://async.koukoutu.com/v1/create", _headers(api), fields, files)
    task_id = created.get("data", {}).get("task_id")
    if not task_id:
        raise RuntimeError(f"Koukoutu create response missing task_id: {created}")
    task = _poll(client, api, task_id, fields["model_key"], timeout_seconds, poll_interval)
    result_url = task.get("data", {}).get("result_file")
    if not result_url:
        raise RuntimeError(f"Koukoutu task missing result_file: {task}")
    target = Path(target_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(client.download(result_url, timeout=120))
    return write_metadata(
        {"provider": "koukoutu", "model": fields["model_key"], "task_id": task_id, "output_paths": [str(target)]},
        metadata_dir or target.parent,
    )


def _build_fields(api, target_path, image_url, image_base64, options):
    fields = {
        "model_key": api.get("background_model", "background-removal"),
        "output_format": options.get("output_format") or Path(target_path).suffix.lstrip(".") or "png",
        "crop": str(options.get("crop", 0)),
        "border": str(options.get("border", 0)),
        "response": "url",
    }
    if image_url:
        fields["image_url"] = image_url
    elif image_base64:
        fields["image_base64"] = image_base64
    return fields


def _headers(api):
    return {"X-API-Key": api["api_key"]}


def _poll(client, api, task_id, model_key, timeout_seconds, poll_interval):
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        task, _ = client.request_form(
            "POST",
            "https://async.koukoutu.com/v1/query",
            _headers(api),
            {"task_id": task_id, "model_key": model_key, "response": "url"},
        )
        state = task.get("data", {}).get("state")
        if state == 1:
            return task
        if isinstance(state, int) and state < 0:
            raise RuntimeError(str(task))
        time.sleep(poll_interval)
    raise TimeoutError("Koukoutu task timed out")

