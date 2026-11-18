import argparse
import json
from pathlib import Path

from . import catalog
from .config import default_config_path, load_config, redact_secrets
from .cutout import remove_background
from .images import generate_image
from .manifest import load_manifest
from .preview import format_preview_text, preview_manifest
from .runner import DEFAULT_MAX_WORKERS, run_manifest
from .runninghub import generate_gif
from .three_d import animate, convert, generate_3d, rig
from .ui import start_config_ui_server


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    config = load_config(args.config)
    result = args.func(args, config)
    if result is not None:
        print(json.dumps(result, ensure_ascii=False, indent=2))


def build_parser():
    parser = argparse.ArgumentParser(description="Generate project-ready art assets through configured AI APIs.")
    parser.add_argument("--config", default=str(default_config_path()))
    sub = parser.add_subparsers(required=True)
    _add_config_ui(sub)
    _add_catalog(sub)
    _add_image(sub)
    _add_gif(sub)
    _add_cutout(sub)
    _add_3d(sub)
    _add_simple_meshy(sub, "rig", rig)
    _add_simple_meshy(sub, "animate", animate)
    _add_simple_meshy(sub, "convert", convert)
    _add_manifest(sub)
    sub.add_parser("show-config").set_defaults(func=lambda _a, c: redact_secrets(c))
    return parser


def _add_config_ui(sub):
    cmd = sub.add_parser("config-ui")
    cmd.add_argument("--port", type=int, default=8765)
    cmd.add_argument("--no-open", action="store_true")
    cmd.set_defaults(func=lambda a, _c: _serve_config(a))


def _add_catalog(sub):
    cmd = sub.add_parser("list-catalog")
    cmd.add_argument("--category")
    cmd.add_argument("--step")
    cmd.set_defaults(func=_list_catalog)


def _add_image(sub):
    cmd = sub.add_parser("generate-image")
    cmd.add_argument("--prompt", required=True)
    cmd.add_argument("--target", required=True)
    cmd.add_argument("--provider")
    cmd.add_argument("--use-case")
    cmd.add_argument("--step")
    cmd.add_argument("--model")
    cmd.add_argument("--size")
    cmd.add_argument("--aspect-ratio")
    cmd.add_argument("--quality")
    cmd.add_argument("--output-format")
    cmd.add_argument("--image-url")
    cmd.add_argument("--image-file")
    cmd.set_defaults(
        func=lambda a, c: generate_image(
            a.prompt,
            a.target,
            c,
            provider=a.provider,
            use_case=a.use_case,
            step=a.step,
            model=a.model,
            size=a.size,
            aspect_ratio=a.aspect_ratio,
            quality=a.quality,
            output_format=a.output_format,
            image_url=a.image_url,
            image_file=a.image_file,
        )
    )


def _add_gif(sub):
    cmd = sub.add_parser("generate-gif")
    cmd.add_argument("--prompt", required=True)
    cmd.add_argument("--target", required=True)
    cmd.add_argument("--use-case", default="frontend-2d")
    cmd.add_argument("--step", default="gif")
    cmd.add_argument("--model")
    cmd.add_argument("--size")
    cmd.add_argument("--quality")
    cmd.add_argument("--background")
    cmd.add_argument("--frame-count", type=int)
    cmd.add_argument("--frame-duration-ms", type=int)
    cmd.add_argument("--complexity")
    cmd.add_argument("--image-url")
    cmd.add_argument("--image-file")
    cmd.set_defaults(func=_run_gif)


def _add_cutout(sub):
    cmd = sub.add_parser("remove-background")
    cmd.add_argument("--image-url")
    cmd.add_argument("--image-file")
    cmd.add_argument("--target", required=True)
    cmd.add_argument("--cutout-provider")
    cmd.add_argument("--model")
    cmd.add_argument("--use-case")
    cmd.add_argument("--step")
    cmd.set_defaults(func=_run_cutout)


def _add_3d(sub):
    cmd = sub.add_parser("generate-3d")
    cmd.add_argument("--prompt")
    cmd.add_argument("--target", required=True)
    cmd.add_argument("--provider")
    cmd.add_argument("--use-case")
    cmd.add_argument("--step")
    cmd.add_argument("--model")
    cmd.add_argument("--ai-model")
    cmd.add_argument("--target-formats")
    cmd.add_argument("--image-url")
    cmd.add_argument("--image-file")
    cmd.add_argument("--no-refine", action="store_true")
    cmd.set_defaults(func=_run_3d)


def _add_simple_meshy(sub, name, function):
    cmd = sub.add_parser(name)
    cmd.add_argument("--target", required=True)
    cmd.add_argument("--provider")
    cmd.add_argument("--prompt")
    cmd.add_argument("--model-url")
    cmd.add_argument("--input-task-id")
    cmd.add_argument("--rig-task-id")
    cmd.add_argument("--action-id", type=int, default=1)
    cmd.add_argument("--file-type")
    cmd.add_argument("--motion-type", type=int)
    cmd.add_argument("--duration", type=int)
    cmd.add_argument("--fps", type=int)
    cmd.add_argument("--enable-rewrite", action="store_true")
    cmd.add_argument("--enable-duration-est", action="store_true")
    cmd.add_argument("--target-formats")
    cmd.set_defaults(func=lambda a, c: function(a.target, c, **_mesh_args(a)))


def _add_manifest(sub):
    validate = sub.add_parser("validate-manifest")
    validate.add_argument("manifest")
    validate.set_defaults(func=lambda a, _c: {"items": len(load_manifest(a.manifest))})
    preview = sub.add_parser("preview-manifest")
    preview.add_argument("manifest")
    preview.add_argument("--output-root")
    preview.add_argument("--format", choices=["json", "text"], default="json")
    preview.set_defaults(func=_preview_manifest)
    run = sub.add_parser("run-manifest")
    run.add_argument("manifest")
    run.add_argument("--output-root")
    run.add_argument("--max-workers", type=int, default=DEFAULT_MAX_WORKERS)
    run.add_argument(
        "--confirmed",
        action="store_true",
        help="Required. Run only after preview-manifest and explicit user approval.",
    )
    run.set_defaults(func=_run_manifest_confirmed)


def _list_catalog(args, config):
    data = catalog.load_catalog()
    cats = catalog.categories(data)
    if args.category:
        cats = [c for c in cats if c["id"] == args.category]
    out = []
    for cat in cats:
        steps = []
        for s in cat.get("steps", []):
            if args.step and s["id"] != args.step:
                continue
            active = catalog.resolve(config, cat["id"], s["id"], data)
            steps.append(
                {
                    "id": s["id"],
                    "label": s.get("label"),
                    "required": s.get("required", False),
                    "active": {"provider": active["provider"], "model": active["model"]},
                    "models": s.get("models", []),
                }
            )
        out.append(
            {
                "id": cat["id"],
                "label": cat.get("label"),
                "description": cat.get("description"),
                "projects": cat.get("projects", []),
                "steps": steps,
            }
        )
    return {"version": data.get("version", 1), "categories": out}


def _run_gif(args, config):
    entry = catalog.resolve(config, args.use_case or "frontend-2d", args.step or "gif")
    return generate_gif(
        args.prompt,
        args.target,
        config,
        model=args.model or entry.get("model"),
        path=entry.get("path"),
        size=args.size,
        quality=args.quality,
        background=args.background,
        frame_count=args.frame_count,
        frame_duration_ms=args.frame_duration_ms,
        complexity=args.complexity,
        image_url=args.image_url,
        image_file=args.image_file,
    )


def _run_cutout(args, config):
    provider = args.cutout_provider
    model = args.model
    if args.use_case and not provider:
        entry = catalog.resolve(config, args.use_case, args.step or "cutout")
        provider = entry.get("provider")
        model = model or entry.get("model")
    return remove_background(
        args.target,
        config,
        image_url=args.image_url,
        image_file=args.image_file,
        provider=provider,
        model=model,
    )


def _run_3d(args, config):
    provider = args.provider
    model = args.model
    kind = None
    if args.use_case and not provider:
        has_image = bool(args.image_url or args.image_file)
        default_step = "image_to_3d" if has_image else ("text_to_3d" if args.use_case == "model-3d" else "image_to_3d")
        entry = catalog.resolve(config, args.use_case, args.step or default_step)
        provider = entry.get("provider")
        model = model or entry.get("model")
        kind = entry.get("kind")
    return generate_3d(
        args.prompt,
        args.target,
        config,
        provider=provider,
        model=model,
        kind=kind,
        image_url=args.image_url,
        image_file=args.image_file,
        refine=not args.no_refine,
        ai_model=args.ai_model,
        target_formats=_formats(args.target_formats),
    )


def _mesh_args(args):
    keys = {
        "provider",
        "prompt",
        "model_url",
        "input_task_id",
        "rig_task_id",
        "action_id",
        "file_type",
        "motion_type",
        "duration",
        "fps",
    }
    data = {key: value for key, value in vars(args).items() if key in keys and value}
    if args.enable_rewrite:
        data["enable_rewrite"] = True
    if args.enable_duration_est:
        data["enable_duration_est"] = True
    if args.target_formats:
        data["target_formats"] = _formats(args.target_formats)
    return data


def _formats(value):
    return [part.strip() for part in value.split(",") if part.strip()] if value else None


def _preview_manifest(args, config):
    preview = preview_manifest(args.manifest, config, args.output_root)
    if args.format == "text":
        print(format_preview_text(preview))
        return None
    return preview


def _run_manifest_confirmed(args, config):
    if not args.confirmed:
        raise SystemExit(
            "Refusing to generate without --confirmed. "
            "Run preview-manifest, show prompts to the user, get explicit approval, "
            "then rerun with --confirmed."
        )
    return run_manifest(args.manifest, config, args.output_root, max_workers=args.max_workers)


def _serve_config(args):
    _server, _thread, url = start_config_ui_server(args.config, args.port, not args.no_open)
    print(f"Config UI running at {url}")
    try:
        while True:
            input()
    except (KeyboardInterrupt, EOFError):
        return {"stopped": True}
