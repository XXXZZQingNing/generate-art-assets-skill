from pathlib import Path

from .apiyi import plan_image_generation
from .manifest import load_manifest


IMAGE_TYPES = {"image", "texture", "ui-sprite"}
PROMPT_TYPES = {"image", "texture", "ui-sprite", "model-3d"}


def preview_manifest(path, config, output_root=None):
    output_root = Path(output_root or config["output"]["default_dir"])
    items = []
    for item in load_manifest(path):
        entry = {
            "id": item["id"],
            "type": item["type"],
            "target_path": str(output_root / item["target_path"]),
            "postprocess": item.get("postprocess") or [],
        }
        if item.get("prompt"):
            entry["prompt"] = item["prompt"]
        if item.get("size"):
            entry["size"] = item["size"]
        if item.get("format"):
            entry["format"] = item["format"]
        entry["planned"] = _plan_item(item, config)
        items.append(entry)
    return {"output_root": str(output_root), "items": items, "count": len(items)}


def format_preview_text(preview):
    lines = [
        f"Output root: {preview['output_root']}",
        f"Items: {preview['count']}",
        "",
    ]
    for index, item in enumerate(preview["items"], start=1):
        lines.append(f"{index}. [{item['id']}] {item['type']} -> {item['target_path']}")
        if item.get("prompt"):
            lines.append(f"   prompt: {item['prompt']}")
        if item.get("size"):
            lines.append(f"   size: {item['size']}")
        if item.get("format"):
            lines.append(f"   format: {item['format']}")
        if item.get("postprocess"):
            lines.append(f"   postprocess: {', '.join(item['postprocess'])}")
        planned = item["planned"]
        lines.append(f"   planned: {planned['provider']} / {planned['model']} ({planned['protocol']})")
        for key in ("aspect_ratio", "image_size", "target_formats", "fallback_reason"):
            if planned.get(key):
                lines.append(f"   {key}: {planned[key]}")
        lines.append("")
    lines.append("Review prompts above. After explicit approval, run with --confirmed.")
    return "\n".join(lines)


def _plan_item(item, config):
    kind = item["type"]
    options = item.get("provider_options") or {}
    if kind in IMAGE_TYPES:
        return plan_image_generation(
            item["prompt"],
            item["target_path"],
            config,
            provider_options=options,
            size=item.get("size"),
            output_format=item.get("format"),
        )
    if kind == "model-3d":
        meshy = config["meshy"]
        return {
            "provider": "meshy",
            "model": options.get("ai_model") or meshy.get("ai_model", "latest"),
            "protocol": "meshy-text-to-3d",
            "target_formats": options.get("target_formats") or meshy.get("target_formats", ["fbx", "glb"]),
            "prompt": item["prompt"],
        }
    if kind == "cutout":
        return {
            "provider": "koukoutu",
            "model": config["koukoutu"].get("background_model", "background-removal"),
            "protocol": "koukoutu-async",
        }
    if kind in {"rig", "animation", "convert"}:
        return {
            "provider": "meshy",
            "model": config["meshy"].get("ai_model", "latest"),
            "protocol": f"meshy-{kind}",
            "target_formats": options.get("target_formats") or config["meshy"].get("target_formats", ["fbx", "glb"]),
        }
    return {"provider": "unknown", "model": "unknown", "protocol": kind}
