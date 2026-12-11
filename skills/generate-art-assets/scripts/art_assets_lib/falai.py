"""fal.ai generation (Nano Banana 2/3, GPT Image 2/2.6, SVG layering, layer decomposition,
upsampling, segmentation, dense perception, image/text-to-3D, rigging, remesh, video, wildcard).

Follows the raw queue API on ``queue.fal.run`` with ``Authorization: Key ...``,
submit then poll ``status_url`` until ``COMPLETED``, then read ``response_url``.
Local images/files are inlined as ``data:`` URIs.
"""

import base64
import html
import json
import time
import urllib.parse
from pathlib import Path

from . import catalog
from .http_client import HttpClient
from .metadata import write_metadata
from . import provider_http as ph


DEFAULT_IMAGE_ENDPOINT = "fal-ai/nano-banana-2/edit"
DEFAULT_3D_ENDPOINT = "fal-ai/hunyuan3d-v3/image-to-3d"

# Google Nano Banana 3 endpoints on fal.ai (released Dec 8, 2026)
NANO_BANANA_3_ENDPOINT = "google/nano-banana-3"
NANO_BANANA_3_EDIT_ENDPOINT = "google/nano-banana-3/edit"
NANO_BANANA_3_SVG_ENDPOINT = "google/nano-banana-3/svg-layering"
NANO_BANANA_3_LAYERS_ENDPOINT = "google/nano-banana-3/layer-decomposition"
NANO_BANANA_3_UPSAMPLE_ENDPOINT = "google/nano-banana-3/upsample"
NANO_BANANA_3_SEGMENT_ENDPOINT = "google/nano-banana-3/segment"
NANO_BANANA_3_DENSE_ENDPOINT = "google/nano-banana-3/dense-perception"
NANO_BANANA_3_V2I_ENDPOINT = "google/nano-banana-3/video-to-image"

DEFAULT_SEGMENT_PROMPT = "Extract the main foreground subject onto a clean transparent background"

NB3_ASPECT_RATIOS = {
    "auto",
    "21:9",
    "16:9",
    "3:2",
    "4:3",
    "5:4",
    "1:1",
    "4:5",
    "3:4",
    "2:3",
    "9:16",
    "4:1",
    "1:4",
    "8:1",
    "1:8",
}
NB3_RESOLUTIONS = {"1K", "2K", "4K", "8K"}
NB3_UPSAMPLE_RESOLUTIONS = {"2K", "4K", "8K"}
NB3_OUTPUT_FORMATS = {"jpeg", "png", "webp"}
NB3_BACKGROUNDS = {"auto", "transparent", "opaque"}
NB3_THINKING_LEVELS = {"minimal", "medium", "high"}
NB3_SAFETY_TOLERANCES = {"1", "2", "3", "4", "5", "6"}
NB3_PLACEMENTS = {"original", "centered"}
NB3_DENSE_TASKS = {"instance_segmentation", "metric_depth", "surface_normals"}
NB3_MAX_REF_IMAGES = 14

# Hunyuan 3D v3.6 uses a different request shape from v3 / v3.1.
# Image input is ``image_url`` (v3 used ``input_image_url``). Texture
# options are ignored by the API when generate_type is Geometry.
_V36_GENERATE_TYPES = {"normal": "Normal", "geometry": "Geometry"}
_V36_TEXTURE_RESOLUTIONS = {"2k", "4k", "8k"}
_V36_TEXTURE_FORMATS = {"png", "jpeg", "jpg", "webp"}
_V36_STYLES = {"qinghuaci", "china_style", "sculpture", "cartoon", "cyberpunk"}
_V36_VIEWS = {"back", "left", "right", "top", "bottom", "left_front", "right_front"}
_V36_IMAGE_KEYS = (
    "generate_type",
    "face_count",
    "face_strict_mode",
    "enable_pbr",
    "texture_resolution",
    "texture_format",
    "seamless_texture",
    "bake_lighting",
    "ao_strength",
    "view_images",
)
_V36_TEXT_KEYS = (
    "style",
    "generate_type",
    "face_count",
    "face_strict_mode",
    "enable_pbr",
    "texture_resolution",
    "texture_format",
    "seamless_texture",
)

# OpenAI GPT Image 2.6 on fal.ai
GPT26_IMAGE_SIZES = {
    "square_hd",
    "square",
    "portrait_4_3",
    "portrait_16_9",
    "landscape_4_3",
    "landscape_16_9",
    "auto",
}
GPT26_ASPECT_TO_SIZE = {
    "1:1": "square_hd",
    "4:3": "landscape_4_3",
    "3:4": "portrait_4_3",
    "16:9": "landscape_16_9",
    "9:16": "portrait_16_9",
    "21:9": {"width": 2560, "height": 1088},
}
GPT26_QUALITIES = {"auto", "low", "medium", "high", "xhigh", "max"}
GPT26_REASONING_EFFORTS = {"low", "medium", "high"}
GPT26_BACKGROUNDS = {"auto", "transparent", "opaque"}
GPT26_TEXT_FORMATS = {"jpeg", "png", "webp", "gif", "svg"}
GPT26_EDIT_FORMATS = {"jpeg", "png", "webp", "gif"}
GPT26_SVG_MODELS = {"gpt-6-astra", "gpt-5.5", "gpt-5.4", "gpt-5.6-terra", "gpt-6-luna", "gpt-6-sol"}
GPT26_MAX_REF_IMAGES = 16

# Meshy 7.5 / Tripo H3.5 / Hi3D v3.0 / Hyper3D Rigging option keys
_MESHY_V75_COMMON_KEYS = (
    "topology",
    "target_polycount",
    "should_remesh",
    "enable_pbr",
    "pose_mode",
    "texture_prompt",
    "texture_image_url",
    "texture_model",
    "enable_rigging",
    "rigging_height_meters",
    "skeleton_template",
    "include_fingers",
    "enable_animation",
    "animation_action_id",
    "enable_safety_checker",
    "add_low_poly",
    "low_poly_detail",
    "low_poly_target_formats",
    "geometry_resolution",
    "texture_resolution",
    "target_formats",
    "decimation_mode",
    "auto_size",
    "origin_at",
    "alpha_thumbnail",
    "thumbnail_resolution",
)
_MESHY_V75_IMAGE_KEYS = _MESHY_V75_COMMON_KEYS + (
    "model_type",
    "symmetry_mode",
    "should_texture",
    "save_pre_remeshed_model",
    "image_enhancement",
    "multi_view_thumbnails",
    "texture_image_urls",
)
_MESHY_V75_TEXT_KEYS = _MESHY_V75_COMMON_KEYS + (
    "mode",
    "enable_prompt_expansion",
)
_TRIPO_H35_IMAGE_KEYS = (
    "face_limit",
    "texture",
    "pbr",
    "model_seed",
    "texture_seed",
    "texture_quality",
    "geometry_quality",
    "texture_alignment",
    "auto_size",
    "orientation",
    "upscale",
    "enable_safety_checker",
)
_TRIPO_H35_TEXT_KEYS = (
    "negative_prompt",
    "face_limit",
    "texture",
    "pbr",
    "model_seed",
    "image_seed",
    "texture_seed",
    "texture_quality",
    "geometry_quality",
    "auto_size",
    "upscale",
    "enable_safety_checker",
)
_HI3D_V30_KEYS = (
    "model",
    "resolution",
    "enable_texture",
    "enable_pbr",
    "face_count",
    "export_format",
    "remove_background",
    "shading",
    "enable_safety_checker",
)
_HYPER3D_RIG_KEYS = (
    "bone_template",
    "skinning_method",
    "hierarchy",
    "skeleton_description",
    "animation_presets",
    "animation_urls",
    "in_place",
    "geometry_file_format",
)

# fal.ai Video families (Kling 4.0 & HappyWan Prime)
KLING_V4_T2V = "kling/v4/text-to-video"
KLING_V4_I2V = "kling/v4/image-to-video"
KLING_V4_R2V = "kling/v4/reference-to-video"
KLING_V4_V2V_EDIT = "kling/v4/video-to-video/edit"
KLING_V4_RESOLUTIONS = {"720p", "1080p", "4k"}
KLING_V4_ASPECT_RATIOS = {"16:9", "9:16", "1:1", "4:3", "3:4", "21:9"}

HAPPY_WAN_T2V = "alibaba/happy-wan/prime/text-to-video"
HAPPY_WAN_I2V = "alibaba/happy-wan/prime/image-to-video"
HAPPY_WAN_R2V = "alibaba/happy-wan/prime/reference-to-video"
HAPPY_WAN_EDIT = "alibaba/happy-wan/prime/edit-video"
HAPPY_WAN_EXTEND = "alibaba/happy-wan/prime/extend-video"
HAPPY_WAN_RESOLUTIONS = {"480p", "720p", "1080p"}
HAPPY_WAN_ASPECT_RATIOS = {"adaptive", "21:9", "16:9", "4:3", "1:1", "3:4", "9:16"}


def is_nano_banana_3(endpoint):
    return "nano-banana-3" in (endpoint or "").lower()


def is_gpt_image_26(endpoint):
    return "gpt-image-2.6" in (endpoint or "").lower()


def is_fal_video_model(endpoint):
    ep = (endpoint or "").lower()
    return ep.startswith("kling/v4/") or ep.startswith("alibaba/happy-wan/")


def _api(config):
    api = config.get("fal") or {}
    if not api.get("api_key"):
        raise RuntimeError("Missing fal.api_key in config")
    return api


def _headers(api):
    return {"Authorization": f"Key {api['api_key']}"}


def _queue_base(api):
    return api.get("queue_base_url", "https://queue.fal.run").rstrip("/")


def submit(client, api, endpoint, payload, timeout=600, poll_interval=5):
    submitted, _ = ph.post_json(client, _queue_base(api) + "/" + endpoint, _headers(api), payload, timeout)
    request_id = submitted.get("request_id")
    status_url = submitted.get("status_url") or (
        _queue_base(api) + f"/{endpoint}/requests/{request_id}/status"
    )
    response_url = submitted.get("response_url") or (
        _queue_base(api) + f"/{endpoint}/requests/{request_id}"
    )
    deadline = time.time() + max(timeout, 60) * 6
    while time.time() < deadline:
        status_data, _ = ph.get_json(client, status_url + ("&logs=1" if "?" in status_url else "?logs=1"), _headers(api), timeout)
        status = (status_data.get("status") or "").upper()
        if status == "COMPLETED":
            result, _ = ph.get_json(client, response_url, _headers(api), timeout)
            if isinstance(result.get("error"), (str, dict)) and result.get("error"):
                raise RuntimeError(f"fal.ai task error: {result['error']}")
            return result
        if status in {"FAILED", "ERROR", "CANCELLED"}:
            raise RuntimeError(f"fal.ai task {status}: {status_data}")
        time.sleep(poll_interval)
    raise TimeoutError("fal.ai task timed out")


def generate_image(
    prompt,
    target_path,
    config,
    http=None,
    endpoint=None,
    model=None,
    image_url=None,
    image_file=None,
    image_urls=None,
    image_files=None,
    aspect_ratio=None,
    num_images=1,
    output_format=None,
    resolution=None,
    quality=None,
    background=None,
    size=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=5,
    timeout_seconds=600,
    **kwargs,
):
    options = dict(provider_options or {})
    endpoint = endpoint or model or options.get("endpoint") or options.get("model") or DEFAULT_IMAGE_ENDPOINT
    if endpoint == "wildcard":
        raise RuntimeError("fal.ai wildcard needs an explicit endpoint; use the wildcard() command with a confirmed id")

    ep = endpoint.lower()
    if ep.endswith("/svg-layering"):
        return generate_svg(
            prompt,
            target_path,
            config,
            http=http,
            endpoint=endpoint,
            image_url=image_url,
            image_file=image_file,
            image_urls=image_urls,
            image_files=image_files,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
            size=size,
            metadata_dir=metadata_dir,
            provider_options=options,
            poll_interval=poll_interval,
            timeout_seconds=timeout_seconds,
            **kwargs,
        )
    if ep.endswith("/upsample"):
        return upsample_image(
            target_path,
            config,
            http=http,
            endpoint=endpoint,
            image_url=image_url,
            image_file=image_file,
            image_urls=image_urls,
            image_files=image_files,
            resolution=resolution or size,
            output_format=output_format,
            metadata_dir=metadata_dir,
            provider_options=options,
            poll_interval=poll_interval,
            timeout_seconds=timeout_seconds,
            **kwargs,
        )

    api = _api(config)
    collected_inputs = _collect_input_urls(image_url, image_file, image_urls, image_files, options)
    payload = _image_input(
        endpoint,
        prompt,
        collected_inputs,
        options,
        aspect_ratio=aspect_ratio,
        num_images=num_images,
        output_format=output_format,
        resolution=resolution,
        quality=quality,
        background=background,
        size=size,
    )

    client = http or HttpClient()
    result = submit(client, api, endpoint, payload, int(timeout_seconds), poll_interval)
    files = _extract_image_files(result)
    if not files:
        raise RuntimeError(f"fal.ai returned no image url: {result}")

    fallback_ext = payload.get("output_format") or output_format or "png"
    saved = _save_image_series(client, files, Path(target_path), fallback_ext)
    record = {"provider": "fal", "model": endpoint, "prompt": prompt, "output_paths": saved}
    if payload.get("background"):
        record["background"] = payload["background"]
    if payload.get("resolution"):
        record["resolution"] = payload["resolution"]
    if payload.get("image_size"):
        record["image_size"] = payload["image_size"]
    if payload.get("output_format"):
        record["output_format"] = payload["output_format"]
    if isinstance(result.get("description"), str) and result["description"]:
        record["description"] = result["description"]
    return write_metadata(record, metadata_dir or Path(saved[0]).parent)


def generate_gif(
    prompt,
    target_path,
    config,
    http=None,
    endpoint=None,
    model=None,
    size=None,
    quality=None,
    background=None,
    frame_count=None,
    frame_duration_ms=None,
    complexity=None,
    image_url=None,
    image_file=None,
    image_urls=None,
    image_files=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=5,
    timeout_seconds=600,
    **kwargs,
):
    """Generate an animated GIF via fal.ai GPT Image 2.6 (text-to-image or edit)."""
    options = dict(provider_options or {})
    if frame_count is not None:
        options["frame_count"] = int(frame_count)
    if frame_duration_ms is not None:
        options["frame_duration_ms"] = int(frame_duration_ms)
    if complexity is not None and "reasoning_effort" not in options:
        options["reasoning_effort"] = complexity
    resolved_endpoint = endpoint or model or options.get("endpoint") or options.get("model")
    if not resolved_endpoint:
        has_ref = bool(image_url or image_file or image_urls or image_files or options.get("image_url") or options.get("image_urls") or options.get("image_file") or options.get("image_files"))
        resolved_endpoint = "openai/gpt-image-2.6/flare/edit" if has_ref else "openai/gpt-image-2.6/flare/text-to-image"
    return generate_image(
        prompt,
        target_path,
        config,
        http=http,
        endpoint=resolved_endpoint,
        image_url=image_url,
        image_file=image_file,
        image_urls=image_urls,
        image_files=image_files,
        quality=quality,
        background=background,
        size=size,
        output_format="gif",
        metadata_dir=metadata_dir,
        provider_options=options,
        poll_interval=poll_interval,
        timeout_seconds=timeout_seconds,
        **kwargs,
    )


def generate_svg(
    prompt,
    target_path,
    config,
    http=None,
    use_case=None,
    step=None,
    endpoint=None,
    model=None,
    image_url=None,
    image_file=None,
    image_urls=None,
    image_files=None,
    aspect_ratio=None,
    resolution=None,
    size=None,
    thinking_level=None,
    system_prompt=None,
    seed=None,
    safety_tolerance=None,
    sync_mode=None,
    save_preview=True,
    preview_target=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=5,
    timeout_seconds=600,
    **kwargs,
):
    """Generate a self-contained editable layered SVG (+ optional flat PNG preview) via Nano Banana 3."""
    if not prompt or not str(prompt).strip():
        raise ValueError("generate_svg requires a non-empty prompt")
    options = dict(provider_options or {})
    if use_case and not endpoint and not model and not options.get("endpoint") and not options.get("model"):
        resolved_step = step or "svg"
        if catalog.step(use_case, resolved_step) is not None:
            entry = catalog.resolve(config, use_case, resolved_step)
            endpoint = entry.get("model")
    endpoint = endpoint or model or options.get("endpoint") or options.get("model") or NANO_BANANA_3_SVG_ENDPOINT
    if is_gpt_image_26(endpoint):
        if endpoint.lower().endswith("/edit"):
            raise ValueError("GPT Image 2.6 SVG output is supported on text-to-image endpoints, not /edit")
        return generate_image(
            prompt,
            target_path,
            config,
            http=http,
            endpoint=endpoint,
            aspect_ratio=aspect_ratio,
            size=size,
            output_format="svg",
            num_images=1,
            metadata_dir=metadata_dir,
            provider_options=options,
            poll_interval=poll_interval,
            timeout_seconds=timeout_seconds,
            **kwargs,
        )
    api = _api(config)

    resolved_ratio, resolved_res = _resolve_nb3_size_and_ratio(
        aspect_ratio=aspect_ratio or options.get("aspect_ratio"),
        resolution=resolution or options.get("resolution"),
        size=size or options.get("size"),
        default_resolution="1K",
    )
    payload = {
        "prompt": str(prompt),
        "aspect_ratio": _normalize_nb3_aspect_ratio(resolved_ratio or "auto"),
        "resolution": _normalize_nb3_resolution(resolved_res or "1K"),
        "thinking_level": _normalize_nb3_thinking_level(thinking_level or options.get("thinking_level") or "medium"),
        "safety_tolerance": _normalize_nb3_safety_tolerance(
            safety_tolerance if safety_tolerance is not None else options.get("safety_tolerance", "4")
        ),
    }

    effective_sys = system_prompt if system_prompt is not None else options.get("system_prompt")
    if effective_sys:
        payload["system_prompt"] = str(effective_sys)

    inputs = _collect_input_urls(image_url, image_file, image_urls, image_files, options)
    if inputs:
        if len(inputs) > NB3_MAX_REF_IMAGES:
            raise ValueError(f"Nano Banana 3 SVG Layering accepts at most {NB3_MAX_REF_IMAGES} reference images, got {len(inputs)}")
        payload["image_urls"] = inputs

    effective_seed = seed if seed is not None else options.get("seed")
    if effective_seed is not None:
        payload["seed"] = int(effective_seed)

    effective_sync = sync_mode if sync_mode is not None else options.get("sync_mode")
    if effective_sync is not None:
        payload["sync_mode"] = bool(effective_sync)

    client = http or HttpClient()
    result = submit(client, api, endpoint, payload, int(timeout_seconds), poll_interval)

    svg_file = _extract_named_file(result, "svg")
    if not svg_file:
        all_files = _extract_file_entries(result)
        svg_candidates = [
            f for f in all_files
            if _ext_for_file(f) == "svg" or "svg" in str(f.get("content_type") or "").lower()
        ]
        svg_file = svg_candidates[0] if svg_candidates else (all_files[0] if all_files else None)
    if not svg_file:
        raise RuntimeError(f"fal.ai SVG Layering returned no svg file: {result}")

    svg_target = _apply_ext(Path(target_path), "svg")
    _download_media_to(client, svg_file["url"], svg_target)
    output_paths = [str(svg_target)]

    preview_path = None
    want_preview = bool(save_preview and options.get("save_preview", True))
    preview_file = _extract_named_file(result, "preview_image")
    if want_preview and preview_file:
        preview_ext = _ext_for_file(preview_file, fallback="png")
        if preview_ext == "svg":
            preview_ext = "png"
        if preview_target or options.get("preview_target"):
            preview_out = _apply_ext(Path(preview_target or options.get("preview_target")), preview_ext)
        else:
            preview_out = svg_target.with_name(f"{svg_target.stem}.preview.{preview_ext}")
        _download_media_to(client, preview_file["url"], preview_out)
        preview_path = str(preview_out)
        output_paths.append(preview_path)

    record = {
        "provider": "fal",
        "model": endpoint,
        "prompt": str(prompt),
        "svg_path": str(svg_target),
        "resolution": payload["resolution"],
        "aspect_ratio": payload["aspect_ratio"],
        "thinking_level": payload["thinking_level"],
        "output_paths": output_paths,
    }
    if preview_path:
        record["preview_path"] = preview_path
    if isinstance(result.get("description"), str) and result["description"]:
        record["description"] = result["description"]
    return write_metadata(record, metadata_dir or svg_target.parent)


def decompose_layers(
    target_path,
    config,
    http=None,
    endpoint=None,
    model=None,
    prompt=None,
    image_url=None,
    image_file=None,
    layers=None,
    num_layers=None,
    aspect_ratio=None,
    resolution=None,
    size=None,
    thinking_level=None,
    seed=None,
    safety_tolerance=None,
    sync_mode=None,
    write_preview=True,
    metadata_dir=None,
    provider_options=None,
    poll_interval=5,
    timeout_seconds=600,
    **kwargs,
):
    """Decompose an image into 3-6 full-canvas registered PNG layers via Nano Banana 3."""
    api = _api(config)
    options = dict(provider_options or {})
    endpoint = endpoint or model or options.get("endpoint") or options.get("model") or NANO_BANANA_3_LAYERS_ENDPOINT

    effective_url = image_url or options.get("image_url")
    effective_file = image_file or options.get("image_file")
    if isinstance(effective_url, (list, tuple)) or isinstance(effective_file, (list, tuple)):
        raise ValueError("Nano Banana 3 layer decomposition accepts only a single input image")
    if effective_url and effective_file:
        raise ValueError("Nano Banana 3 layer decomposition accepts only one input image (image_url or image_file, not both)")
    input_image = ph.to_input_url(effective_url, effective_file)
    if not input_image:
        raise ValueError("Nano Banana 3 layer decomposition requires image_url or image_file")

    resolved_ratio, resolved_res = _resolve_nb3_size_and_ratio(
        aspect_ratio=aspect_ratio or options.get("aspect_ratio"),
        resolution=resolution or options.get("resolution"),
        size=None if (size or options.get("size")) in (None, "", "auto") else (size or options.get("size")),
        default_resolution="2K",
    )

    payload = {
        "image_url": input_image,
        "aspect_ratio": _normalize_nb3_aspect_ratio(resolved_ratio or "auto"),
        "resolution": _normalize_nb3_resolution(resolved_res or "2K"),
        "thinking_level": _normalize_nb3_thinking_level(thinking_level or options.get("thinking_level") or "high"),
        "safety_tolerance": _normalize_nb3_safety_tolerance(
            safety_tolerance if safety_tolerance is not None else options.get("safety_tolerance", "4")
        ),
    }

    layer_descs = layers if layers is not None else options.get("layers")
    raw_num = num_layers if num_layers is not None else options.get("num_layers")
    if layer_descs is not None:
        if not isinstance(layer_descs, (list, tuple)) or not (3 <= len(layer_descs) <= 6):
            raise ValueError("Nano Banana 3 layer decomposition 'layers' must contain 3 to 6 descriptions")
        payload["layers"] = [str(item) for item in layer_descs]
    else:
        count = 4 if raw_num is None else int(raw_num)
        if count < 3 or count > 6:
            raise ValueError(f"Nano Banana 3 layer decomposition num_layers must be within [3, 6], got: {count}")
        payload["num_layers"] = count

    effective_prompt = prompt if prompt is not None else options.get("prompt")
    if effective_prompt:
        payload["prompt"] = str(effective_prompt)

    effective_seed = seed if seed is not None else options.get("seed")
    if effective_seed is not None:
        payload["seed"] = int(effective_seed)

    effective_sync = sync_mode if sync_mode is not None else options.get("sync_mode")
    if effective_sync is not None:
        payload["sync_mode"] = bool(effective_sync)

    client = http or HttpClient()
    result = submit(client, api, endpoint, payload, int(timeout_seconds), poll_interval)
    layer_files = result.get("layers")
    if not isinstance(layer_files, list) or not layer_files:
        layer_files = _extract_image_files(result)
    if not layer_files:
        raise RuntimeError(f"fal.ai layer decomposition returned no layers: {result}")

    out_dir, manifest_path = _resolve_layer_output_paths(Path(target_path))
    out_dir.mkdir(parents=True, exist_ok=True)

    base_entry = None
    layer_entries = []
    saved_paths = []
    for idx, item in enumerate(layer_files):
        if not isinstance(item, dict) or not item.get("url"):
            continue
        ext = _ext_for_file(item, fallback="png")
        if idx == 0:
            filename = f"base.{ext}"
            file_out = out_dir / filename
            _download_media_to(client, item["url"], file_out)
            saved_paths.append(str(file_out))
            base_entry = {
                "file": filename,
                "path": str(file_out),
                "z_index": 0,
                "background": "opaque",
            }
            if layer_descs and len(layer_descs) > 0:
                base_entry["description"] = str(layer_descs[0])
        else:
            filename = f"layer_{idx:02d}.{ext}"
            file_out = out_dir / filename
            _download_media_to(client, item["url"], file_out)
            saved_paths.append(str(file_out))
            entry = {
                "z_index": idx,
                "file": filename,
                "path": str(file_out),
                "background": "transparent",
            }
            if layer_descs and idx < len(layer_descs):
                entry["description"] = str(layer_descs[idx])
            layer_entries.append(entry)

    if base_entry is None and not layer_entries:
        raise RuntimeError(f"fal.ai layer decomposition produced no downloadable files: {result}")

    manifest_data = {
        "provider": "fal",
        "model": endpoint,
        "prompt": str(effective_prompt or ""),
        "source": str(effective_file or effective_url),
        "resolution": payload["resolution"],
        "aspect_ratio": payload["aspect_ratio"],
        "output_dir": str(out_dir),
        "total_images": (1 if base_entry else 0) + len(layer_entries),
        "layer_count": len(layer_entries),
        "base": base_entry,
        "layers": layer_entries,
    }
    if isinstance(result.get("description"), str) and result["description"]:
        manifest_data["description"] = result["description"]

    manifest_path.write_text(json.dumps(manifest_data, ensure_ascii=False, indent=2), encoding="utf-8")
    output_paths = [str(manifest_path)] + saved_paths

    preview_path = None
    if write_preview and options.get("write_preview", True):
        preview_path = _write_layer_preview_html(out_dir, manifest_data)
        output_paths.append(str(preview_path))

    record = {
        "provider": "fal",
        "model": endpoint,
        "prompt": str(effective_prompt or ""),
        "output_dir": str(out_dir),
        "manifest_path": str(manifest_path),
        "base_path": base_entry["path"] if base_entry else None,
        "layer_count": len(layer_entries),
        "output_paths": output_paths,
    }
    if preview_path:
        record["preview_path"] = str(preview_path)
    return write_metadata(record, metadata_dir or out_dir)


def upsample_image(
    target_path,
    config,
    http=None,
    use_case=None,
    step=None,
    endpoint=None,
    model=None,
    image_url=None,
    image_file=None,
    image_urls=None,
    image_files=None,
    resolution=None,
    output_format=None,
    safety_tolerance=None,
    sync_mode=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=5,
    timeout_seconds=600,
    **kwargs,
):
    """Upscale 1-14 images to 2K, 4K, or 8K via Nano Banana 3 Upsample."""
    options = dict(provider_options or {})
    if use_case and not endpoint and not model and not options.get("endpoint") and not options.get("model"):
        resolved_step = step or "upsample"
        if catalog.step(use_case, resolved_step) is not None:
            entry = catalog.resolve(config, use_case, resolved_step)
            endpoint = entry.get("model")
    endpoint = endpoint or model or options.get("endpoint") or options.get("model") or NANO_BANANA_3_UPSAMPLE_ENDPOINT
    api = _api(config)

    inputs = _collect_input_urls(image_url, image_file, image_urls, image_files, options)
    if not inputs:
        raise ValueError("Nano Banana 3 Upsample requires 1 to 14 input images (image_url/image_file/image_urls/image_files)")
    if len(inputs) > NB3_MAX_REF_IMAGES:
        raise ValueError(f"Nano Banana 3 Upsample accepts at most {NB3_MAX_REF_IMAGES} images, got {len(inputs)}")

    resolved_res = _normalize_nb3_resolution(
        resolution or options.get("resolution") or "2K",
        allowed=NB3_UPSAMPLE_RESOLUTIONS,
    )
    resolved_fmt = _normalize_nb3_output_format(output_format or options.get("output_format") or "png")
    payload = {
        "image_urls": inputs,
        "resolution": resolved_res,
        "output_format": resolved_fmt,
        "safety_tolerance": _normalize_nb3_safety_tolerance(
            safety_tolerance if safety_tolerance is not None else options.get("safety_tolerance", "4")
        ),
    }
    effective_sync = sync_mode if sync_mode is not None else options.get("sync_mode")
    if effective_sync is not None:
        payload["sync_mode"] = bool(effective_sync)

    client = http or HttpClient()
    result = submit(client, api, endpoint, payload, int(timeout_seconds), poll_interval)
    files = _extract_image_files(result)
    if not files:
        raise RuntimeError(f"fal.ai Upsample returned no images: {result}")

    saved = _save_image_series(client, files, Path(target_path), resolved_fmt)
    return write_metadata(
        {
            "provider": "fal",
            "model": endpoint,
            "resolution": resolved_res,
            "output_format": resolved_fmt,
            "input_count": len(inputs),
            "output_paths": saved,
        },
        metadata_dir or Path(saved[0]).parent,
    )


def segment_image(
    target_path,
    config,
    http=None,
    endpoint=None,
    model=None,
    image_url=None,
    image_file=None,
    objects=None,
    marked_image_url=None,
    marked_image_file=None,
    prompt=None,
    placement=None,
    aspect_ratio=None,
    resolution=None,
    thinking_level=None,
    seed=None,
    safety_tolerance=None,
    sync_mode=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=5,
    timeout_seconds=600,
    **kwargs,
):
    """Extract one or more objects onto clean transparent RGBA PNGs via Nano Banana 3 Segment."""
    api = _api(config)
    options = dict(provider_options or {})
    endpoint = endpoint or model or options.get("endpoint") or options.get("model") or NANO_BANANA_3_SEGMENT_ENDPOINT

    image_value = ph.to_input_url(image_url or options.get("image_url"), image_file or options.get("image_file"))
    if not image_value:
        raise RuntimeError("fal.ai Nano Banana 3 Segment needs image_url or image_file")

    target_objects = objects if objects is not None else options.get("objects")
    if isinstance(target_objects, str):
        target_objects = [target_objects]
    elif target_objects is not None:
        target_objects = [str(item) for item in target_objects if str(item).strip()]

    marked_value = ph.to_input_url(
        marked_image_url or options.get("marked_image_url"),
        marked_image_file or options.get("marked_image_file"),
    )
    effective_prompt = prompt if prompt is not None else options.get("prompt")
    if not target_objects and not marked_value and not effective_prompt:
        effective_prompt = DEFAULT_SEGMENT_PROMPT

    resolved_placement = str(placement or options.get("placement") or "original").strip().lower()
    if resolved_placement not in NB3_PLACEMENTS:
        raise ValueError(f"Nano Banana 3 Segment placement must be 'original' or 'centered', got: {resolved_placement}")

    payload = {
        "image_url": image_value,
        "placement": resolved_placement,
        "aspect_ratio": _normalize_nb3_aspect_ratio(aspect_ratio or options.get("aspect_ratio") or "auto"),
        "resolution": _normalize_nb3_resolution(resolution or options.get("resolution") or "2K"),
        "thinking_level": _normalize_nb3_thinking_level(thinking_level or options.get("thinking_level") or "medium"),
        "safety_tolerance": _normalize_nb3_safety_tolerance(
            safety_tolerance if safety_tolerance is not None else options.get("safety_tolerance", "4")
        ),
    }
    if target_objects:
        payload["objects"] = target_objects
    if marked_value:
        payload["marked_image_url"] = marked_value
    if effective_prompt:
        payload["prompt"] = str(effective_prompt)

    effective_seed = seed if seed is not None else options.get("seed")
    if effective_seed is not None:
        payload["seed"] = int(effective_seed)
    effective_sync = sync_mode if sync_mode is not None else options.get("sync_mode")
    if effective_sync is not None:
        payload["sync_mode"] = bool(effective_sync)

    client = http or HttpClient()
    result = submit(client, api, endpoint, payload, int(timeout_seconds), poll_interval)
    files = _extract_image_files(result)
    if not files:
        raise RuntimeError(f"fal.ai Nano Banana 3 Segment returned no image: {result}")

    saved = _save_image_series(client, files, Path(target_path), "png")
    record = {
        "provider": "fal",
        "model": endpoint,
        "placement": resolved_placement,
        "resolution": payload["resolution"],
        "output_paths": saved,
    }
    if target_objects:
        record["objects"] = target_objects
    if isinstance(result.get("description"), str) and result["description"]:
        record["description"] = result["description"]
    return write_metadata(record, metadata_dir or Path(saved[0]).parent)


def dense_perception(
    target_path,
    config,
    http=None,
    use_case=None,
    step=None,
    endpoint=None,
    model=None,
    image_url=None,
    image_file=None,
    task=None,
    target_object=None,
    prompt=None,
    aspect_ratio=None,
    resolution=None,
    thinking_level=None,
    seed=None,
    safety_tolerance=None,
    sync_mode=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=5,
    timeout_seconds=600,
    **kwargs,
):
    """Generate pixel-aligned PNG map for instance_segmentation, metric_depth, or surface_normals."""
    options = dict(provider_options or {})
    if use_case and not endpoint and not model and not options.get("endpoint") and not options.get("model"):
        resolved_step = step or "dense_perception"
        if catalog.step(use_case, resolved_step) is not None:
            entry = catalog.resolve(config, use_case, resolved_step)
            endpoint = entry.get("model")
    endpoint = endpoint or model or options.get("endpoint") or options.get("model") or NANO_BANANA_3_DENSE_ENDPOINT
    api = _api(config)

    image_value = ph.to_input_url(image_url or options.get("image_url"), image_file or options.get("image_file"))
    if not image_value:
        raise ValueError("Nano Banana 3 Dense Perception requires image_url or image_file")

    resolved_task = str(task or options.get("task") or "").strip().lower()
    if resolved_task not in NB3_DENSE_TASKS:
        raise ValueError(
            "Nano Banana 3 Dense Perception task must be one of "
            f"{sorted(NB3_DENSE_TASKS)}, got: {resolved_task or None}"
        )

    payload = {
        "image_url": image_value,
        "task": resolved_task,
        "aspect_ratio": _normalize_nb3_aspect_ratio(aspect_ratio or options.get("aspect_ratio") or "auto"),
        "resolution": _normalize_nb3_resolution(resolution or options.get("resolution") or "2K"),
        "thinking_level": _normalize_nb3_thinking_level(thinking_level or options.get("thinking_level") or "high"),
        "safety_tolerance": _normalize_nb3_safety_tolerance(
            safety_tolerance if safety_tolerance is not None else options.get("safety_tolerance", "4")
        ),
    }

    effective_target = target_object if target_object is not None else options.get("target")
    if effective_target:
        payload["target"] = str(effective_target)

    effective_prompt = prompt if prompt is not None else options.get("prompt")
    if effective_prompt:
        payload["prompt"] = str(effective_prompt)

    effective_seed = seed if seed is not None else options.get("seed")
    if effective_seed is not None:
        payload["seed"] = int(effective_seed)

    effective_sync = sync_mode if sync_mode is not None else options.get("sync_mode")
    if effective_sync is not None:
        payload["sync_mode"] = bool(effective_sync)

    client = http or HttpClient()
    result = submit(client, api, endpoint, payload, int(timeout_seconds), poll_interval)
    map_file = _extract_named_file(result, "image")
    if not map_file:
        candidates = _extract_image_files(result)
        map_file = candidates[0] if candidates else None
    if not map_file:
        raise RuntimeError(f"fal.ai Dense Perception returned no image: {result}")

    ext = _ext_for_file(map_file, fallback="png")
    target = _apply_ext(Path(target_path), ext)
    _download_media_to(client, map_file["url"], target)
    record = {
        "provider": "fal",
        "model": endpoint,
        "task": result.get("task") or resolved_task,
        "resolution": payload["resolution"],
        "output_paths": [str(target)],
    }
    if effective_target:
        record["target"] = str(effective_target)
    if isinstance(result.get("description"), str) and result["description"]:
        record["description"] = result["description"]
    return write_metadata(record, metadata_dir or target.parent)


def plan_svg_generation(item, config):
    options = dict(item.get("provider_options") or {})
    use_case = item.get("use_case") or "frontend-2d"
    step = item.get("step") or "svg"
    provider = options.get("provider")
    model = options.get("model")
    if not provider and catalog.step(use_case, step) is not None:
        entry = catalog.resolve(config, use_case, step)
        provider = entry["provider"]
        model = model or entry["model"]
    provider = (provider or "fal").lower()
    model = model or NANO_BANANA_3_SVG_ENDPOINT

    if is_gpt_image_26(model):
        return {
            "provider": provider,
            "model": model,
            "protocol": "fal-svg",
            "prompt": item.get("prompt"),
            "output_format": "svg",
            "image_size": options.get("image_size") or item.get("size") or "landscape_4_3",
            **({"svg_model": options["svg_model"]} if options.get("svg_model") else {}),
        }

    resolved_ratio, resolved_res = _resolve_nb3_size_and_ratio(
        aspect_ratio=options.get("aspect_ratio"),
        resolution=options.get("resolution"),
        size=item.get("size") or options.get("size"),
        default_resolution="1K",
    )
    plan = {
        "provider": provider,
        "model": model,
        "protocol": "fal-svg",
        "prompt": item.get("prompt"),
        "aspect_ratio": resolved_ratio or "auto",
        "resolution": resolved_res or "1K",
        "thinking_level": options.get("thinking_level") or "medium",
    }
    try:
        plan["aspect_ratio"] = _normalize_nb3_aspect_ratio(plan["aspect_ratio"])
        plan["resolution"] = _normalize_nb3_resolution(plan["resolution"])
        plan["thinking_level"] = _normalize_nb3_thinking_level(plan["thinking_level"])
        if options.get("safety_tolerance") is not None:
            _normalize_nb3_safety_tolerance(options["safety_tolerance"])
    except ValueError as exc:
        plan["validation_error"] = str(exc)
    return plan


def plan_upsample(item, config):
    options = dict(item.get("provider_options") or {})
    use_case = item.get("use_case") or "frontend-2d"
    step = item.get("step") or "upsample"
    provider = options.get("provider")
    model = options.get("model")
    if not provider and catalog.step(use_case, step) is not None:
        entry = catalog.resolve(config, use_case, step)
        provider = entry["provider"]
        model = model or entry["model"]
    provider = (provider or "fal").lower()
    model = model or NANO_BANANA_3_UPSAMPLE_ENDPOINT

    raw_res = options.get("resolution") or item.get("size") or "2K"
    raw_fmt = item.get("format") or options.get("output_format") or "png"
    plan = {
        "provider": provider,
        "model": model,
        "protocol": "fal-upsample",
        "resolution": raw_res,
        "output_format": raw_fmt,
    }
    try:
        plan["resolution"] = _normalize_nb3_resolution(raw_res, allowed=NB3_UPSAMPLE_RESOLUTIONS)
        plan["output_format"] = _normalize_nb3_output_format(raw_fmt)
    except ValueError as exc:
        plan["validation_error"] = str(exc)
    return plan


def plan_dense_perception(item, config):
    options = dict(item.get("provider_options") or {})
    use_case = item.get("use_case") or "concept-art"
    step = item.get("step") or "dense_perception"
    provider = options.get("provider")
    model = options.get("model")
    if not provider and catalog.step(use_case, step) is not None:
        entry = catalog.resolve(config, use_case, step)
        provider = entry["provider"]
        model = model or entry["model"]
    provider = (provider or "fal").lower()
    model = model or NANO_BANANA_3_DENSE_ENDPOINT

    plan = {
        "provider": provider,
        "model": model,
        "protocol": "fal-dense-perception",
        "task_type": options.get("task"),
        "resolution": options.get("resolution") or "2K",
        "aspect_ratio": options.get("aspect_ratio") or "auto",
        "thinking_level": options.get("thinking_level") or "high",
    }
    try:
        task = str(options.get("task") or "").strip().lower()
        if task not in NB3_DENSE_TASKS:
            raise ValueError(f"dense-perception task must be one of {sorted(NB3_DENSE_TASKS)}, got: {task or None}")
        plan["task_type"] = task
        plan["resolution"] = _normalize_nb3_resolution(plan["resolution"])
        plan["aspect_ratio"] = _normalize_nb3_aspect_ratio(plan["aspect_ratio"])
        plan["thinking_level"] = _normalize_nb3_thinking_level(plan["thinking_level"])
    except ValueError as exc:
        plan["validation_error"] = str(exc)
    return plan


def plan_nb3_image(item, model):
    options = dict(item.get("provider_options") or {})
    resolved_ratio, resolved_res = _resolve_nb3_size_and_ratio(
        aspect_ratio=options.get("aspect_ratio"),
        resolution=options.get("resolution"),
        size=item.get("size") or options.get("size"),
        default_resolution="1K",
    )
    bg = item.get("background") or options.get("background")
    fmt = item.get("format") or options.get("output_format") or "png"
    plan = {
        "provider": "fal",
        "model": model,
        "protocol": "fal-image",
        "size": item.get("size"),
        "prompt": item.get("prompt"),
        "aspect_ratio": resolved_ratio or "auto",
        "resolution": resolved_res or "1K",
        "output_format": fmt,
    }
    if bg:
        plan["background"] = bg
    if options.get("thinking_level"):
        plan["thinking_level"] = options["thinking_level"]
    try:
        plan["aspect_ratio"] = _normalize_nb3_aspect_ratio(plan["aspect_ratio"])
        plan["resolution"] = _normalize_nb3_resolution(plan["resolution"])
        plan["output_format"] = _normalize_nb3_output_format(fmt)
        if bg:
            norm_bg = _normalize_nb3_background(bg)
            plan["background"] = norm_bg
            if norm_bg == "transparent" and plan["output_format"] != "png":
                raise ValueError("Nano Banana 3 background='transparent' requires output_format='png'")
        if options.get("thinking_level"):
            plan["thinking_level"] = _normalize_nb3_thinking_level(options["thinking_level"])
        if model.lower().endswith("/video-to-image") and not (options.get("video_url") or options.get("video_file")):
            raise ValueError("Nano Banana 3 video-to-image requires provider_options.video_url or video_file")
    except ValueError as exc:
        plan["validation_error"] = str(exc)
    return plan


def plan_nb3_layer_decomposition(item, model):
    options = dict(item.get("provider_options") or {})
    raw_size = item.get("size") or options.get("size")
    resolved_ratio, resolved_res = _resolve_nb3_size_and_ratio(
        aspect_ratio=options.get("aspect_ratio"),
        resolution=options.get("resolution"),
        size=None if raw_size in (None, "", "auto") else raw_size,
        default_resolution="2K",
    )
    plan = {
        "provider": "fal",
        "model": model or NANO_BANANA_3_LAYERS_ENDPOINT,
        "protocol": "fal-layer-decomposition",
        "resolution": resolved_res or "2K",
        "aspect_ratio": resolved_ratio or "auto",
        "thinking_level": options.get("thinking_level") or "high",
        "prompt": item.get("prompt") or "",
    }
    try:
        plan["resolution"] = _normalize_nb3_resolution(plan["resolution"])
        plan["aspect_ratio"] = _normalize_nb3_aspect_ratio(plan["aspect_ratio"])
        plan["thinking_level"] = _normalize_nb3_thinking_level(plan["thinking_level"])
        if options.get("layers") is not None:
            layer_descs = options["layers"]
            if not isinstance(layer_descs, (list, tuple)) or not (3 <= len(layer_descs) <= 6):
                raise ValueError("Nano Banana 3 layer decomposition 'layers' must contain 3 to 6 descriptions")
        elif options.get("num_layers") is not None:
            count = int(options["num_layers"])
            if count < 3 or count > 6:
                raise ValueError(f"Nano Banana 3 layer decomposition num_layers must be within [3, 6], got: {count}")
    except (TypeError, ValueError) as exc:
        plan["validation_error"] = str(exc)
    return plan


def image_to_3d(
    prompt,
    target_path,
    config,
    http=None,
    endpoint=None,
    model=None,
    image_url=None,
    image_file=None,
    image_urls=None,
    image_files=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=10,
    timeout_seconds=1800,
    **kwargs,
):
    api = _api(config)
    options = dict(provider_options or {})
    endpoint = endpoint or model or options.get("endpoint") or options.get("model") or DEFAULT_3D_ENDPOINT
    collected = _collect_input_urls(image_url, image_file, image_urls, image_files, options)
    image_value = collected[0] if collected else None
    ep = endpoint.lower()

    if _is_hi3d(endpoint) and "multi-view" in ep:
        payload = _hi3d_multiview_input(collected, options)
    elif ("multi-image-to-3d" in ep) or ("multiview-to-3d" in ep):
        if not collected:
            raise RuntimeError(f"fal.ai {endpoint} needs image_urls or image_files")
        if _is_tripo_fal(endpoint) and len(collected) < 2:
            raise ValueError(f"{endpoint} requires 2 to 4 view images, got {len(collected)}")
        payload = _model_input(endpoint, collected, options)
    else:
        if not image_value:
            raise RuntimeError("fal.ai image-to-3D needs image_url or image_file")
        payload = _model_input(endpoint, image_value, options)

    client = http or HttpClient()
    result = submit(client, api, endpoint, payload, int(timeout_seconds), poll_interval)
    return _save_model_result(client, result, target_path, endpoint, prompt, metadata_dir)


def text_to_3d(
    prompt,
    target_path,
    config,
    http=None,
    endpoint=None,
    model=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=10,
    timeout_seconds=1800,
    **kwargs,
):
    api = _api(config)
    options = dict(provider_options or {})
    endpoint = endpoint or model or options.get("endpoint") or options.get("model") or "fal-ai/meshy/v6/text-to-3d"
    ep = endpoint.lower()
    if _is_hunyuan_v36(endpoint):
        payload = _hunyuan_v36_fields({"prompt": prompt}, options, _V36_TEXT_KEYS)
    elif "hunyuan" in ep:
        payload = {"prompt": prompt}
        for key in ("generate_type", "enable_pbr", "face_count"):
            if key in options:
                payload[key] = options[key]
    elif _is_tripo_fal(endpoint):
        payload = {"prompt": prompt}
        for key in _TRIPO_H35_TEXT_KEYS:
            if key in options and options[key] is not None:
                payload[key] = options[key]
    elif _is_meshy_v75(endpoint):
        payload = {"prompt": prompt, "mode": options.get("mode", "full")}
        for key in _MESHY_V75_TEXT_KEYS:
            if key != "mode" and key in options and options[key] is not None:
                payload[key] = options[key]
    else:
        payload = {
            "prompt": prompt,
            "mode": options.get("mode", "full"),
            "topology": options.get("topology", "triangle"),
            "target_polycount": options.get("target_polycount", 30000),
            "symmetry_mode": options.get("symmetry_mode", "auto"),
            "should_remesh": options.get("should_remesh", True),
            "enable_pbr": options.get("enable_pbr", True),
        }
    client = http or HttpClient()
    result = submit(client, api, endpoint, payload, int(timeout_seconds), poll_interval)
    return _save_model_result(client, result, target_path, endpoint, prompt, metadata_dir)


def rig_model(
    target_path,
    config,
    http=None,
    endpoint=None,
    model_url=None,
    image_file=None,
    prompt=None,
    animate=False,
    metadata_dir=None,
    provider_options=None,
    poll_interval=10,
    timeout_seconds=1800,
    **kwargs,
):
    api = _api(config)
    options = dict(provider_options or {})
    endpoint = endpoint or options.get("model") or "fal-ai/meshy/rigging"
    ep = endpoint.lower()
    source = model_url or options.get("model_url") or ph.to_input_url(None, image_file or options.get("image_file"))
    if "hunyuan-motion" in ep:
        payload = {
            "prompt": prompt or options.get("prompt") or "A person walks forward",
            "output_format": options.get("output_format", "fbx"),
        }
        if options.get("duration") is not None:
            payload["duration"] = options["duration"]
    elif _is_hyper3d_rigging(endpoint):
        if not source:
            raise RuntimeError("fal.ai Hyper3D Rigging needs model_url or a local model file")
        payload = {"model_url": source}
        for key in _HYPER3D_RIG_KEYS:
            if key in options and options[key] is not None:
                payload[key] = options[key]
        if "bone_template" not in payload:
            rig_type = str(options.get("rig_type") or "").strip().lower()
            if rig_type in {"quadruped", "human", "bird", "dragon", "kaiju", "custom"}:
                payload["bone_template"] = rig_type
            elif options.get("creature"):
                payload["bone_template"] = "quadruped"
        ref_img = options.get("reference_image_url") or options.get("image_url")
        if ref_img:
            payload["image_url"] = ref_img
        if payload.get("animation_presets") and payload.get("animation_urls"):
            raise ValueError("hyper3d/rigging cannot combine animation_presets and animation_urls")
    elif "multi-animation" in ep:
        if not source:
            raise RuntimeError("fal.ai animation needs model_url or a local model file")
        action_ids = options.get("animation_action_ids") or [int(options.get("action_id") or kwargs.get("action_id") or 92)]
        payload = {
            "model_url": source,
            "animation_action_ids": [int(item) for item in action_ids],
            "height_meters": options.get("height_meters", 1.7),
        }
        for key in ("include_fingers", "skeleton_template", "enable_safety_checker"):
            if key in options and options[key] is not None:
                payload[key] = options[key]
    else:
        if not source:
            raise RuntimeError("fal.ai rigging needs model_url or a local model file")
        payload = {"model_url": source, "height_meters": options.get("height_meters", 1.7)}
        for key in ("include_fingers", "skeleton_template", "enable_safety_checker"):
            if key in options and options[key] is not None:
                payload[key] = options[key]
        if animate or options.get("enable_animation"):
            payload["enable_animation"] = True
            payload["animation_action_id"] = int(options.get("action_id") or kwargs.get("action_id") or 92)
    client = http or HttpClient()
    result = submit(client, api, endpoint, payload, int(timeout_seconds), poll_interval)
    return _save_model_result(client, result, target_path, endpoint, prompt, metadata_dir)


def remesh(
    target_path,
    config,
    http=None,
    endpoint=None,
    model_url=None,
    image_file=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=10,
    timeout_seconds=1800,
    **kwargs,
):
    api = _api(config)
    options = dict(provider_options or {})
    endpoint = endpoint or options.get("model") or "tripo3d/tripo/remesh"
    source = model_url or options.get("model_url") or ph.to_input_url(None, image_file or options.get("image_file"))
    if not source:
        raise RuntimeError("fal.ai remesh needs model_url or a local model file")
    payload = {"mesh_url": source, "bake": options.get("bake", True)}
    if options.get("quad"):
        payload["quad"] = True
    if options.get("face_limit") is not None:
        payload["face_limit"] = options["face_limit"]
    client = http or HttpClient()
    result = submit(client, api, endpoint, payload, int(timeout_seconds), poll_interval)
    return _save_model_result(client, result, target_path, endpoint, None, metadata_dir)


def _save_model_result(client, result, target_path, endpoint, prompt, metadata_dir):
    files = ph.collect_remote_files(result)
    primary = _primary_model_file(result, files)
    if not primary:
        raise RuntimeError(f"fal.ai returned no model file: {result}")
    primary_ext = ph.ext_from_url(primary["url"]) or "glb"
    target = _apply_ext(Path(target_path), primary_ext)
    ph.download_to(client, primary["url"], target)
    extra = _download_extras(client, files, primary["url"], target.parent)
    return write_metadata(
        {"provider": "fal", "model": endpoint, "prompt": prompt, "output_paths": [str(target), *extra]},
        metadata_dir or target.parent,
    )


def wildcard(endpoint, input_json, target_path, config, http=None, metadata_dir=None, poll_interval=5, timeout_seconds=1800, **kwargs):
    api = _api(config)
    client = http or HttpClient()
    result = submit(client, api, endpoint, dict(input_json or {}), int(timeout_seconds), poll_interval)
    files = _extract_file_entries(result)
    if not files:
        raise RuntimeError(f"fal.ai wildcard returned no files: {result}")
    ext = _ext_for_file(files[0], fallback="bin")
    target = _apply_ext(Path(target_path), ext)
    _download_media_to(client, files[0]["url"], target)
    extra = _download_extras(client, files, files[0]["url"], target.parent)
    return write_metadata(
        {"provider": "fal", "model": endpoint, "output_paths": [str(target), *extra]},
        metadata_dir or target.parent,
    )


def _image_input(
    endpoint,
    prompt,
    collected_inputs,
    options,
    aspect_ratio=None,
    num_images=1,
    output_format=None,
    resolution=None,
    quality=None,
    background=None,
    size=None,
):
    ep = endpoint.lower()
    if is_gpt_image_26(endpoint):
        return _gpt26_image_input(
            endpoint,
            prompt,
            collected_inputs,
            options,
            aspect_ratio=aspect_ratio,
            num_images=num_images,
            output_format=output_format,
            quality=quality,
            background=background,
            size=size,
        )

    if "gpt-image-2" in ep:
        payload = {
            "prompt": prompt,
            "image_size": options.get("image_size", "auto"),
            "quality": quality or options.get("quality", "medium"),
            "num_images": num_images or options.get("num_images", 1),
            "output_format": output_format or options.get("output_format", "png"),
        }
        if collected_inputs:
            payload["image_urls"] = collected_inputs
        return payload

    if is_nano_banana_3(endpoint):
        return _nb3_image_input(
            endpoint,
            prompt,
            collected_inputs,
            options,
            aspect_ratio=aspect_ratio,
            num_images=num_images,
            output_format=output_format,
            resolution=resolution,
            background=background,
            size=size,
        )

    payload = {
        "prompt": prompt,
        "num_images": num_images or options.get("num_images", 1),
        "output_format": output_format or options.get("output_format", "png"),
        "resolution": resolution or options.get("resolution", "1K"),
        "aspect_ratio": aspect_ratio or options.get("aspect_ratio", "auto"),
        "safety_tolerance": options.get("safety_tolerance", "4"),
    }
    if "/edit" in ep:
        payload["limit_generations"] = options.get("limit_generations", True)
    if collected_inputs:
        payload["image_urls"] = collected_inputs
    return payload


def _parse_gpt26_image_size(size, aspect_ratio, options, is_edit):
    raw = options.get("image_size")
    if raw is None and size:
        raw = size
    if raw is None and aspect_ratio:
        mapped = GPT26_ASPECT_TO_SIZE.get(str(aspect_ratio).strip())
        if mapped is not None:
            return dict(mapped) if isinstance(mapped, dict) else mapped
    if raw is None:
        return "auto" if is_edit else "landscape_4_3"
    if isinstance(raw, dict):
        return {"width": int(raw["width"]), "height": int(raw["height"])}
    token = str(raw).strip()
    if token in GPT26_IMAGE_SIZES:
        return token
    if token in GPT26_ASPECT_TO_SIZE:
        mapped = GPT26_ASPECT_TO_SIZE[token]
        return dict(mapped) if isinstance(mapped, dict) else mapped
    lower = token.lower()
    if "x" in lower:
        parts = lower.split("x", 1)
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            return {"width": int(parts[0]), "height": int(parts[1])}
    return token


def _gpt26_image_input(
    endpoint,
    prompt,
    collected_inputs,
    options,
    aspect_ratio=None,
    num_images=1,
    output_format=None,
    quality=None,
    background=None,
    size=None,
):
    ep = endpoint.lower()
    is_edit = ep.endswith("/edit")
    allowed_formats = GPT26_EDIT_FORMATS if is_edit else GPT26_TEXT_FORMATS

    raw_fmt = str(output_format or options.get("output_format") or "png").strip().lower()
    if raw_fmt == "jpg":
        raw_fmt = "jpeg"
    if raw_fmt not in allowed_formats:
        raise ValueError(f"{endpoint} output_format must be one of {sorted(allowed_formats)}, got: {raw_fmt}")

    raw_quality = str(quality or options.get("quality") or "high").strip().lower()
    if raw_quality not in GPT26_QUALITIES:
        raise ValueError(f"GPT Image 2.6 quality must be one of {sorted(GPT26_QUALITIES)}, got: {raw_quality}")

    raw_bg = str(background or options.get("background") or "auto").strip().lower()
    if raw_bg not in GPT26_BACKGROUNDS:
        raise ValueError(f"GPT Image 2.6 background must be one of {sorted(GPT26_BACKGROUNDS)}, got: {raw_bg}")

    resolved_num = int(num_images or options.get("num_images", 1))
    if raw_fmt == "svg" and resolved_num != 1:
        raise ValueError("GPT Image 2.6 SVG output requires num_images=1")

    payload = {
        "prompt": prompt,
        "image_size": _parse_gpt26_image_size(size, aspect_ratio or options.get("aspect_ratio"), options, is_edit),
        "background": raw_bg,
        "quality": raw_quality,
        "num_images": resolved_num,
        "output_format": raw_fmt,
    }

    reasoning = options.get("reasoning_effort") or options.get("complexity")
    if reasoning:
        norm_reasoning = str(reasoning).strip().lower()
        if norm_reasoning not in GPT26_REASONING_EFFORTS:
            raise ValueError(f"GPT Image 2.6 reasoning_effort must be one of {sorted(GPT26_REASONING_EFFORTS)}, got: {reasoning}")
        payload["reasoning_effort"] = norm_reasoning

    if options.get("output_compression") is not None:
        if raw_fmt not in {"jpeg", "webp"}:
            raise ValueError("GPT Image 2.6 output_compression is only supported for jpeg or webp")
        payload["output_compression"] = int(options["output_compression"])

    if raw_fmt == "gif":
        if options.get("frame_count") is not None:
            payload["frame_count"] = int(options["frame_count"])
        if options.get("frame_duration_ms") is not None:
            payload["frame_duration_ms"] = int(options["frame_duration_ms"])

    if not is_edit and raw_fmt == "svg" and options.get("svg_model"):
        svg_model = str(options["svg_model"]).strip()
        if svg_model not in GPT26_SVG_MODELS:
            raise ValueError(f"GPT Image 2.6 svg_model must be one of {sorted(GPT26_SVG_MODELS)}, got: {svg_model}")
        payload["svg_model"] = svg_model

    if options.get("sync_mode") is not None:
        payload["sync_mode"] = bool(options["sync_mode"])
    if options.get("enable_safety_checker") is not None:
        payload["enable_safety_checker"] = bool(options["enable_safety_checker"])

    if is_edit:
        if not collected_inputs:
            raise ValueError(f"{endpoint} requires at least 1 reference image (image_url/image_file/image_urls)")
        if len(collected_inputs) > GPT26_MAX_REF_IMAGES:
            raise ValueError(f"{endpoint} accepts at most {GPT26_MAX_REF_IMAGES} reference images, got {len(collected_inputs)}")
        payload["image_urls"] = collected_inputs
        mask_value = ph.to_input_url(options.get("mask_url"), options.get("mask_file"))
        markup_value = ph.to_input_url(options.get("markup_image_url"), options.get("markup_image_file"))
        if mask_value and markup_value:
            raise ValueError(f"{endpoint} cannot combine mask_url and markup_image_url")
        if mask_value:
            payload["mask_url"] = mask_value
        if markup_value:
            payload["markup_image_url"] = markup_value

    return payload


def _nb3_image_input(
    endpoint,
    prompt,
    collected_inputs,
    options,
    aspect_ratio=None,
    num_images=1,
    output_format=None,
    resolution=None,
    background=None,
    size=None,
):
    ep = endpoint.lower()
    is_edit = ep.endswith("/edit")
    is_v2i = ep.endswith("/video-to-image")

    resolved_ratio, resolved_res = _resolve_nb3_size_and_ratio(
        aspect_ratio=aspect_ratio or options.get("aspect_ratio"),
        resolution=resolution or options.get("resolution"),
        size=size or options.get("size"),
        default_resolution="1K",
    )

    explicit_fmt = output_format or options.get("output_format")
    raw_bg = background if background is not None else options.get("background")
    norm_bg = _normalize_nb3_background(raw_bg) if raw_bg else None

    if norm_bg == "transparent":
        if explicit_fmt and _normalize_nb3_output_format(explicit_fmt) != "png":
            raise ValueError("Nano Banana 3 background='transparent' requires output_format='png'")
        resolved_fmt = "png"
    else:
        resolved_fmt = _normalize_nb3_output_format(explicit_fmt or "png")

    payload = {
        "prompt": prompt,
        "num_images": int(num_images or options.get("num_images", 1)),
        "aspect_ratio": _normalize_nb3_aspect_ratio(resolved_ratio or "auto"),
        "output_format": resolved_fmt,
        "resolution": _normalize_nb3_resolution(resolved_res or "1K"),
        "safety_tolerance": _normalize_nb3_safety_tolerance(options.get("safety_tolerance", "4")),
        "limit_generations": bool(options.get("limit_generations", True)),
        "thinking_level": _normalize_nb3_thinking_level(options.get("thinking_level") or "medium"),
    }

    if not is_v2i:
        payload["background"] = norm_bg or "auto"
    elif norm_bg:
        raise ValueError("google/nano-banana-3/video-to-image does not support the 'background' field")

    if options.get("system_prompt"):
        payload["system_prompt"] = str(options["system_prompt"])
    if options.get("seed") is not None:
        payload["seed"] = int(options["seed"])
    if options.get("sync_mode") is not None:
        payload["sync_mode"] = bool(options["sync_mode"])
    if options.get("enable_web_search") is not None:
        payload["enable_web_search"] = bool(options["enable_web_search"])
    if not is_v2i and options.get("enable_image_search") is not None:
        payload["enable_image_search"] = bool(options["enable_image_search"])

    mask_value = ph.to_input_url(options.get("mask_url"), options.get("mask_file"))
    video_value = ph.to_input_url(options.get("video_url"), options.get("video_file"))
    pdf_value = ph.to_input_url(options.get("pdf_url"), options.get("pdf_file"))

    if is_v2i:
        if not video_value:
            raise ValueError("google/nano-banana-3/video-to-image requires video_url or video_file")
        payload["video_url"] = video_value
        if collected_inputs:
            if len(collected_inputs) > NB3_MAX_REF_IMAGES:
                raise ValueError(f"video-to-image accepts at most {NB3_MAX_REF_IMAGES} reference images")
            payload["image_urls"] = collected_inputs
        return payload

    if is_edit:
        if collected_inputs:
            if len(collected_inputs) > NB3_MAX_REF_IMAGES:
                raise ValueError(f"Nano Banana 3 Edit accepts at most {NB3_MAX_REF_IMAGES} reference images")
            payload["image_urls"] = collected_inputs
        if mask_value:
            if not collected_inputs:
                raise ValueError("Nano Banana 3 Edit mask_url requires at least one image in image_urls")
            payload["mask_url"] = mask_value
        if video_value:
            payload["video_url"] = video_value
        if pdf_value:
            payload["pdf_url"] = pdf_value
        return payload

    # Text-to-image endpoint (google/nano-banana-3)
    if collected_inputs or mask_value or video_value or pdf_value:
        raise ValueError(
            "google/nano-banana-3 is text-to-image only; use google/nano-banana-3/edit "
            "for reference images, masks, PDFs, or google/nano-banana-3/video-to-image for video context"
        )
    return payload


def _resolve_nb3_size_and_ratio(aspect_ratio=None, resolution=None, size=None, default_resolution="1K"):
    resolved_ratio = aspect_ratio
    resolved_res = resolution
    if size:
        token = str(size).strip()
        upper = token.upper()
        if not resolved_res and upper in NB3_RESOLUTIONS:
            resolved_res = upper
        elif not resolved_ratio and token in NB3_ASPECT_RATIOS:
            resolved_ratio = token
    return resolved_ratio or "auto", resolved_res or default_resolution


def _normalize_nb3_aspect_ratio(value):
    token = str(value or "auto").strip()
    if token not in NB3_ASPECT_RATIOS:
        raise ValueError(f"Nano Banana 3 aspect_ratio must be one of {sorted(NB3_ASPECT_RATIOS)}, got: {value}")
    return token


def _normalize_nb3_resolution(value, allowed=NB3_RESOLUTIONS):
    token = str(value or "1K").strip().upper()
    if token not in allowed:
        raise ValueError(f"Nano Banana 3 resolution must be one of {sorted(allowed)}, got: {value}")
    return token


def _normalize_nb3_output_format(value):
    token = str(value or "png").strip().lower()
    if token == "jpg":
        token = "jpeg"
    if token not in NB3_OUTPUT_FORMATS:
        raise ValueError(f"Nano Banana 3 output_format must be one of {sorted(NB3_OUTPUT_FORMATS)}, got: {value}")
    return token


def _normalize_nb3_background(value):
    token = str(value or "auto").strip().lower()
    if token not in NB3_BACKGROUNDS:
        raise ValueError(f"Nano Banana 3 background must be one of {sorted(NB3_BACKGROUNDS)}, got: {value}")
    return token


def _normalize_nb3_thinking_level(value):
    token = str(value or "medium").strip().lower()
    if token not in NB3_THINKING_LEVELS:
        raise ValueError(f"Nano Banana 3 thinking_level must be one of {sorted(NB3_THINKING_LEVELS)}, got: {value}")
    return token


def _normalize_nb3_safety_tolerance(value):
    token = str(value if value is not None else "4").strip()
    if token not in NB3_SAFETY_TOLERANCES:
        raise ValueError(f"Nano Banana 3 safety_tolerance must be '1'..'6', got: {value}")
    return token


def _as_list(value):
    if not value:
        return []
    if isinstance(value, (list, tuple)):
        return [item for item in value if item]
    return [value]


def _collect_input_urls(image_url, image_file, image_urls, image_files, options):
    urls = []
    for raw in (
        _as_list(image_url)
        + _as_list(image_urls)
        + _as_list(options.get("image_url"))
        + _as_list(options.get("image_urls"))
    ):
        urls.append(str(raw))
    for raw in (
        _as_list(image_file)
        + _as_list(image_files)
        + _as_list(options.get("image_file"))
        + _as_list(options.get("image_files"))
    ):
        urls.append(ph.data_uri(raw))
    return urls


def _extract_named_file(result, key):
    if not isinstance(result, dict):
        return None
    item = result.get(key)
    if isinstance(item, dict) and isinstance(item.get("url"), str) and item["url"]:
        return {
            "url": item["url"],
            "file_name": item.get("file_name"),
            "content_type": item.get("content_type"),
        }
    return None


def _extract_file_entries(obj):
    results = []
    if isinstance(obj, dict):
        url = obj.get("url")
        if isinstance(url, str) and (url.startswith("http") or url.startswith("data:")):
            results.append(
                {
                    "url": url,
                    "file_name": obj.get("file_name"),
                    "content_type": obj.get("content_type"),
                }
            )
        for value in obj.values():
            results.extend(_extract_file_entries(value))
    elif isinstance(obj, list):
        for item in obj:
            results.extend(_extract_file_entries(item))
    return results


def _extract_image_files(result):
    files = _extract_file_entries(result)
    images = [f for f in files if ph.is_image_ext(_ext_for_file(f))]
    return images or files


def _ext_for_file(entry, fallback=None):
    url = str(entry.get("url") or "")
    if url.startswith("data:"):
        header = url.split(",", 1)[0]
        mime = header[5:].split(";", 1)[0].strip().lower()
        if mime == "image/svg+xml":
            return "svg"
        return ph.ext_from_content_type(mime, fallback=fallback)
    ext = ph.ext_from_url(url)
    if ext:
        return ext
    ct = str(entry.get("content_type") or "").split(";", 1)[0].strip().lower()
    if ct == "image/svg+xml":
        return "svg"
    if ct:
        return ph.ext_from_content_type(ct, fallback=fallback)
    fname = entry.get("file_name")
    if fname:
        suffix = Path(fname).suffix.lstrip(".").lower()
        if suffix:
            return "jpg" if suffix == "jpeg" else suffix
    return fallback


def _download_media_to(client, url, target):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    if str(url).startswith("data:"):
        header, payload = str(url).split(",", 1)
        if ";base64" in header.lower():
            raw = base64.b64decode(payload)
        else:
            raw = urllib.parse.unquote_to_bytes(payload)
        target.write_bytes(raw)
        return target
    return ph.download_to(client, url, target)


def _save_image_series(client, files, target_path, fallback_ext):
    saved = []
    for idx, entry in enumerate(files):
        ext = _ext_for_file(entry, fallback=fallback_ext) or "png"
        if idx == 0:
            out = _apply_ext(target_path, ext)
        else:
            base = _apply_ext(target_path, ext)
            out = base.with_name(f"{base.stem}_{idx + 1}{base.suffix}")
        _download_media_to(client, entry["url"], out)
        saved.append(str(out))
    return saved


def _resolve_layer_output_paths(target):
    suffix = target.suffix.lower()
    if suffix == ".json":
        return target.parent, target
    if suffix in {".png", ".jpg", ".jpeg", ".webp"}:
        out_dir = target.parent / f"{target.stem}_layers"
        return out_dir, out_dir / "layers.json"
    return target, target / "layers.json"


def _write_layer_preview_html(out_dir, manifest_data):
    preview_file = out_dir / "preview.html"
    safe_json = json.dumps(manifest_data, ensure_ascii=False).replace("</", "<\\/")
    title = html.escape(f"Layer Preview — {out_dir.name}")
    doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>{title}</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font: 13px/1.5 system-ui, sans-serif; background: #11161f; color: #e6edf3; display: flex; height: 100vh; }}
  .sidebar {{ width: 320px; border-right: 1px solid #263042; padding: 14px; overflow-y: auto; background: #161d29; }}
  .stage-wrap {{ flex: 1; display: flex; align-items: center; justify-content: center; padding: 20px; overflow: auto; }}
  .stage {{ position: relative; display: inline-block; background: repeating-conic-gradient(#1f2736 0% 25%, #2a3447 0% 50%) 50% / 16px 16px; border: 1px solid #303b4f; max-width: 100%; max-height: calc(100vh - 40px); }}
  .stage img.base {{ display: block; max-width: 100%; max-height: calc(100vh - 40px); width: auto; height: auto; }}
  .stage img.layer {{ position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; }}
  .card {{ border: 1px solid #2a3548; border-radius: 6px; padding: 8px 10px; margin-bottom: 8px; background: #1b2433; }}
  .card label {{ display: flex; align-items: center; gap: 8px; cursor: pointer; font-weight: 600; }}
  .meta {{ color: #90a4be; font-size: 11px; margin-top: 4px; }}
  .toolbar {{ display: flex; gap: 6px; margin-bottom: 10px; }}
  button {{ background: #263349; color: #e6edf3; border: 1px solid #384966; border-radius: 4px; padding: 4px 10px; cursor: pointer; }}
  button:hover {{ background: #31415c; }}
</style>
</head>
<body>
  <aside class="sidebar">
    <h3 style="margin:0 0 8px;">{title}</h3>
    <div class="toolbar">
      <button id="show-all" type="button">全部显示</button>
      <button id="hide-layers" type="button">仅看底图</button>
    </div>
    <div id="controls"></div>
  </aside>
  <main class="stage-wrap"><div class="stage" id="stage"></div></main>
<script>
const data = {safe_json};
const stage = document.getElementById("stage");
const controls = document.getElementById("controls");
const els = [];
if (data.base) {{
  const baseImg = document.createElement("img");
  baseImg.className = "base";
  baseImg.src = data.base.file;
  stage.appendChild(baseImg);
  const card = document.createElement("div");
  card.className = "card";
  card.innerHTML = `<label><input type="checkbox" checked> Base (z=0)</label><div class="meta">${{data.base.file}}</div>`;
  card.querySelector("input").addEventListener("change", (e) => {{ baseImg.style.opacity = e.target.checked ? "1" : "0"; }});
  controls.appendChild(card);
}}
for (const layer of (data.layers || [])) {{
  const img = document.createElement("img");
  img.className = "layer";
  img.src = layer.file;
  img.style.zIndex = String(layer.z_index);
  stage.appendChild(img);
  const card = document.createElement("div");
  card.className = "card";
  const desc = layer.description ? `<div class="meta">${{layer.description}}</div>` : "";
  card.innerHTML = `<label><input type="checkbox" checked> Layer z=${{layer.z_index}}</label><div class="meta">${{layer.file}}</div>${{desc}}`;
  const cb = card.querySelector("input");
  cb.addEventListener("change", (e) => {{ img.style.display = e.target.checked ? "block" : "none"; }});
  controls.appendChild(card);
  els.push({{ img, cb }});
}}
document.getElementById("show-all").onclick = () => els.forEach(({{ img, cb }}) => {{ cb.checked = true; img.style.display = "block"; }});
document.getElementById("hide-layers").onclick = () => els.forEach(({{ img, cb }}) => {{ cb.checked = false; img.style.display = "none"; }});
</script>
</body>
</html>
"""
    preview_file.write_text(doc, encoding="utf-8")
    return preview_file


def _is_meshy_v75(endpoint):
    ep = (endpoint or "").lower()
    return "meshy" in ep and "v7.5" in ep


def _is_tripo_fal(endpoint):
    ep = (endpoint or "").lower()
    return ep.startswith("tripo3d/")


def _is_hi3d(endpoint):
    ep = (endpoint or "").lower()
    return "hitem3d/" in ep or "/hi3d/" in ep


def _is_hyper3d_rigging(endpoint):
    ep = (endpoint or "").lower()
    return "hyper3d/rigging" in ep


def _hi3d_multiview_input(collected, options):
    payload = {}
    for slot in ("front", "back", "left", "right"):
        val = ph.to_input_url(options.get(f"{slot}_image_url"), options.get(f"{slot}_image_file"))
        if val:
            payload[f"{slot}_image_url"] = val
    if not payload and collected:
        # Map positional [front, left, back, right] (or single image -> front)
        order = ("front_image_url", "left_image_url", "back_image_url", "right_image_url")
        for key, url in zip(order, collected):
            payload[key] = url
    if not payload:
        raise RuntimeError(
            "hitem3d/hi3d/v3.0/multi-view-to-3d needs front/back/left/right_image_url (or image_urls/image_files)"
        )
    for key in _HI3D_V30_KEYS:
        if key in options and options[key] is not None:
            payload[key] = options[key]
    return payload


def _model_input(endpoint, image_value, options):
    ep = endpoint.lower()
    if _is_meshy_v75(endpoint):
        if "multi-image-to-3d" in ep:
            urls = list(image_value) if isinstance(image_value, (list, tuple)) else [image_value]
            if not (1 <= len(urls) <= 4):
                raise ValueError(f"{endpoint} accepts 1 to 4 images, got {len(urls)}")
            payload = {"image_urls": urls}
        else:
            payload = {"image_url": image_value}
        for key in _MESHY_V75_IMAGE_KEYS:
            if key in options and options[key] is not None:
                payload[key] = options[key]
        return payload
    if _is_tripo_fal(endpoint):
        if "multiview-to-3d" in ep:
            urls = list(image_value) if isinstance(image_value, (list, tuple)) else [image_value]
            if not (2 <= len(urls) <= 4):
                raise ValueError(f"{endpoint} requires 2 to 4 view images, got {len(urls)}")
            payload = {"image_urls": urls}
        else:
            payload = {"image_url": image_value}
        for key in _TRIPO_H35_IMAGE_KEYS:
            if key in options and options[key] is not None:
                payload[key] = options[key]
        return payload
    if _is_hi3d(endpoint):
        payload = {"image_url": image_value}
        for key in _HI3D_V30_KEYS:
            if key in options and options[key] is not None:
                payload[key] = options[key]
        return payload
    if "meshy" in ep:
        payload = {"image_url": image_value}
        for key in ("topology", "target_polycount", "symmetry_mode", "should_remesh", "should_texture", "enable_pbr"):
            if key in options:
                payload[key] = options[key]
        return payload
    if _is_hunyuan_v36(endpoint):
        # v3.6 rejects the v3 field name ``input_image_url``.
        return _hunyuan_v36_fields({"image_url": image_value}, options, _V36_IMAGE_KEYS)
    payload = {"input_image_url": image_value}
    for key in ("generate_type", "enable_pbr", "face_count", "polygon_type"):
        if key in options:
            payload[key] = options[key]
    return payload


def _is_hunyuan_v36(endpoint):
    ep = (endpoint or "").lower()
    return "hunyuan" in ep and "v3.6" in ep


def _hunyuan_v36_fields(payload, options, keys):
    """Copy only the v3.6 fields that were actually set.

    Empty strings and nulls stay out of the body. ``False`` is kept, because
    ``enable_pbr: false`` and ``face_strict_mode: false`` are real choices.
    """
    for key in keys:
        if key not in options or options[key] in (None, ""):
            continue
        payload[key] = _normalize_v36_value(key, options[key])
    if "ao_strength" in payload and not payload.get("view_images"):
        payload.pop("ao_strength")
    return payload


def _normalize_v36_value(key, value):
    if key == "generate_type":
        mapped = _V36_GENERATE_TYPES.get(str(value).strip().lower())
        if not mapped:
            raise RuntimeError("Hunyuan 3D v3.6 generate_type must be Normal or Geometry")
        return mapped
    if key == "texture_resolution":
        mapped = str(value).strip().lower()
        if mapped not in _V36_TEXTURE_RESOLUTIONS:
            raise RuntimeError("Hunyuan 3D v3.6 texture_resolution must be 2k, 4k, or 8k")
        return mapped
    if key == "texture_format":
        mapped = str(value).strip().lower()
        if mapped not in _V36_TEXTURE_FORMATS:
            raise RuntimeError("Hunyuan 3D v3.6 texture_format must be png, jpeg, jpg, or webp")
        return mapped
    if key == "style":
        mapped = str(value).strip().lower()
        if mapped not in _V36_STYLES:
            raise RuntimeError(
                "Hunyuan 3D v3.6 style must be qinghuaci, china_style, sculpture, cartoon, or cyberpunk"
            )
        return mapped
    if key == "face_count":
        count = int(value)
        if count < 1000 or count > 2000000:
            raise RuntimeError("Hunyuan 3D v3.6 face_count must be between 1000 and 2000000")
        return count
    if key in {"face_strict_mode", "enable_pbr", "seamless_texture", "bake_lighting"}:
        return bool(value)
    if key == "ao_strength":
        return float(value)
    if key == "view_images":
        return _normalize_v36_views(value)
    return value


def _normalize_v36_views(value):
    if not isinstance(value, list) or not value:
        raise RuntimeError("Hunyuan 3D v3.6 view_images must be a non-empty list")
    views = []
    seen = set()
    for item in value:
        if not isinstance(item, dict):
            raise RuntimeError("Hunyuan 3D v3.6 view_images items must be objects")
        view = str(item.get("view") or "").strip().lower()
        image_url = item.get("image_url")
        if view not in _V36_VIEWS:
            raise RuntimeError(f"Hunyuan 3D v3.6 view '{view}' is not supported")
        if view in seen:
            raise RuntimeError(f"Hunyuan 3D v3.6 view '{view}' was given more than once")
        if not isinstance(image_url, str) or not image_url:
            raise RuntimeError(f"Hunyuan 3D v3.6 view '{view}' needs an image_url")
        seen.add(view)
        views.append({"view": view, "image_url": image_url})
    return views


def _primary_model_file(result, files):
    """Prefer ``model_glb``, then ``model_mesh``, then ``rigged_character_glb``."""
    if isinstance(result, dict):
        for field in ("model_glb", "model_mesh", "rigged_character_glb"):
            named = result.get(field)
            if isinstance(named, dict) and str(named.get("url") or "").startswith("http"):
                return {
                    "url": named["url"],
                    "file_name": named.get("file_name"),
                    "content_type": named.get("content_type"),
                }
    models = [item for item in files if ph.is_model_ext(ph.ext_from_url(item["url"]))]
    if models:
        return models[0]
    return files[0] if files else None


def _resolve_media_ref(value):
    if not value:
        return None
    text = str(value).strip()
    if text.startswith(("http://", "https://", "data:")):
        return text
    return ph.data_uri(text)


def _resolve_media_list(values):
    if not values:
        return []
    if isinstance(values, str):
        values = [values]
    return [_resolve_media_ref(item) for item in values if item]


def _normalize_fal_video_args(options, kwargs):
    opts = dict(options or {})
    for key, value in (kwargs or {}).items():
        if value is not None and key not in opts:
            opts[key] = value
    return opts


def _resolve_fal_video_endpoint(model, opts):
    endpoint = model or opts.get("model") or opts.get("endpoint") or KLING_V4_T2V
    ep = endpoint.lower()
    task_type = str(opts.get("task_type") or "auto").strip().lower()

    has_video = bool(opts.get("video_url") or opts.get("video_file") or opts.get("source_video"))
    has_start = bool(opts.get("start_image_url") or opts.get("first_frame") or opts.get("image_url") or opts.get("image_file"))
    has_refs = bool(
        opts.get("reference_images")
        or opts.get("reference_image_urls")
        or opts.get("image_urls")
        or opts.get("reference_videos")
        or opts.get("reference_video_urls")
        or opts.get("video_urls")
        or opts.get("reference_audios")
        or opts.get("reference_audio_urls")
        or opts.get("elements")
        or opts.get("voice_ids")
    )

    # Only auto-route when caller selected the generic base text-to-video endpoint.
    if ep == KLING_V4_T2V:
        if task_type == "edit" or has_video:
            return KLING_V4_V2V_EDIT
        if task_type == "reference" or has_refs:
            return KLING_V4_R2V
        if has_start:
            return KLING_V4_I2V
        return KLING_V4_T2V

    if ep == HAPPY_WAN_T2V:
        if task_type == "extend":
            return HAPPY_WAN_EXTEND
        if task_type == "edit" or has_video:
            return HAPPY_WAN_EDIT
        if task_type == "reference" or has_refs:
            return HAPPY_WAN_R2V
        if has_start:
            return HAPPY_WAN_I2V
        return HAPPY_WAN_T2V

    return endpoint


def _is_kling_v4(endpoint):
    return (endpoint or "").lower().startswith("kling/v4/")


def _is_happy_wan(endpoint):
    return (endpoint or "").lower().startswith("alibaba/happy-wan/prime/")


def _build_kling_v4_payload(endpoint, prompt, opts):
    ep = endpoint.lower()
    payload = {}

    if prompt:
        payload["prompt"] = prompt
    if opts.get("multi_prompt") is not None:
        payload["multi_prompt"] = opts["multi_prompt"]
    if not payload.get("prompt") and not payload.get("multi_prompt"):
        raise ValueError(f"{endpoint} requires prompt or multi_prompt")

    resolution = str(opts.get("resolution") or "1080p").strip().lower()
    if resolution not in KLING_V4_RESOLUTIONS:
        raise ValueError(f"Kling 4.0 resolution must be one of {sorted(KLING_V4_RESOLUTIONS)}, got: {resolution}")
    payload["resolution"] = resolution

    if opts.get("duration") is not None:
        duration = int(opts["duration"])
        if not (3 <= duration <= 30):
            raise ValueError(f"Kling 4.0 duration must be between 3 and 30 seconds, got: {duration}")
        payload["duration"] = duration

    if opts.get("hdr") is not None:
        hdr = bool(opts["hdr"])
        if hdr and resolution not in {"1080p", "4k"}:
            raise ValueError("Kling 4.0 hdr=true requires resolution 1080p or 4k")
        payload["hdr"] = hdr

    aspect = opts.get("aspect_ratio") or opts.get("ratio")
    if aspect:
        aspect_str = str(aspect).strip()
        allowed = KLING_V4_ASPECT_RATIOS | ({"auto"} if ("reference-to-video" in ep or "video-to-video" in ep) else set())
        if aspect_str == "adaptive":
            aspect_str = "auto" if "auto" in allowed else "16:9"
        if aspect_str not in allowed:
            raise ValueError(f"{endpoint} aspect_ratio must be one of {sorted(allowed)}, got: {aspect}")
        payload["aspect_ratio"] = aspect_str

    start_img = _resolve_media_ref(
        opts.get("start_image_url") or opts.get("first_frame") or opts.get("image_url") or opts.get("image_file")
    )
    end_img = _resolve_media_ref(opts.get("end_image_url") or opts.get("last_frame"))
    middle_imgs = _resolve_media_list(opts.get("middle_image_urls"))
    ref_imgs = _resolve_media_list(opts.get("image_urls") or opts.get("reference_images") or opts.get("reference_image_urls"))
    ref_videos = _resolve_media_list(opts.get("video_urls") or opts.get("reference_videos") or opts.get("reference_video_urls"))
    src_video = _resolve_media_ref(opts.get("video_url") or opts.get("video_file") or opts.get("source_video"))

    if "image-to-video" in ep:
        if not start_img:
            raise ValueError(f"{endpoint} requires start_image_url (or --first-frame)")
        payload["start_image_url"] = start_img
        if middle_imgs:
            payload["middle_image_urls"] = middle_imgs
        if end_img:
            payload["end_image_url"] = end_img
    elif "reference-to-video" in ep:
        if start_img:
            payload["start_image_url"] = start_img
        if middle_imgs:
            payload["middle_image_urls"] = middle_imgs
        if end_img:
            payload["end_image_url"] = end_img
        if ref_imgs:
            payload["image_urls"] = ref_imgs
        if ref_videos:
            payload["video_urls"] = ref_videos
        if opts.get("elements") is not None:
            payload["elements"] = opts["elements"]
        if opts.get("voice_ids") is not None:
            payload["voice_ids"] = opts["voice_ids"]
        if opts.get("keep_audio") is not None:
            payload["keep_audio"] = bool(opts["keep_audio"])
    elif "video-to-video/edit" in ep:
        video_val = src_video or (ref_videos[0] if ref_videos else None)
        if not video_val:
            raise ValueError(f"{endpoint} requires video_url (or --ref-video)")
        payload["video_url"] = video_val
        extra_videos = ref_videos[1:] if (not src_video and len(ref_videos) > 1) else (ref_videos if src_video else [])
        if extra_videos:
            payload["video_urls"] = extra_videos
        if start_img:
            payload["start_image_url"] = start_img
        if middle_imgs:
            payload["middle_image_urls"] = middle_imgs
        if end_img:
            payload["end_image_url"] = end_img
        if ref_imgs:
            payload["image_urls"] = ref_imgs
        if opts.get("elements") is not None:
            payload["elements"] = opts["elements"]
        if opts.get("voice_ids") is not None:
            payload["voice_ids"] = opts["voice_ids"]
        if opts.get("keep_audio") is not None:
            payload["keep_audio"] = bool(opts["keep_audio"])

    if opts.get("generate_audio") is not None and "keep_audio" not in payload and (
        "reference-to-video" in ep or "video-to-video" in ep
    ):
        payload["keep_audio"] = bool(opts["generate_audio"])

    return payload


def _build_happy_wan_payload(endpoint, prompt, opts):
    ep = endpoint.lower()
    if not prompt:
        raise ValueError(f"{endpoint} requires prompt")
    payload = {"prompt": prompt}

    resolution = str(opts.get("resolution") or "720p").strip().lower()
    if resolution not in HAPPY_WAN_RESOLUTIONS:
        raise ValueError(f"HappyWan Prime resolution must be one of {sorted(HAPPY_WAN_RESOLUTIONS)}, got: {resolution}")
    payload["resolution"] = resolution

    aspect = opts.get("aspect_ratio") or opts.get("ratio")
    if aspect:
        aspect_str = str(aspect).strip()
        if aspect_str == "auto":
            aspect_str = "adaptive"
        if aspect_str not in HAPPY_WAN_ASPECT_RATIOS:
            raise ValueError(f"HappyWan Prime aspect_ratio must be one of {sorted(HAPPY_WAN_ASPECT_RATIOS)}, got: {aspect}")
        payload["aspect_ratio"] = aspect_str

    if opts.get("duration") is not None:
        payload["duration"] = int(opts["duration"])

    audio_val = opts.get("audio")
    if audio_val is None and opts.get("generate_audio") is not None:
        audio_val = opts["generate_audio"]
    if audio_val is not None:
        payload["audio"] = bool(audio_val)

    if opts.get("enable_safety_checker") is not None:
        payload["enable_safety_checker"] = bool(opts["enable_safety_checker"])

    start_img = _resolve_media_ref(
        opts.get("start_image_url") or opts.get("first_frame") or opts.get("image_url") or opts.get("image_file")
    )
    end_img = _resolve_media_ref(opts.get("end_image_url") or opts.get("last_frame"))
    ref_imgs = _resolve_media_list(opts.get("reference_image_urls") or opts.get("reference_images") or opts.get("image_urls"))
    ref_videos = _resolve_media_list(opts.get("reference_video_urls") or opts.get("reference_videos") or opts.get("video_urls"))
    ref_audios = _resolve_media_list(opts.get("reference_audio_urls") or opts.get("reference_audios") or opts.get("audio_urls"))
    src_video = _resolve_media_ref(opts.get("video_url") or opts.get("video_file") or opts.get("source_video"))

    if "image-to-video" in ep:
        if start_img:
            payload["start_image_url"] = start_img
        if end_img:
            payload["end_image_url"] = end_img
    elif "reference-to-video" in ep:
        if ref_imgs:
            payload["reference_image_urls"] = ref_imgs
        if ref_videos:
            payload["reference_video_urls"] = ref_videos
        if ref_audios:
            payload["reference_audio_urls"] = ref_audios
    elif "edit-video" in ep:
        video_val = src_video or (ref_videos[0] if ref_videos else None)
        if not video_val:
            raise ValueError(f"{endpoint} requires video_url (or --ref-video)")
        payload["video_url"] = video_val
        if ref_imgs:
            payload["reference_image_urls"] = ref_imgs
        extra_videos = ref_videos[1:] if (not src_video and len(ref_videos) > 1) else (ref_videos if src_video else [])
        if extra_videos:
            payload["reference_video_urls"] = extra_videos
        if ref_audios:
            payload["reference_audio_urls"] = ref_audios
    elif "extend-video" in ep:
        video_val = src_video or (ref_videos[0] if ref_videos else None)
        if not video_val:
            raise ValueError(f"{endpoint} requires video_url (or --ref-video)")
        payload["video_url"] = video_val
        extra_videos = ref_videos[1:] if (not src_video and len(ref_videos) > 1) else (ref_videos if src_video else [])
        if extra_videos:
            payload["reference_video_urls"] = extra_videos

    return payload


def plan_video_generation(prompt, config, model=None, output_format=None, provider_options=None, **kwargs):
    opts = _normalize_fal_video_args(provider_options, kwargs)
    endpoint = _resolve_fal_video_endpoint(model, opts)
    plan = {
        "provider": "fal",
        "model": endpoint,
        "protocol": "fal-video",
        "prompt": prompt or "",
    }
    try:
        if _is_kling_v4(endpoint):
            payload = _build_kling_v4_payload(endpoint, prompt, opts)
        elif _is_happy_wan(endpoint):
            payload = _build_happy_wan_payload(endpoint, prompt, opts)
        else:
            payload = {"prompt": prompt}
        if payload.get("resolution"):
            plan["resolution"] = payload["resolution"]
        if payload.get("aspect_ratio"):
            plan["aspect_ratio"] = payload["aspect_ratio"]
        if payload.get("duration") is not None:
            plan["duration"] = payload["duration"]
        plan["output_format"] = (output_format or "mp4").lower()
    except ValueError as exc:
        plan["validation_error"] = str(exc)
    return plan


def generate_video(
    prompt,
    target_path,
    config,
    http=None,
    model=None,
    endpoint=None,
    output_format=None,
    metadata_dir=None,
    provider_options=None,
    poll_interval=10,
    timeout_seconds=1800,
    **kwargs,
):
    api = _api(config)
    opts = _normalize_fal_video_args(provider_options, kwargs)
    resolved_endpoint = _resolve_fal_video_endpoint(endpoint or model, opts)

    if _is_kling_v4(resolved_endpoint):
        payload = _build_kling_v4_payload(resolved_endpoint, prompt, opts)
    elif _is_happy_wan(resolved_endpoint):
        payload = _build_happy_wan_payload(resolved_endpoint, prompt, opts)
    else:
        payload = dict(opts)
        if prompt:
            payload["prompt"] = prompt

    client = http or HttpClient()
    result = submit(client, api, resolved_endpoint, payload, int(timeout_seconds), poll_interval)
    video_entry = result.get("video") if isinstance(result, dict) else None
    if isinstance(video_entry, dict) and video_entry.get("url"):
        video_url = video_entry["url"]
        ext = _ext_for_file(video_entry, fallback=output_format or "mp4")
    else:
        files = _extract_file_entries(result)
        if not files:
            raise RuntimeError(f"fal.ai video endpoint {resolved_endpoint} returned no video: {result}")
        video_url = files[0]["url"]
        ext = _ext_for_file(files[0], fallback=output_format or "mp4")

    target = _apply_ext(Path(target_path), ext)
    _download_media_to(client, video_url, target)
    meta = {
        "provider": "fal",
        "model": resolved_endpoint,
        "prompt": prompt,
        "output_paths": [str(target)],
    }
    if payload.get("resolution"):
        meta["resolution"] = payload["resolution"]
    if payload.get("aspect_ratio"):
        meta["aspect_ratio"] = payload["aspect_ratio"]
    if isinstance(result, dict) and result.get("duration") is not None:
        meta["duration"] = result["duration"]
    elif payload.get("duration") is not None:
        meta["duration"] = payload["duration"]
    return write_metadata(meta, metadata_dir or target.parent)


def _download_extras(client, files, primary_url, parent):
    saved = []
    for index, item in enumerate(files):
        if item["url"] == primary_url:
            continue
        name = item.get("file_name") or f"asset-{index}.{_ext_for_file(item, fallback='bin')}"
        path = _download_media_to(client, item["url"], Path(parent) / name)
        saved.append(str(path))
    return saved


def _apply_ext(target, ext):
    ext = (ext or "bin").lower().lstrip(".")
    if ext == "jpeg":
        ext = "jpg"
    if target.suffix.lower().lstrip(".") == ext:
        return target
    return target.with_suffix("." + ext)
