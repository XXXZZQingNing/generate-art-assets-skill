import copy
import json
import os
from pathlib import Path


def default_config():
    return {
        "apiyi": {
            "api_key": "",
            "base_url": "https://api.apiyi.com",
            "image_model": "gemini-3-pro-image-preview",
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
        "output": {
            "default_dir": str(Path.home() / ".generate-art-assets" / "outputs"),
        },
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
            if isinstance(child, str) and ("key" in key.lower() or "token" in key.lower()):
                redacted[key] = "***" if child else ""
            else:
                redacted[key] = redact_secrets(child)
        return redacted
    if isinstance(value, list):
        return [redact_secrets(item) for item in value]
    return value

