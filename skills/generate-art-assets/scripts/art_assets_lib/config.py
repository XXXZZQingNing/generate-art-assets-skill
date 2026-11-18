import copy
import json
import os
from pathlib import Path

from . import catalog
from .apiyi_models import DEFAULT_ASPECT_RATIO, DEFAULT_IMAGE_MODEL


def default_config():
    return {
        "apiyi": {
            "api_key": "",
            "base_url": "https://api.apiyi.com",
            "image_model": DEFAULT_IMAGE_MODEL,
            "aspect_ratio": DEFAULT_ASPECT_RATIO,
        },
        "runninghub": {
            "api_key": "",
            "base_url": "https://www.runninghub.ai",
            "timeout_sec": 90,
            "params": {
                "image_transport": "base64",
                "resolution": "2k",
                "quality": "high",
                "background": "auto",
                "output_format": "png",
                "frame_count": 9,
                "frame_duration_ms": 200,
            },
        },
        "volcengine": {
            "api_key": "",
            "base_url": "https://ark.cn-beijing.volces.com",
            "params": {
                "size": "2K",
                "output_format": "png",
                "watermark": False,
                "web_search": False,
            },
        },
        "fal": {
            "api_key": "",
            "queue_base_url": "https://queue.fal.run",
        },
        "tripo": {
            "api_key": "",
            "base_url": "https://openapi.tripo3d.ai/v3",
            "model": "v3.1-20260211",
            "texture": True,
            "pbr": True,
            "texture_quality": "detailed",
        },
        "cutout": {
            "provider": "koukoutu",
            "koukoutu": {
                "api_key": "",
                "background_model": "background-removal",
            },
            "picwish": {
                "api_key": "",
            },
        },
        "koukoutu": {
            "api_key": "",
            "background_model": "background-removal",
        },
        "meshy": {
            "api_key": "",
            "base_url": "https://api.meshy.ai",
            "ai_model": "latest",
            "target_formats": ["fbx", "glb"],
        },
        "three_d": {
            "provider": "hunyuan3d",
        },
        "hunyuan3d": {
            "secret_id": "",
            "secret_key": "",
            "region": "ap-guangzhou",
            "endpoint": "ai3d.tencentcloudapi.com",
            "generation_mode": "pro",
            "model": "3.1",
            "target_formats": ["glb", "fbx"],
            "enable_pbr": True,
            "face_count": 100000,
            "generate_type": "Normal",
        },
        "output": {
            "default_dir": str(Path.home() / ".generate-art-assets" / "outputs"),
        },
        "use_cases": catalog.default_use_cases(),
    }


def default_config_path():
    home = Path(os.environ.get("USERPROFILE") or Path.home())
    return home / ".generate-art-assets" / "config.json"


def _merge(defaults, values):
    result = copy.deepcopy(defaults)
    for key, value in (values or {}).items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge(result[key], value)
        else:
            result[key] = value
    return result


def load_config(path=None):
    path = Path(path or default_config_path())
    if not path.exists():
        return default_config()
    data = json.loads(path.read_text(encoding="utf-8"))
    return _merge(default_config(), data)


def save_config(config, path=None):
    path = Path(path or default_config_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def redact_secrets(value):
    if isinstance(value, dict):
        redacted = {}
        for key, child in value.items():
            lowered = key.lower()
            if isinstance(child, str) and ("key" in lowered or "token" in lowered or "secret" in lowered):
                redacted[key] = "***" if child else ""
            else:
                redacted[key] = redact_secrets(child)
        return redacted
    if isinstance(value, list):
        return [redact_secrets(item) for item in value]
    return value
