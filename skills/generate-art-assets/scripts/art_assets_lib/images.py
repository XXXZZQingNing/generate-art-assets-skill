"""Image generation dispatcher.

Routes a request to the right provider (RunningHub, Volcengine, fal.ai, or the
legacy APIYI GPT Image / Gemini path). The provider is chosen by, in order: an
explicit ``provider``; a use-case/step selection resolved from ``catalog.json``
and ``config["use_cases"]``; inference from the model id; otherwise APIYI.

The AI decides prompt, size, ratio, and format; the human only decides which
model each use-case step uses (via the Electron config app).
"""

from . import catalog
from . import apiyi
from . import runninghub
from . import volcengine
from . import falai


_IMAGE_STEP_IDS = ("image", "concept")


def default_image_step(use_case):
    cat = catalog.category(use_case)
    if not cat:
        return "image"
    step_ids = [s["id"] for s in cat.get("steps", [])]
    for candidate in _IMAGE_STEP_IDS:
        if candidate in step_ids:
            return candidate
    return step_ids[0] if step_ids else "image"


def infer_provider(model):
    text = (model or "").lower()
    if text.startswith("doubao-seedream"):
        return "volcengine"
    if text.startswith("rhart-") or text.startswith("dola-"):
        return "runninghub"
    if text.startswith("fal-ai/") or text.startswith("openai/") or text.startswith("google/"):
        return "fal"
    return "apiyi"


def generate_image(
    prompt,
    target_path,
    config,
    http=None,
    provider=None,
    use_case=None,
    step=None,
    model=None,
    size=None,
    quality=None,
    background=None,
    output_format=None,
    aspect_ratio=None,
    image_url=None,
    image_file=None,
    image_urls=None,
    image_files=None,
    metadata_dir=None,
    provider_options=None,
    **kwargs,
):
    options = dict(provider_options or {})
    entry = None
    if use_case:
        step = step or default_image_step(use_case)
        entry = catalog.resolve(config, use_case, step)
        provider = provider or entry.get("provider")
        model = model or entry.get("model")

    provider = (provider or options.pop("provider", None) or infer_provider(model or options.get("model"))).lower()
    options.pop("provider", None)

    if provider == "runninghub":
        rh_aspect_ratio = aspect_ratio
        if (entry or {}).get("skybox") and not rh_aspect_ratio and not options.get("aspect_ratio"):
            size_val = size or options.get("size")
            if not size_val or str(size_val).strip().lower() in runninghub.NB21_RESOLUTIONS:
                rh_aspect_ratio = "21:9"
        return runninghub.generate_image(
            prompt,
            target_path,
            config,
            http=http,
            model=model or options.get("model"),
            path=(entry or {}).get("path") or options.get("path"),
            gif=bool((entry or {}).get("gif") or options.get("gif")),
            size=size,
            aspect_ratio=rh_aspect_ratio,
            quality=quality,
            background=background,
            output_format=output_format,
            image_url=image_url,
            image_file=image_file,
            image_urls=image_urls,
            metadata_dir=metadata_dir,
            provider_options=options,
            **kwargs,
        )
    if provider == "volcengine":
        return volcengine.generate_image(
            prompt,
            target_path,
            config,
            http=http,
            model=model or options.get("model"),
            variant=(entry or {}).get("variant") or options.get("variant"),
            size=size,
            output_format=output_format,
            background=background,
            image_url=image_url,
            image_file=image_file,
            image_urls=image_urls,
            image_files=image_files,
            metadata_dir=metadata_dir,
            provider_options=options,
            **kwargs,
        )
    if provider == "fal":
        if (entry or {}).get("skybox") and not aspect_ratio:
            aspect_ratio = "21:9"
        return falai.generate_image(
            prompt,
            target_path,
            config,
            http=http,
            endpoint=model or options.get("model") or options.get("endpoint"),
            image_url=image_url,
            image_file=image_file,
            image_urls=image_urls,
            image_files=image_files,
            aspect_ratio=aspect_ratio,
            output_format=output_format,
            quality=quality,
            background=background,
            size=size,
            metadata_dir=metadata_dir,
            provider_options=options,
            **kwargs,
        )

    # Legacy APIYI (GPT Image / Gemini) path.
    if model:
        options.setdefault("model", model)
    forwarded = dict(kwargs)
    if size is not None:
        forwarded["size"] = size
    if quality is not None:
        forwarded["quality"] = quality
    if output_format is not None:
        forwarded["output_format"] = output_format
    if aspect_ratio is not None:
        forwarded["aspect_ratio"] = aspect_ratio
    return apiyi.generate_image(
        prompt,
        target_path,
        config,
        http=http,
        metadata_dir=metadata_dir,
        provider_options=options,
        **forwarded,
    )
