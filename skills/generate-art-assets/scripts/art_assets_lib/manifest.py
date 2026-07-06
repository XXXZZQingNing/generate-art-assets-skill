import json
from pathlib import Path


SUPPORTED_TYPES = {
    "image",
    "cutout",
    "texture",
    "ui-sprite",
    "model-3d",
    "rig",
    "animation",
    "convert",
}

PROMPT_TYPES = {"image", "texture", "ui-sprite", "model-3d"}


class ManifestError(ValueError):
    pass


def validate_manifest_data(data):
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        raise ManifestError("manifest must contain an items array")
    return [_validate_item(item, index) for index, item in enumerate(data["items"])]


def load_manifest(path):
    return validate_manifest_data(json.loads(Path(path).read_text(encoding="utf-8-sig")))


def _validate_item(item, index):
    if not isinstance(item, dict):
        raise ManifestError(f"item {index} must be an object")
    for field in ("id", "type", "target_path"):
        if not item.get(field):
            raise ManifestError(f"item {index} missing required field: {field}")
    if item["type"] not in SUPPORTED_TYPES:
        raise ManifestError(f"item {item['id']} has unsupported type: {item['type']}")
    if item["type"] in PROMPT_TYPES and not item.get("prompt"):
        raise ManifestError(f"item {item['id']} missing required field: prompt")
    normalized = dict(item)
    normalized.setdefault("provider_options", {})
    normalized.setdefault("postprocess", [])
    if not isinstance(normalized["provider_options"], dict):
        raise ManifestError(f"item {item['id']} provider_options must be an object")
    return normalized
