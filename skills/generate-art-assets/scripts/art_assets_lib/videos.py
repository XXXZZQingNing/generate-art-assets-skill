"""Video generation dispatcher.

Routes video generation and task management requests to the configured provider
(Volcengine Ark Seedance 2.5 / 2.0 or fal.ai Kling 4.0 / HappyWan Prime).
Provider selection order: explicit ``provider`` -> inference from explicit
``model`` -> ``catalog.resolve(config, use_case, step)`` -> ``volcengine``.
"""

from . import catalog
from . import falai
from . import volcengine_video


def infer_video_provider(model):
    text = (model or "").lower()
    if text.startswith(("kling/", "alibaba/", "fal-ai/", "bytedance/")):
        return "fal"
    if text.startswith(("doubao-seedance", "seedance-", "ep-")):
        return "volcengine"
    return "volcengine"


def _resolve_route(config, provider=None, use_case=None, step=None, model=None, options=None):
    options = dict(options or {})
    explicit_provider = provider or options.pop("provider", None)
    explicit_model = model or options.get("model")
    entry = None
    if not explicit_provider and not explicit_model:
        effective_use_case = use_case or "video"
        effective_step = step or "generate"
        if catalog.step(effective_use_case, effective_step) is not None:
            entry = catalog.resolve(config, effective_use_case, effective_step)
            explicit_provider = entry.get("provider")
            explicit_model = entry.get("model")
    elif use_case and not explicit_provider:
        if explicit_model:
            explicit_provider = infer_video_provider(explicit_model)
        else:
            effective_step = step or "generate"
            if catalog.step(use_case, effective_step) is not None:
                entry = catalog.resolve(config, use_case, effective_step)
                explicit_provider = entry.get("provider")
                explicit_model = entry.get("model")

    resolved_provider = (
        explicit_provider
        or infer_video_provider(explicit_model)
    ).lower()
    resolved_model = explicit_model or (entry or {}).get("model")
    entry_variant = (
        (entry or {}).get("variant")
        if entry and resolved_model == entry.get("model")
        else ""
    )
    variant = options.get("variant") or entry_variant or ""
    return resolved_provider, resolved_model, variant, options


def plan_video_generation(item, config):
    options = dict(item.get("provider_options") or {})
    provider, model, variant, clean_opts = _resolve_route(
        config,
        provider=options.get("provider"),
        use_case=item.get("use_case") or "video",
        step=item.get("step") or "generate",
        model=options.get("model"),
        options=options,
    )
    if provider == "volcengine":
        return volcengine_video.plan_video_generation(
            prompt=item.get("prompt"),
            config=config,
            model=model,
            variant=variant,
            output_format=item.get("format") or clean_opts.get("output_format"),
            provider_options=clean_opts,
        )
    if provider == "fal":
        return falai.plan_video_generation(
            prompt=item.get("prompt"),
            config=config,
            model=model,
            output_format=item.get("format") or clean_opts.get("output_format"),
            provider_options=clean_opts,
        )
    raise ValueError(f"Unsupported video provider: {provider}")


def generate_video(
    prompt,
    target_path,
    config,
    http=None,
    provider=None,
    use_case=None,
    step=None,
    model=None,
    output_format=None,
    metadata_dir=None,
    provider_options=None,
    **kwargs,
):
    options = dict(provider_options or {})
    resolved_provider, resolved_model, variant, clean_opts = _resolve_route(
        config,
        provider=provider,
        use_case=use_case,
        step=step,
        model=model,
        options=options,
    )
    clean_opts.pop("provider", None)

    if resolved_provider == "volcengine":
        return volcengine_video.generate_video(
            prompt,
            target_path,
            config,
            http=http,
            model=resolved_model,
            variant=variant,
            output_format=output_format,
            metadata_dir=metadata_dir,
            provider_options=clean_opts,
            **kwargs,
        )
    if resolved_provider == "fal":
        return falai.generate_video(
            prompt,
            target_path,
            config,
            http=http,
            model=resolved_model,
            output_format=output_format,
            metadata_dir=metadata_dir,
            provider_options=clean_opts,
            **kwargs,
        )
    raise ValueError(f"Unsupported video provider: {resolved_provider}")


def get_video_task(task_id, config, provider="volcengine", http=None, **kwargs):
    if (provider or "volcengine").lower() == "volcengine":
        return volcengine_video.get_video_task(task_id, config, http=http, **kwargs)
    raise ValueError(f"Unsupported video provider: {provider}")


def list_video_tasks(config, provider="volcengine", http=None, **kwargs):
    if (provider or "volcengine").lower() == "volcengine":
        return volcengine_video.list_video_tasks(config, http=http, **kwargs)
    raise ValueError(f"Unsupported video provider: {provider}")


def delete_video_task(task_id, config, provider="volcengine", http=None, **kwargs):
    if (provider or "volcengine").lower() == "volcengine":
        return volcengine_video.delete_video_task(task_id, config, http=http, **kwargs)
    raise ValueError(f"Unsupported video provider: {provider}")


def download_video_task(task_id, target_path, config, provider="volcengine", http=None, **kwargs):
    if (provider or "volcengine").lower() == "volcengine":
        return volcengine_video.download_video_task(task_id, target_path, config, http=http, **kwargs)
    raise ValueError(f"Unsupported video provider: {provider}")
