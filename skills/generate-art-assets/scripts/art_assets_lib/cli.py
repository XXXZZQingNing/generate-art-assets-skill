import argparse
import json
from pathlib import Path

from . import catalog
from .config import default_config_path, load_config, redact_secrets
from .cutout import remove_background
from .falai import (
    dense_perception,
    generate_gif as fal_generate_gif,
    generate_svg,
    is_gpt_image_26,
    upsample_image,
)
from .images import generate_image
from .layers import decompose_layers
from .manifest import load_manifest
from .preview import format_preview_text, preview_manifest
from .runner import DEFAULT_MAX_WORKERS, run_manifest
from .runninghub import generate_gif
from .three_d import animate, convert, generate_3d, rig
from .ui import start_config_ui_server
from .videos import delete_video_task, download_video_task, generate_video, get_video_task, list_video_tasks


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
    _add_svg(sub)
    _add_upsample(sub)
    _add_dense_perception(sub)
    _add_gif(sub)
    _add_video(sub)
    _add_video_task(sub)
    _add_cutout(sub)
    _add_layers(sub)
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
    cmd.add_argument("--resolution")
    cmd.add_argument("--aspect-ratio")
    cmd.add_argument("--quality")
    cmd.add_argument("--background", choices=["auto", "transparent", "opaque"])
    cmd.add_argument("--output-format")
    cmd.add_argument("--thinking-level", choices=["minimal", "medium", "high"])
    cmd.add_argument("--system-prompt")
    cmd.add_argument("--seed", type=int)
    cmd.add_argument("--safety-tolerance", choices=["1", "2", "3", "4", "5", "6"])
    cmd.add_argument("--mask-url")
    cmd.add_argument("--mask-file")
    cmd.add_argument("--video-url")
    cmd.add_argument("--video-file")
    cmd.add_argument("--pdf-url")
    cmd.add_argument("--pdf-file")
    cmd.add_argument("--enable-web-search", action="store_true", default=None)
    cmd.add_argument("--enable-image-search", action="store_true", default=None)
    cmd.add_argument("--image-url", action="append")
    cmd.add_argument("--image-file", action="append")
    cmd.set_defaults(func=_run_image)


def _add_svg(sub):
    cmd = sub.add_parser("generate-svg")
    cmd.add_argument("--prompt", required=True)
    cmd.add_argument("--target", required=True)
    cmd.add_argument("--use-case", default="frontend-2d")
    cmd.add_argument("--step", default="svg")
    cmd.add_argument("--model")
    cmd.add_argument("--aspect-ratio")
    cmd.add_argument("--resolution", choices=["1K", "2K", "4K", "8K"])
    cmd.add_argument("--thinking-level", choices=["minimal", "medium", "high"])
    cmd.add_argument("--system-prompt")
    cmd.add_argument("--seed", type=int)
    cmd.add_argument("--safety-tolerance", choices=["1", "2", "3", "4", "5", "6"])
    cmd.add_argument("--image-url", action="append")
    cmd.add_argument("--image-file", action="append")
    cmd.add_argument("--preview-target")
    cmd.add_argument("--no-preview", action="store_true")
    cmd.set_defaults(func=_run_svg)


def _add_upsample(sub):
    cmd = sub.add_parser("upsample-image")
    cmd.add_argument("--target", required=True)
    cmd.add_argument("--use-case", default="frontend-2d")
    cmd.add_argument("--step", default="upsample")
    cmd.add_argument("--model")
    cmd.add_argument("--resolution", choices=["2K", "4K", "8K"], default="2K")
    cmd.add_argument("--output-format", choices=["png", "jpeg", "webp"], default="png")
    cmd.add_argument("--safety-tolerance", choices=["1", "2", "3", "4", "5", "6"])
    cmd.add_argument("--image-url", action="append")
    cmd.add_argument("--image-file", action="append")
    cmd.set_defaults(func=_run_upsample)


def _add_dense_perception(sub):
    cmd = sub.add_parser("dense-perception")
    cmd.add_argument("--target", required=True)
    cmd.add_argument("--task", choices=["instance_segmentation", "metric_depth", "surface_normals"], required=True)
    cmd.add_argument("--image-url")
    cmd.add_argument("--image-file")
    cmd.add_argument("--target-object")
    cmd.add_argument("--prompt")
    cmd.add_argument("--use-case", default="concept-art")
    cmd.add_argument("--step", default="dense_perception")
    cmd.add_argument("--model")
    cmd.add_argument("--aspect-ratio")
    cmd.add_argument("--resolution", choices=["1K", "2K", "4K", "8K"])
    cmd.add_argument("--thinking-level", choices=["minimal", "medium", "high"])
    cmd.add_argument("--seed", type=int)
    cmd.add_argument("--safety-tolerance", choices=["1", "2", "3", "4", "5", "6"])
    cmd.set_defaults(func=_run_dense_perception)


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


def _add_video(sub):
    cmd = sub.add_parser("generate-video")
    cmd.add_argument("--prompt")
    cmd.add_argument("--target", required=True)
    cmd.add_argument("--provider")
    cmd.add_argument("--use-case", default="video")
    cmd.add_argument("--step", default="generate")
    cmd.add_argument("--model")
    cmd.add_argument("--resolution")
    cmd.add_argument("--ratio")
    cmd.add_argument("--duration", type=int)
    cmd.add_argument("--output-format", choices=["mp4", "mov"])
    cmd.add_argument("--task-type", choices=["auto", "reference", "edit", "extend"])
    cmd.add_argument("--first-frame")
    cmd.add_argument("--last-frame")
    cmd.add_argument("--ref-image", action="append")
    cmd.add_argument("--ref-video", action="append")
    cmd.add_argument("--ref-audio", action="append")
    cmd.add_argument("--no-audio", action="store_true")
    wm_group = cmd.add_mutually_exclusive_group()
    wm_group.add_argument("--watermark", dest="watermark", action="store_true", default=None)
    wm_group.add_argument("--no-watermark", dest="watermark", action="store_false")
    cmd.add_argument("--return-last-frame", action="store_true", default=None)
    cmd.add_argument("--last-frame-target")
    cmd.add_argument("--web-search", action="store_true", default=None)
    cmd.add_argument("--draft", action="store_true", default=None)
    cmd.add_argument("--draft-task-id")
    cmd.add_argument("--service-tier")
    cmd.add_argument("--callback-url")
    cmd.add_argument("--poll-interval", type=float, default=10)
    cmd.add_argument("--timeout", type=int, default=1800)
    cmd.set_defaults(func=_run_video)


def _add_video_task(sub):
    cmd = sub.add_parser("video-task")
    cmd.add_argument("--action", choices=["get", "list", "delete", "download"], required=True)
    cmd.add_argument("--provider", default="volcengine")
    cmd.add_argument("--task-id")
    cmd.add_argument("--target")
    cmd.add_argument("--last-frame-target")
    cmd.add_argument("--status")
    cmd.add_argument("--model")
    cmd.add_argument("--page-num", type=int, default=1)
    cmd.add_argument("--page-size", type=int, default=10)
    cmd.set_defaults(func=_run_video_task)


def _add_cutout(sub):
    cmd = sub.add_parser("remove-background")
    cmd.add_argument("--image-url")
    cmd.add_argument("--image-file")
    cmd.add_argument("--target", required=True)
    cmd.add_argument("--cutout-provider")
    cmd.add_argument("--model")
    cmd.add_argument("--use-case")
    cmd.add_argument("--step")
    cmd.add_argument("--prompt")
    cmd.add_argument("--object", dest="objects", action="append")
    cmd.add_argument("--marked-image-url")
    cmd.add_argument("--marked-image-file")
    cmd.add_argument("--placement", choices=["original", "centered"])
    cmd.add_argument("--resolution", choices=["1K", "2K", "4K", "8K"])
    cmd.add_argument("--aspect-ratio")
    cmd.add_argument("--thinking-level", choices=["minimal", "medium", "high"])
    cmd.set_defaults(func=_run_cutout)


def _add_layers(sub):
    cmd = sub.add_parser("decompose-layers")
    cmd.add_argument("--image-url")
    cmd.add_argument("--image-file")
    cmd.add_argument("--target", required=True)
    cmd.add_argument("--prompt")
    cmd.add_argument("--provider")
    cmd.add_argument("--use-case", default="concept-art")
    cmd.add_argument("--step", default="layer_decomposition")
    cmd.add_argument("--model")
    cmd.add_argument("--size", default="auto")
    cmd.add_argument("--resolution", choices=["1K", "2K", "4K", "8K"])
    cmd.add_argument("--aspect-ratio")
    cmd.add_argument("--output-format")
    cmd.add_argument("--max-images", type=int)
    cmd.add_argument("--num-layers", type=int)
    cmd.add_argument("--layer-desc", dest="layer_descs", action="append")
    cmd.add_argument("--thinking-level", choices=["minimal", "medium", "high"])
    cmd.add_argument("--seed", type=int)
    cmd.add_argument("--text-recognition", action="store_true", default=None)
    cmd.add_argument("--response-format", choices=["url", "b64_json"])
    cmd.add_argument("--no-preview-html", action="store_true")
    cmd.set_defaults(func=_run_layers)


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
    cmd.add_argument("--image-url", action="append")
    cmd.add_argument("--image-file", action="append")
    cmd.add_argument("--no-refine", action="store_true")
    cmd.set_defaults(func=_run_3d)


def _add_simple_meshy(sub, name, function):
    cmd = sub.add_parser(name)
    cmd.add_argument("--target", required=True)
    cmd.add_argument("--provider")
    cmd.add_argument("--model")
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


def _run_image(args, config):
    image_urls = args.image_url or []
    image_files = args.image_file or []
    options = {}
    for key in (
        "resolution",
        "thinking_level",
        "system_prompt",
        "seed",
        "safety_tolerance",
        "mask_url",
        "mask_file",
        "video_url",
        "video_file",
        "pdf_url",
        "pdf_file",
        "enable_web_search",
        "enable_image_search",
    ):
        value = getattr(args, key, None)
        if value is not None:
            options[key] = value
    return generate_image(
        args.prompt,
        args.target,
        config,
        provider=args.provider,
        use_case=args.use_case,
        step=args.step,
        model=args.model,
        size=args.size,
        aspect_ratio=args.aspect_ratio,
        quality=args.quality,
        background=args.background,
        output_format=args.output_format,
        image_url=image_urls[0] if len(image_urls) == 1 else None,
        image_file=image_files[0] if len(image_files) == 1 else None,
        image_urls=image_urls if len(image_urls) > 1 else None,
        image_files=image_files if len(image_files) > 1 else None,
        provider_options=options or None,
    )


def _run_svg(args, config):
    image_urls = args.image_url or []
    image_files = args.image_file or []
    return generate_svg(
        args.prompt,
        args.target,
        config,
        use_case=None if args.model else args.use_case,
        step=args.step,
        model=args.model,
        aspect_ratio=args.aspect_ratio,
        resolution=args.resolution,
        thinking_level=args.thinking_level,
        system_prompt=args.system_prompt,
        seed=args.seed,
        safety_tolerance=args.safety_tolerance,
        image_url=image_urls[0] if len(image_urls) == 1 else None,
        image_file=image_files[0] if len(image_files) == 1 else None,
        image_urls=image_urls if len(image_urls) > 1 else None,
        image_files=image_files if len(image_files) > 1 else None,
        save_preview=not args.no_preview,
        preview_target=args.preview_target,
    )


def _run_upsample(args, config):
    image_urls = args.image_url or []
    image_files = args.image_file or []
    return upsample_image(
        args.target,
        config,
        use_case=None if args.model else args.use_case,
        step=args.step,
        model=args.model,
        resolution=args.resolution,
        output_format=args.output_format,
        safety_tolerance=args.safety_tolerance,
        image_url=image_urls[0] if len(image_urls) == 1 else None,
        image_file=image_files[0] if len(image_files) == 1 else None,
        image_urls=image_urls if len(image_urls) > 1 else None,
        image_files=image_files if len(image_files) > 1 else None,
    )


def _run_dense_perception(args, config):
    return dense_perception(
        args.target,
        config,
        use_case=None if args.model else args.use_case,
        step=args.step,
        model=args.model,
        image_url=args.image_url,
        image_file=args.image_file,
        task=args.task,
        target_object=args.target_object,
        prompt=args.prompt,
        aspect_ratio=args.aspect_ratio,
        resolution=args.resolution,
        thinking_level=args.thinking_level,
        seed=args.seed,
        safety_tolerance=args.safety_tolerance,
    )


def _run_gif(args, config):
    entry = catalog.resolve(config, args.use_case or "frontend-2d", args.step or "gif")
    model = args.model or entry.get("model")
    use_fal = (args.model and is_gpt_image_26(args.model)) or (not args.model and entry.get("provider") == "fal")
    if use_fal:
        return fal_generate_gif(
            args.prompt,
            args.target,
            config,
            endpoint=model,
            size=args.size,
            quality=args.quality,
            background=args.background,
            frame_count=args.frame_count,
            frame_duration_ms=args.frame_duration_ms,
            complexity=args.complexity,
            image_url=args.image_url,
            image_file=args.image_file,
        )
    return generate_gif(
        args.prompt,
        args.target,
        config,
        model=model,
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


def _run_video(args, config):
    return generate_video(
        args.prompt,
        args.target,
        config,
        provider=args.provider,
        use_case=None if (args.provider or args.model) else args.use_case,
        step=args.step,
        model=args.model,
        resolution=args.resolution,
        ratio=args.ratio,
        duration=args.duration,
        output_format=args.output_format,
        generate_audio=False if args.no_audio else None,
        watermark=args.watermark,
        return_last_frame=args.return_last_frame,
        last_frame_target=args.last_frame_target,
        web_search=args.web_search,
        task_type=args.task_type,
        first_frame=args.first_frame,
        last_frame=args.last_frame,
        reference_images=args.ref_image,
        reference_videos=args.ref_video,
        reference_audios=args.ref_audio,
        draft=args.draft,
        draft_task_id=args.draft_task_id,
        service_tier=args.service_tier,
        callback_url=args.callback_url,
        poll_interval=args.poll_interval,
        timeout_seconds=args.timeout,
    )


def _run_video_task(args, config):
    if args.action == "list":
        return list_video_tasks(
            config,
            provider=args.provider,
            page_num=args.page_num,
            page_size=args.page_size,
            status=args.status,
            model=args.model,
        )
    if not args.task_id:
        raise SystemExit(f"video-task --action {args.action} requires --task-id")
    if args.action == "get":
        return get_video_task(args.task_id, config, provider=args.provider)
    if args.action == "delete":
        return delete_video_task(args.task_id, config, provider=args.provider)
    if args.action == "download":
        if not args.target:
            raise SystemExit("video-task --action download requires --target")
        return download_video_task(
            args.task_id,
            args.target,
            config,
            provider=args.provider,
            last_frame_target=args.last_frame_target,
        )
    raise SystemExit(f"Unsupported action: {args.action}")


def _run_cutout(args, config):
    provider = args.cutout_provider
    model = args.model
    if args.use_case and not provider:
        entry = catalog.resolve(config, args.use_case, args.step or "cutout")
        provider = entry.get("provider")
        model = model or entry.get("model")
    options = {}
    for key in (
        "prompt",
        "objects",
        "marked_image_url",
        "marked_image_file",
        "placement",
        "resolution",
        "aspect_ratio",
        "thinking_level",
    ):
        value = getattr(args, key, None)
        if value is not None:
            options[key] = value
    return remove_background(
        args.target,
        config,
        image_url=args.image_url,
        image_file=args.image_file,
        provider=provider,
        model=model,
        provider_options=options or None,
    )


def _run_layers(args, config):
    options = {}
    if args.num_layers is not None:
        options["num_layers"] = args.num_layers
    if args.layer_descs:
        options["layers"] = args.layer_descs
    if args.resolution:
        options["resolution"] = args.resolution
    if args.aspect_ratio:
        options["aspect_ratio"] = args.aspect_ratio
    if args.thinking_level:
        options["thinking_level"] = args.thinking_level
    if args.seed is not None:
        options["seed"] = args.seed
    return decompose_layers(
        args.target,
        config,
        provider=args.provider,
        use_case=None if (args.provider or args.model) else args.use_case,
        step=args.step,
        model=args.model,
        prompt=args.prompt,
        image_url=args.image_url,
        image_file=args.image_file,
        size=args.size,
        output_format=args.output_format,
        max_images=args.max_images,
        text_recognition=args.text_recognition,
        response_format=args.response_format,
        write_preview=not args.no_preview_html,
        provider_options=options or None,
    )


def _run_3d(args, config):
    provider = args.provider
    model = args.model
    kind = None
    image_urls = args.image_url or []
    image_files = args.image_file or []
    if args.use_case and not provider:
        has_image = bool(image_urls or image_files)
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
        image_url=image_urls[0] if len(image_urls) == 1 else None,
        image_file=image_files[0] if len(image_files) == 1 else None,
        image_urls=image_urls if len(image_urls) > 1 else None,
        image_files=image_files if len(image_files) > 1 else None,
        refine=not args.no_refine,
        ai_model=args.ai_model,
        target_formats=_formats(args.target_formats),
    )


def _mesh_args(args):
    keys = {
        "provider",
        "model",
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
