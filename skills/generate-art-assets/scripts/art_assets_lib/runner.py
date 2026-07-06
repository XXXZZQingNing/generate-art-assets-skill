from pathlib import Path

from .apiyi import generate_image
from .koukoutu import remove_background
from .manifest import load_manifest
from .meshy import animate, convert, generate_3d, rig


def run_manifest(path, config, output_root=None):
    output_root = Path(output_root or config["output"]["default_dir"])
    records = []
    for item in load_manifest(path):
        target = output_root / item["target_path"]
        records.append(_run_item(item, target, config, output_root))
    return records


def _run_item(item, target, config, metadata_dir):
    kind = item["type"]
    options = item.get("provider_options", {})
    if kind in {"image", "texture", "ui-sprite"}:
        return generate_image(
            item["prompt"],
            target,
            config,
            metadata_dir=metadata_dir,
            provider_options=options,
            size=item.get("size"),
            output_format=item.get("format"),
        )
    if kind == "cutout":
        return remove_background(target, config, metadata_dir=metadata_dir, **options)
    if kind == "model-3d":
        return generate_3d(item["prompt"], target, config, metadata_dir=metadata_dir, **options)
    if kind == "rig":
        return rig(target, config, metadata_dir=metadata_dir, **options)
    if kind == "animation":
        return animate(target, config, metadata_dir=metadata_dir, **options)
    if kind == "convert":
        return convert(target, config, metadata_dir=metadata_dir, **options)
    raise ValueError(f"Unsupported item type: {kind}")
