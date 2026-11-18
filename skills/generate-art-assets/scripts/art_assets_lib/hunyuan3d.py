import hashlib
import hmac
import json
import time
from datetime import datetime, timezone
from pathlib import Path

from .http_client import HttpClient
from .metadata import write_metadata


SERVICE = "ai3d"
API_VERSION = "2025-05-13"
DEFAULT_ENDPOINT = "ai3d.tencentcloudapi.com"
PRO_DEFAULT_FORMATS = {"obj", "glb"}
PRO_EXTRA_FORMATS = {"stl", "usdz", "fbx"}
CONVERT_FORMATS = {"stl", "usdz", "fbx", "mp4", "gif"}


def build_signed_headers(api, action, payload, timestamp=None):
    timestamp = int(time.time() if timestamp is None else timestamp)
    endpoint = api.get("endpoint") or DEFAULT_ENDPOINT
    region = api.get("region") or "ap-guangzhou"
    secret_id = api.get("secret_id")
    secret_key = api.get("secret_key")
    if not secret_id or not secret_key:
        raise RuntimeError("Missing hunyuan3d.secret_id or hunyuan3d.secret_key in config")

    body = _json_bytes(payload)
    date = datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d")
    canonical_headers = (
        "content-type:application/json\n"
        f"host:{endpoint}\n"
        f"x-tc-action:{action.lower()}\n"
    )
    signed_headers = "content-type;host;x-tc-action"
    canonical_request = "\n".join(
        [
            "POST",
            "/",
            "",
            canonical_headers,
            signed_headers,
            hashlib.sha256(body).hexdigest(),
        ]
    )
    credential_scope = f"{date}/{SERVICE}/tc3_request"
    string_to_sign = "\n".join(
        [
            "TC3-HMAC-SHA256",
            str(timestamp),
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )
    secret_date = _sign(("TC3" + secret_key).encode("utf-8"), date)
    secret_service = _sign(secret_date, SERVICE)
    secret_signing = _sign(secret_service, "tc3_request")
    signature = hmac.new(secret_signing, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    return {
        "Authorization": (
            "TC3-HMAC-SHA256 "
            f"Credential={secret_id}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        ),
        "Content-Type": "application/json",
        "Host": endpoint,
        "X-TC-Action": action,
        "X-TC-Version": API_VERSION,
        "X-TC-Region": region,
        "X-TC-Timestamp": str(timestamp),
    }


def generate_3d(prompt, target_path, config, http=None, image_url=None, metadata_dir=None, **kwargs):
    api, client = config["hunyuan3d"], http or HttpClient()
    options = _options(kwargs)
    mode = options.get("generation_mode") or api.get("generation_mode", "pro")
    if mode != "pro":
        raise RuntimeError("Only hunyuan3d generation_mode='pro' is supported in this release")
    formats = _target_formats(kwargs, options, api)
    payload = _generation_payload(prompt, image_url or options.get("image_url"), api, options, formats)
    task_id, task = _run_async_job(
        client,
        api,
        "SubmitHunyuanTo3DProJob",
        "QueryHunyuanTo3DProJob",
        payload,
        kwargs.get("timeout_seconds", 1800),
        kwargs.get("poll_interval", 5),
    )
    paths = _download_result_files(client, task, Path(target_path), formats)
    return write_metadata(
        {
            "provider": "hunyuan3d",
            "model": f"pro-{payload.get('Model', api.get('model', '3.1'))}",
            "prompt": prompt,
            "task_id": task_id,
            "output_paths": [str(path) for path in paths],
        },
        metadata_dir or Path(target_path).parent,
    )


def rig(target_path, config, http=None, model_url=None, file_type=None, motion_type=None, metadata_dir=None, **kwargs):
    if not model_url:
        raise RuntimeError("Hunyuan rig requires model_url")
    api, client = config["hunyuan3d"], http or HttpClient()
    payload = {"File3D": {"Url": model_url, "Type": (file_type or kwargs.get("file_type") or "FBX").upper()}}
    motion = motion_type if motion_type is not None else kwargs.get("motion_type")
    if motion is not None:
        payload["MotionType"] = int(motion)
    task_id, task = _run_async_job(
        client,
        api,
        "SubmitAutoRiggingJob",
        "DescribeAutoRiggingJob",
        payload,
        kwargs.get("timeout_seconds", 1800),
        kwargs.get("poll_interval", 5),
    )
    paths = _download_result_files(client, task, Path(target_path), kwargs.get("target_formats"))
    return write_metadata(
        {"provider": "hunyuan3d", "model": "auto-rigging", "task_id": task_id, "output_paths": [str(p) for p in paths]},
        metadata_dir or Path(target_path).parent,
    )


def animate(target_path, config, http=None, prompt=None, metadata_dir=None, **kwargs):
    prompt = prompt or kwargs.get("animation_prompt")
    if not prompt:
        raise RuntimeError("Hunyuan animation requires prompt")
    api, client = config["hunyuan3d"], http or HttpClient()
    payload = {
        "Prompt": prompt,
        "Model": kwargs.get("model") or kwargs.get("motion_model") or "HY-Motion-1.0",
        "Duration": int(kwargs.get("duration", 5)),
        "EnableMesh": _bool(kwargs.get("enable_mesh", True)),
    }
    if kwargs.get("enable_rewrite") is not None:
        payload["EnableRewrite"] = _bool(kwargs["enable_rewrite"])
    if kwargs.get("enable_duration_est") is not None:
        payload["EnableDurationEst"] = _bool(kwargs["enable_duration_est"])
    retarget = kwargs.get("retarget_file") or kwargs.get("model_url")
    if retarget:
        payload["RetargetFile"] = {"Url": retarget, "Type": (kwargs.get("file_type") or "FBX").upper()}
    task_id, task = _run_async_job(
        client,
        api,
        "SubmitHunyuanTo3DMotionJob",
        "DescribeHunyuanTo3DMotionJob",
        payload,
        kwargs.get("timeout_seconds", 1800),
        kwargs.get("poll_interval", 5),
    )
    paths = _download_result_files(client, task, Path(target_path), kwargs.get("target_formats") or ["fbx"])
    return write_metadata(
        {"provider": "hunyuan3d", "model": payload["Model"], "prompt": prompt, "task_id": task_id, "output_paths": [str(p) for p in paths]},
        metadata_dir or Path(target_path).parent,
    )


def convert(target_path, config, http=None, model_url=None, target_formats=None, metadata_dir=None, **kwargs):
    if not model_url:
        raise RuntimeError("Hunyuan convert requires model_url")
    api, client = config["hunyuan3d"], http or HttpClient()
    formats = _convert_formats(target_path, target_formats or kwargs.get("target_formats"))
    paths = []
    request_ids = []
    for fmt in formats:
        response = _request_action(client, api, "Convert3DFormat", {"File3D": model_url, "Format": fmt.upper()})
        request_ids.append(response.get("RequestId"))
        url = response.get("ResultFile3D")
        if not url:
            raise RuntimeError(f"Hunyuan convert response missing ResultFile3D: {response}")
        target = Path(target_path)
        out = target if target.suffix.lstrip(".").lower() == fmt else target.with_suffix("." + fmt)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(client.download(url, timeout=120))
        paths.append(out)
    return write_metadata(
        {"provider": "hunyuan3d", "model": "convert", "request_id": ",".join(filter(None, request_ids)), "output_paths": [str(p) for p in paths]},
        metadata_dir or Path(target_path).parent,
    )


def _generation_payload(prompt, image_url, api, options, formats):
    extra = [fmt for fmt in formats if fmt not in PRO_DEFAULT_FORMATS]
    unsupported = [fmt for fmt in extra if fmt not in PRO_EXTRA_FORMATS]
    if unsupported:
        raise RuntimeError(f"Hunyuan Pro cannot generate {unsupported}; use convert for additional formats")
    if len(extra) > 1:
        raise RuntimeError("Hunyuan Pro supports default OBJ/GLB plus one extra ResultFormat; use convert for additional formats")
    payload = {
        "Model": options.get("model") or api.get("model", "3.1"),
        "EnablePBR": _bool(options.get("enable_pbr", api.get("enable_pbr", True))),
        "FaceCount": int(options.get("face_count", api.get("face_count", 100000))),
        "GenerateType": options.get("generate_type") or api.get("generate_type", "Normal"),
    }
    if image_url:
        payload["ImageUrl"] = image_url
    elif prompt:
        payload["Prompt"] = prompt
    else:
        raise RuntimeError("Hunyuan 3D generation requires prompt or image_url")
    if extra:
        payload["ResultFormat"] = extra[0].upper()
    if options.get("polygon_type"):
        payload["PolygonType"] = options["polygon_type"]
    return payload


def _run_async_job(client, api, submit_action, query_action, payload, timeout_seconds, poll_interval):
    created = _request_action(client, api, submit_action, payload)
    task_id = created.get("JobId")
    if not task_id:
        raise RuntimeError(f"Hunyuan submit response missing JobId: {created}")
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        task = _request_action(client, api, query_action, {"JobId": task_id})
        status = task.get("Status")
        if status == "DONE":
            return task_id, task
        if status == "FAIL":
            code = task.get("ErrorCode") or "HunyuanTaskFailed"
            message = task.get("ErrorMessage") or str(task)
            raise RuntimeError(f"{code}: {message}")
        if status not in {"WAIT", "RUN"}:
            raise RuntimeError(f"Unknown Hunyuan task status: {status}")
        time.sleep(poll_interval)
    raise TimeoutError("Hunyuan 3D task timed out")


def _request_action(client, api, action, payload):
    data, _headers = client.request_json(
        "POST",
        "https://" + (api.get("endpoint") or DEFAULT_ENDPOINT),
        headers=build_signed_headers(api, action, payload),
        payload=payload,
        timeout=120,
    )
    return data.get("Response") if isinstance(data, dict) and "Response" in data else data


def _download_result_files(client, task, target, requested_formats=None):
    files = task.get("ResultFile3Ds") or []
    if not files:
        raise RuntimeError(f"Hunyuan task response has no ResultFile3Ds: {task}")
    requested = [fmt.lower() for fmt in (requested_formats or []) if fmt]
    outputs = []
    target.parent.mkdir(parents=True, exist_ok=True)
    for item in files:
        fmt = str(item.get("Type") or "").lower()
        url = item.get("Url")
        if not url:
            continue
        if requested and fmt and fmt not in requested:
            continue
        suffix = fmt or target.suffix.lstrip(".").lower() or "bin"
        out = target if target.suffix.lstrip(".").lower() == suffix else target.with_suffix("." + suffix)
        out.write_bytes(client.download(url, timeout=120))
        outputs.append(out)
    if not outputs:
        raise RuntimeError(f"Hunyuan response has no requested format URLs: {requested or 'any'}")
    return outputs


def _target_formats(kwargs, options, api):
    return [fmt.lower() for fmt in (kwargs.get("target_formats") or options.get("target_formats") or api.get("target_formats", ["glb", "fbx"]))]


def _convert_formats(target_path, formats):
    values = [fmt.lower() for fmt in (formats or []) if fmt]
    if not values:
        suffix = Path(target_path).suffix.lstrip(".").lower()
        values = [suffix] if suffix else ["fbx"]
    unsupported = [fmt for fmt in values if fmt not in CONVERT_FORMATS]
    if unsupported:
        raise RuntimeError(f"Hunyuan convert supports {sorted(CONVERT_FORMATS)}, not {unsupported}")
    return values


def _options(kwargs):
    options = dict(kwargs.get("provider_options") or {})
    for key, value in kwargs.items():
        if key not in {"provider_options", "http", "metadata_dir"} and value is not None:
            options.setdefault(key, value)
    options.pop("provider", None)
    return options


def _bool(value):
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def _json_bytes(payload):
    return json.dumps(payload).encode("utf-8")


def _sign(key, message):
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).digest()
