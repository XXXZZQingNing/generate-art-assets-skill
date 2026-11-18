from pathlib import Path

from . import catalog
from .apiyi import plan_image_generation
from .images import default_image_step, infer_provider
from .manifest import load_manifest
from .three_d import plan_3d


IMAGE_TYPES = {"image", "texture", "ui-sprite"}
PROMPT_TYPES = {"image", "gif", "texture", "ui-sprite", "model-3d"}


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
        if item.get("use_case"):
            entry["use_case"] = item["use_case"]
        if item.get("step"):
            entry["step"] = item["step"]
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
        if item.get("use_case"):
            step_label = f".{item['step']}" if item.get("step") else ""
            lines.append(f"   use_case: {item['use_case']}{step_label}")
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
        for key in ("size", "aspect_ratio", "image_size", "target_formats", "fallback_reason", "size_error", "size_warning"):
            if planned.get(key):
                lines.append(f"   {key}: {planned[key]}")
        lines.append("")
    lines.append("Review prompts above. After explicit approval, run with --confirmed.")
    return "\n".join(lines)


def _plan_item(item, config):
    kind = item["type"]
    options = dict(item.get("provider_options") or {})
    use_case = item.get("use_case")
    step = item.get("step")

    if kind == "gif":
        entry = catalog.resolve(config, use_case or "frontend-2d", step or "gif")
        return {
            "provider": entry["provider"],
            "model": options.get("model") or entry["model"],
            "protocol": "runninghub-gif",
            "size": item.get("size") or "auto",
            "prompt": item["prompt"],
        }

    if kind in IMAGE_TYPES:
        provider = options.get("provider")
        model = options.get("model")
        if use_case and not provider:
            entry = catalog.resolve(config, use_case, step or default_image_step(use_case))
            provider = entry["provider"]
            model = model or entry["model"]
        provider = (provider or infer_provider(model)).lower()
        if provider in {"runninghub", "volcengine", "fal"}:
            return {
                "provider": provider,
                "model": model,
                "protocol": f"{provider}-image",
                "size": item.get("size"),
                "prompt": item["prompt"],
            }
        planned = plan_image_generation(
            item["prompt"],
            item["target_path"],
            config,
            provider_options=options,
            size=item.get("size"),
            output_format=item.get("format"),
        )
        planned.pop("_inputs", None)
        return planned

    if kind == "model-3d":
        if use_case and not options.get("provider"):
            has_image = bool(options.get("image_url") or options.get("image_file"))
            default_step = "image_to_3d" if has_image else ("text_to_3d" if use_case == "model-3d" else "image_to_3d")
            entry = catalog.resolve(config, use_case, step or default_step)
            options = {**options, "provider": entry["provider"], "model": entry["model"]}
            if entry.get("kind"):
                options["kind"] = entry["kind"]
            item = {**item, "provider_options": options}
        return plan_3d(kind, item, config)

    if kind == "cutout":
        if use_case and not options.get("provider"):
            entry = catalog.resolve(config, use_case, step or "cutout")
            return {"provider": entry["provider"], "model": entry["model"], "protocol": f"{entry['provider']}-cutout"}
        cutout_cfg = config.get("cutout") or {}
        provider = (options.get("provider") or cutout_cfg.get("provider") or "koukoutu").lower()
        if provider == "koukoutu":
            return {
                "provider": "koukoutu",
                "model": config["koukoutu"].get("background_model", "background-removal"),
                "protocol": "koukoutu-async",
            }
        return {"provider": provider, "model": options.get("model") or provider, "protocol": f"{provider}-cutout"}

    if kind in {"rig", "animation", "convert"}:
        if use_case and not options.get("provider"):
            step_name = "animate" if kind == "animation" else kind
            entry = catalog.resolve(config, use_case, step or step_name)
            item = {**item, "provider_options": {**options, "provider": entry["provider"]}}
        return plan_3d(kind, item, config)

    return {"provider": "unknown", "model": "unknown", "protocol": kind}
