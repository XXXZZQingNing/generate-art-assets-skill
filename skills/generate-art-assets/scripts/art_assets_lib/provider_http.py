"""Small shared helpers for the newer HTTP providers (RunningHub, Volcengine,
fal.ai, Tripo3D, cutout).

They build on :class:`http_client.HttpClient` so tests can inject a fake, and
they turn ``urllib`` HTTP errors into clean ``RuntimeError`` messages.
"""

import base64
import json
import mimetypes
import urllib.error
from pathlib import Path


_IMAGE_EXTS = {"png", "jpg", "jpeg", "webp", "gif"}
_MODEL_EXTS = {"glb", "gltf", "fbx", "obj", "stl", "usdz"}


def data_uri(path):
    path = Path(path)
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def to_input_url(image_url=None, image_file=None):
    """Return a value usable as a model input image.

    A remote URL is passed through; a local file is inlined as a ``data:`` URI
    (matching the image-blaster and photobooth default of base64 transport).
    """
    if image_url:
        return image_url
    if image_file:
        return data_uri(image_file)
    return None


def post_json(client, url, headers, payload, timeout=120):
    try:
        data, response_headers = client.request_json("POST", url, headers=headers, payload=payload, timeout=timeout)
        return data, response_headers
    except urllib.error.HTTPError as exc:
        raise RuntimeError(_http_error(exc)) from exc


def get_json(client, url, headers, timeout=120):
    try:
        data, response_headers = client.request_json("GET", url, headers=headers, payload=None, timeout=timeout)
        return data, response_headers
    except urllib.error.HTTPError as exc:
        raise RuntimeError(_http_error(exc)) from exc


def delete_json(client, url, headers, timeout=120):
    try:
        data, response_headers = client.request_json("DELETE", url, headers=headers, payload=None, timeout=timeout)
        return data, response_headers
    except urllib.error.HTTPError as exc:
        raise RuntimeError(_http_error(exc)) from exc


def _http_error(exc):
    try:
        raw = exc.read().decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001 - defensive, body may be unreadable
        raw = ""
    try:
        body = json.loads(raw)
        if isinstance(body, dict):
            error = body.get("error")
            if isinstance(error, dict) and error.get("message"):
                raw = str(error["message"])
            elif body.get("message"):
                raw = str(body["message"])
            elif body.get("msg"):
                raw = str(body["msg"])
    except (json.JSONDecodeError, ValueError):
        pass
    return f"HTTP {exc.code}: {raw[:300] or getattr(exc, 'reason', '')}"


def ext_from_content_type(content_type, fallback="png"):
    value = (content_type or "").split(";")[0].strip().lower()
    if value.startswith("image/"):
        candidate = value.split("/", 1)[1]
        if candidate == "jpeg":
            return "jpg"
        return candidate
    if value in {"model/gltf-binary"}:
        return "glb"
    if value == "video/mp4":
        return "mp4"
    if value == "video/quicktime":
        return "mov"
    return fallback


def ext_from_url(url, fallback=None):
    suffix = Path(url.split("?", 1)[0]).suffix.lstrip(".").lower()
    if suffix:
        return "jpg" if suffix == "jpeg" else suffix
    return fallback


def download_to(client, url, target, timeout=180):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(client.download(url, timeout=timeout))
    return target


def collect_remote_files(obj, _seen=None):
    """Walk a result payload and yield ``{"url", "file_name", "content_type"}``
    dicts for every nested object that has a string ``url`` (fal.ai style)."""
    results = []
    if isinstance(obj, dict):
        url = obj.get("url")
        if isinstance(url, str) and url.startswith("http"):
            results.append(
                {
                    "url": url,
                    "file_name": obj.get("file_name"),
                    "content_type": obj.get("content_type"),
                }
            )
        for value in obj.values():
            results.extend(collect_remote_files(value))
    elif isinstance(obj, list):
        for item in obj:
            results.extend(collect_remote_files(item))
    return results


def is_image_ext(ext):
    return (ext or "").lower() in _IMAGE_EXTS


def is_model_ext(ext):
    return (ext or "").lower() in _MODEL_EXTS
