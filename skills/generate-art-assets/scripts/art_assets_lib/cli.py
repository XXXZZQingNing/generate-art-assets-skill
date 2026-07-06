import argparse
import json
from pathlib import Path

from .apiyi import generate_image
from .config import default_config_path, load_config, redact_secrets
from .koukoutu import remove_background
from .manifest import load_manifest
from .meshy import animate, convert, generate_3d, rig
from .preview import format_preview_text, preview_manifest
from .runner import run_manifest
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
    _add_image(sub)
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


def _add_image(sub):
    cmd = sub.add_parser("generate-image")
    cmd.add_argument("--prompt", required=True)
    cmd.add_argument("--target", required=True)
    cmd.add_argument("--model")
    cmd.add_argument("--size")
    cmd.add_argument("--quality")
    cmd.add_argument("--output-format")
    cmd.set_defaults(func=lambda a, c: generate_image(a.prompt, a.target, c, model=a.model, size=a.size, quality=a.quality, output_format=a.output_format))


def _add_cutout(sub):
    cmd = sub.add_parser("remove-background")
    cmd.add_argument("--image-url")
    cmd.add_argument("--image-file")
    cmd.add_argument("--target", required=True)
    cmd.set_defaults(func=lambda a, c: remove_background(a.target, c, image_url=a.image_url, image_file=a.image_file))


def _add_3d(sub):
    cmd = sub.add_parser("generate-3d")
    cmd.add_argument("--prompt", required=True)
    cmd.add_argument("--target", required=True)
    cmd.add_argument("--ai-model")
    cmd.add_argument("--target-formats")
    cmd.add_argument("--image-url")
    cmd.add_argument("--no-refine", action="store_true")
    cmd.set_defaults(func=lambda a, c: generate_3d(a.prompt, a.target, c, image_url=a.image_url, refine=not a.no_refine, ai_model=a.ai_model, target_formats=_formats(a.target_formats)))


def _add_simple_meshy(sub, name, function):
    cmd = sub.add_parser(name)
    cmd.add_argument("--target", required=True)
    cmd.add_argument("--model-url")
    cmd.add_argument("--input-task-id")
    cmd.add_argument("--rig-task-id")
    cmd.add_argument("--action-id", type=int, default=1)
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
    run.add_argument(
        "--confirmed",
        action="store_true",
        help="Required. Run only after preview-manifest and explicit user approval.",
    )
    run.set_defaults(func=_run_manifest_confirmed)


def _mesh_args(args):
    keys = {"model_url", "input_task_id", "rig_task_id", "action_id"}
    data = {key: value for key, value in vars(args).items() if key in keys and value}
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
    return run_manifest(args.manifest, config, args.output_root)


def _serve_config(args):
    _server, _thread, url = start_config_ui_server(args.config, args.port, not args.no_open)
    print(f"Config UI running at {url}")
    try:
        while True:
            input()
    except (KeyboardInterrupt, EOFError):
        return {"stopped": True}
