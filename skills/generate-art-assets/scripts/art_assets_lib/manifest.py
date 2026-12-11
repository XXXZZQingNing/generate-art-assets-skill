import json
from pathlib import Path

from . import catalog


SUPPORTED_TYPES = {
    "image",
    "svg",
    "gif",
    "video",
    "cutout",
    "layer-decomposition",
    "upsample",
    "dense-perception",
    "texture",
    "ui-sprite",
    "model-3d",
    "rig",
    "animation",
    "convert",
}

PROMPT_TYPES = {"image", "svg", "gif", "texture", "ui-sprite"}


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
    if item["type"] == "model-3d":
        opts = item.get("provider_options") or {}
        has_img = bool(
            opts.get("image_url")
            or opts.get("image_file")
            or opts.get("image_urls")
            or opts.get("image_files")
            or opts.get("front_image_url")
            or opts.get("front_image_file")
        )
        if not item.get("prompt") and not has_img:
            raise ManifestError(f"item {item['id']} missing required field: prompt or provider_options.image_url")
    if item["type"] == "layer-decomposition":
        opts = item.get("provider_options") or {}
        if not opts.get("image_url") and not opts.get("image_file"):
            raise ManifestError(
                f"item {item['id']} missing required field: provider_options.image_url or provider_options.image_file"
            )
    if item["type"] == "upsample":
        opts = item.get("provider_options") or {}
        if not (opts.get("image_url") or opts.get("image_file") or opts.get("image_urls") or opts.get("image_files")):
            raise ManifestError(
                f"item {item['id']} missing required field: provider_options.image_url(s) or image_file(s)"
            )
    if item["type"] == "dense-perception":
        opts = item.get("provider_options") or {}
        if not opts.get("image_url") and not opts.get("image_file"):
            raise ManifestError(
                f"item {item['id']} missing required field: provider_options.image_url or provider_options.image_file"
            )
        if not opts.get("task"):
            raise ManifestError(f"item {item['id']} missing required field: provider_options.task")
    if item["type"] == "video":
        opts = item.get("provider_options") or {}
        if not item.get("prompt") and not opts.get("draft_task_id"):
            raise ManifestError(
                f"item {item['id']} missing required field: prompt or provider_options.draft_task_id"
            )
    if item.get("use_case"):
        if catalog.category(item["use_case"]) is None:
            raise ManifestError(f"item {item['id']} has unknown use_case: {item['use_case']}")
        if item.get("step") and catalog.step(item["use_case"], item["step"]) is None:
            raise ManifestError(f"item {item['id']} has unknown step '{item['step']}' for use_case {item['use_case']}")
    normalized = dict(item)
    normalized.setdefault("provider_options", {})
    normalized.setdefault("postprocess", [])
    if not isinstance(normalized["provider_options"], dict):
        raise ManifestError(f"item {item['id']} provider_options must be an object")
    return normalized
