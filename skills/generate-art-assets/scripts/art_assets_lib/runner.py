from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import catalog
from .cutout import remove_background
from .images import generate_image
from .manifest import load_manifest
from .runninghub import generate_gif
from .three_d import animate, convert, generate_3d, rig


DEFAULT_MAX_WORKERS = 3


def run_manifest(path, config, output_root=None, max_workers=DEFAULT_MAX_WORKERS):
    if max_workers < 1:
        raise ValueError("max_workers must be at least 1")
    output_root = Path(output_root or config["output"]["default_dir"])
    work = [(item, output_root / item["target_path"]) for item in load_manifest(path)]
    if max_workers == 1 or len(work) <= 1:
        return [_run_item(item, target, config, output_root) for item, target in work]

    workers = min(max_workers, len(work))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(_run_item, item, target, config, output_root) for item, target in work]
        return [future.result() for future in futures]


def _run_item(item, target, config, metadata_dir):
    kind = item["type"]
    options = dict(item.get("provider_options") or {})
    use_case = item.get("use_case")
    step = item.get("step")

    if kind in {"image", "texture", "ui-sprite"}:
        extra = {}
        if use_case:
            extra["use_case"] = use_case
        if step:
            extra["step"] = step
        return generate_image(
            item["prompt"],
            target,
            config,
            metadata_dir=metadata_dir,
            provider_options=options,
            size=item.get("size"),
            output_format=item.get("format"),
            **extra,
        )
    if kind == "gif":
        entry = catalog.resolve(config, use_case or "frontend-2d", step or "gif")
        return generate_gif(
            item["prompt"],
            target,
            config,
            metadata_dir=metadata_dir,
            model=options.get("model") or entry.get("model"),
            path=options.get("path") or entry.get("path"),
            size=item.get("size"),
            provider_options=options,
        )
    if kind == "cutout":
        if use_case and not options.get("provider"):
            entry = catalog.resolve(config, use_case, step or "cutout")
            options.setdefault("provider", entry.get("provider"))
            options.setdefault("model", entry.get("model"))
        return remove_background(target, config, metadata_dir=metadata_dir, **options)
    if kind == "model-3d":
        if use_case and not options.get("provider"):
            has_image = bool(options.get("image_url") or options.get("image_file"))
            default_step = "image_to_3d" if has_image else ("text_to_3d" if use_case == "model-3d" else "image_to_3d")
            entry = catalog.resolve(config, use_case, step or default_step)
            options.setdefault("provider", entry.get("provider"))
            options.setdefault("model", entry.get("model"))
            if entry.get("kind"):
                options.setdefault("kind", entry["kind"])
        return generate_3d(item.get("prompt"), target, config, metadata_dir=metadata_dir, **options)
    if kind == "rig":
        if use_case and not options.get("provider"):
            creature = options.get("rig_type") in {"quadruped", "hexapod", "octopod", "avian", "serpentine", "aquatic"} or options.get("creature")
            default_rig_step = "rig_creature" if (creature and use_case == "model-3d") else "rig"
            entry = catalog.resolve(config, use_case, step or default_rig_step)
            options.setdefault("provider", entry.get("provider"))
            options.setdefault("model", entry.get("model"))
            if entry.get("rig_type"):
                options.setdefault("rig_type", entry["rig_type"])
        return rig(target, config, metadata_dir=metadata_dir, **options)
    if kind == "animation":
        if use_case and not options.get("provider"):
            entry = catalog.resolve(config, use_case, step or "animate")
            options.setdefault("provider", entry.get("provider"))
            options.setdefault("model", entry.get("model"))
        return animate(target, config, metadata_dir=metadata_dir, prompt=item.get("prompt"), **options)
    if kind == "convert":
        if use_case and not options.get("provider"):
            entry = catalog.resolve(config, use_case, step or "convert")
            options.setdefault("provider", entry.get("provider"))
            options.setdefault("model", entry.get("model"))
        return convert(target, config, metadata_dir=metadata_dir, **options)
    raise ValueError(f"Unsupported item type: {kind}")
