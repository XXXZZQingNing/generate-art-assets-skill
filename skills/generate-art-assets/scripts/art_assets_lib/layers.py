"""Layer decomposition dispatcher (Volcengine Ark Seedream 5.5 / 5.0 & fal.ai Nano Banana 3).

Splits a single concept art, poster, or UI plate into 1 opaque/inpainted base
image plus transparent RGBA layers (up to 99 layers + rich-text OCR on
Volcengine Seedream 5.5; 3-6 full-canvas registered PNG layers up to 8K on
fal.ai Nano Banana 3).
"""

from . import catalog
from . import falai
from . import volcengine


DEFAULT_USE_CASE = "concept-art"
DEFAULT_STEP = "layer_decomposition"


def _infer_layer_provider(model):
    text = (model or "").lower()
    if text.startswith("google/") or text.startswith("fal-ai/") or "nano-banana-3" in text:
        return "fal"
    return "volcengine"


def decompose_layers(
    target_path,
    config,
    http=None,
    provider=None,
    use_case=None,
    step=None,
    model=None,
    prompt=None,
    image_url=None,
    image_file=None,
    size=None,
    output_format=None,
    max_images=None,
    text_recognition=None,
    response_format=None,
    write_preview=True,
    metadata_dir=None,
    provider_options=None,
    **kwargs,
):
    options = dict(provider_options or {})
    entry = None
    if use_case or (not provider and not model and not options.get("provider") and not options.get("model")):
        resolved_use_case = use_case or DEFAULT_USE_CASE
        resolved_step = step or DEFAULT_STEP
        if catalog.step(resolved_use_case, resolved_step) is not None:
            entry = catalog.resolve(config, resolved_use_case, resolved_step)
            provider = provider or entry.get("provider")
            model = model or entry.get("model")

    effective_model = model or options.get("model")
    provider = (provider or options.pop("provider", None) or _infer_layer_provider(effective_model)).lower()
    options.pop("provider", None)

    if provider == "volcengine":
        return volcengine.decompose_layers(
            target_path,
            config,
            http=http,
            model=effective_model or volcengine.SEEDREAM_55_MODEL,
            variant=(entry or {}).get("variant") or options.get("variant"),
            prompt=prompt,
            image_url=image_url,
            image_file=image_file,
            size=size,
            output_format=output_format,
            max_images=max_images,
            text_recognition=text_recognition,
            response_format=response_format,
            write_preview=write_preview,
            metadata_dir=metadata_dir,
            provider_options=options,
            **kwargs,
        )

    if provider == "fal":
        return falai.decompose_layers(
            target_path,
            config,
            http=http,
            endpoint=effective_model or falai.NANO_BANANA_3_LAYERS_ENDPOINT,
            prompt=prompt,
            image_url=image_url,
            image_file=image_file,
            size=size,
            write_preview=write_preview,
            metadata_dir=metadata_dir,
            provider_options=options,
            **kwargs,
        )

    raise ValueError(f"Unsupported layer decomposition provider: {provider}")


def plan_layer_decomposition(item, config):
    options = dict(item.get("provider_options") or {})
    use_case = item.get("use_case") or DEFAULT_USE_CASE
    step = item.get("step") or DEFAULT_STEP
    provider = options.get("provider")
    model = options.get("model")
    variant = options.get("variant")

    if not provider and not model and catalog.step(use_case, step) is not None:
        entry = catalog.resolve(config, use_case, step)
        provider = entry["provider"]
        model = model or entry["model"]
        variant = variant or entry.get("variant")

    provider = (provider or _infer_layer_provider(model)).lower()

    if provider == "fal":
        return falai.plan_nb3_layer_decomposition(item, model or falai.NANO_BANANA_3_LAYERS_ENDPOINT)

    model = volcengine.resolve_model_id(model or volcengine.SEEDREAM_55_MODEL)
    raw_size = item.get("size") or options.get("size") or "auto"

    plan = {
        "provider": provider,
        "model": model,
        "protocol": f"{provider}-layer-decomposition",
        "size": raw_size,
        "prompt": item.get("prompt") or volcengine.DEFAULT_LAYER_PROMPT,
    }
    if options.get("max_images") is not None:
        plan["max_images"] = options["max_images"]
    if options.get("text_recognition") is not None:
        plan["text_recognition"] = bool(options["text_recognition"])

    try:
        plan["size"] = volcengine.validate_layer_size(raw_size)
    except ValueError as exc:
        plan["size_error"] = str(exc)

    if options.get("max_images") is not None:
        try:
            val = int(options["max_images"])
            if val < 2 or val > 100:
                plan["size_error"] = f"max_images must be within [2, 100], got: {val}"
        except (TypeError, ValueError):
            plan["size_error"] = f"max_images must be an integer in [2, 100], got: {options['max_images']}"

    if variant and not volcengine.is_seedream_55(model, variant):
        if options.get("max_images") is not None or options.get("text_recognition"):
            plan["size_warning"] = f"max_images/text_recognition require {volcengine.SEEDREAM_55_MODEL}"

    return plan
