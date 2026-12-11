from . import hunyuan3d
from . import meshy
from . import falai
from . import tripo3d


hunyuan_generate_3d = hunyuan3d.generate_3d
meshy_generate_3d = meshy.generate_3d
hunyuan_rig = hunyuan3d.rig
meshy_rig = meshy.rig
hunyuan_animate = hunyuan3d.animate
meshy_animate = meshy.animate
hunyuan_convert = hunyuan3d.convert
meshy_convert = meshy.convert


def generate_3d(prompt, target_path, config, http=None, metadata_dir=None, **kwargs):
    provider = _provider(config, kwargs)
    kwargs = _strip_provider(kwargs)
    model = kwargs.pop("model", None) or kwargs.pop("endpoint", None)
    kind = kwargs.pop("kind", None)
    if provider == "hunyuan3d":
        return hunyuan_generate_3d(prompt, target_path, config, http=http, metadata_dir=metadata_dir, **kwargs)
    if provider == "meshy":
        if model and not kwargs.get("ai_model"):
            kwargs["ai_model"] = model
        return meshy_generate_3d(prompt, target_path, config, http=http, metadata_dir=metadata_dir, **kwargs)
    if provider == "fal":
        text_mode = kind == "text_to_3d" or (model and "text-to-3d" in model)
        if text_mode:
            return falai.text_to_3d(
                prompt,
                target_path,
                config,
                http=http,
                endpoint=model,
                metadata_dir=metadata_dir,
                **_select(kwargs, {"provider_options", "poll_interval", "timeout_seconds"}),
            )
        return falai.image_to_3d(
            prompt,
            target_path,
            config,
            http=http,
            endpoint=model,
            metadata_dir=metadata_dir,
            **_select(kwargs, {"image_url", "image_file", "image_urls", "image_files", "provider_options", "poll_interval", "timeout_seconds"}),
        )
    if provider == "tripo":
        has_image = bool(kwargs.get("image_url") or kwargs.get("image_file"))
        kind = kind or ("text_to_3d" if (prompt and not has_image) else "image_to_3d")
        if kind == "text_to_3d":
            return tripo3d.text_to_model(
                prompt,
                target_path,
                config,
                http=http,
                model=model,
                metadata_dir=metadata_dir,
                **_select(kwargs, {"provider_options", "poll_interval", "timeout_seconds"}),
            )
        return tripo3d.image_to_model(
            prompt,
            target_path,
            config,
            http=http,
            model=model,
            metadata_dir=metadata_dir,
            **_select(kwargs, {"image_url", "image_file", "provider_options", "poll_interval", "timeout_seconds"}),
        )
    raise ValueError(f"Unsupported 3D provider: {provider}")


def rig(target_path, config, http=None, metadata_dir=None, **kwargs):
    provider = _provider(config, kwargs)
    endpoint = kwargs.get("model")
    kwargs = _strip_provider(kwargs)
    if provider == "hunyuan3d":
        return hunyuan_rig(target_path, config, http=http, metadata_dir=metadata_dir, **_select(kwargs, {"model_url", "file_type", "motion_type", "target_formats", "poll_interval", "timeout_seconds"}))
    if provider == "meshy":
        return meshy_rig(target_path, config, http=http, metadata_dir=metadata_dir, **_select(kwargs, {"model_url", "input_task_id", "height_meters"}))
    if provider == "fal":
        fal_opts = dict(kwargs.get("provider_options") or {})
        for extra_key in ("bone_template", "rig_type", "creature", "include_fingers", "skeleton_template", "animation_presets"):
            if kwargs.get(extra_key) is not None and extra_key not in fal_opts:
                fal_opts[extra_key] = kwargs[extra_key]
        return falai.rig_model(
            target_path,
            config,
            http=http,
            endpoint=endpoint,
            metadata_dir=metadata_dir,
            provider_options=fal_opts or None,
            **_select(kwargs, {"model_url", "image_file", "poll_interval", "timeout_seconds", "action_id"}),
        )
    if provider == "tripo":
        return tripo3d.rig_model(
            target_path,
            config,
            http=http,
            model=endpoint,
            metadata_dir=metadata_dir,
            **_select(kwargs, {"model_url", "image_file", "input_task_id", "provider_options", "poll_interval", "timeout_seconds"}),
        )
    raise ValueError(f"Unsupported 3D provider: {provider}")


def animate(target_path, config, http=None, metadata_dir=None, **kwargs):
    provider = _provider(config, kwargs)
    endpoint = kwargs.get("model")
    kwargs = _strip_provider(kwargs)
    if provider == "hunyuan3d":
        return hunyuan_animate(
            target_path,
            config,
            http=http,
            metadata_dir=metadata_dir,
            **_select(
                kwargs,
                {
                    "prompt",
                    "animation_prompt",
                    "duration",
                    "enable_mesh",
                    "enable_rewrite",
                    "enable_duration_est",
                    "retarget_file",
                    "model_url",
                    "file_type",
                    "target_formats",
                    "poll_interval",
                    "timeout_seconds",
                    "model",
                    "motion_model",
                },
            ),
        )
    if provider == "meshy":
        return meshy_animate(target_path, config, http=http, metadata_dir=metadata_dir, **_select(kwargs, {"rig_task_id", "action_id", "fps"}))
    if provider == "fal":
        return falai.rig_model(
            target_path,
            config,
            http=http,
            endpoint=endpoint or "meshy/rigging/multi-animation",
            prompt=kwargs.get("prompt"),
            animate=True,
            metadata_dir=metadata_dir,
            **_select(kwargs, {"model_url", "image_file", "provider_options", "poll_interval", "timeout_seconds", "action_id"}),
        )
    if provider == "tripo":
        return tripo3d.retarget_animation(
            target_path,
            config,
            http=http,
            model=endpoint,
            prompt=kwargs.get("prompt"),
            metadata_dir=metadata_dir,
            **_select(kwargs, {"rig_task_id", "input_task_id", "model_url", "animation", "provider_options", "poll_interval", "timeout_seconds"}),
        )
    raise ValueError(f"Unsupported 3D provider: {provider}")


def convert(target_path, config, http=None, metadata_dir=None, **kwargs):
    provider = _provider(config, kwargs)
    endpoint = kwargs.get("model")
    kwargs = _strip_provider(kwargs)
    if provider == "hunyuan3d":
        return hunyuan_convert(target_path, config, http=http, metadata_dir=metadata_dir, **_select(kwargs, {"model_url", "target_formats"}))
    if provider == "meshy":
        return meshy_convert(target_path, config, http=http, metadata_dir=metadata_dir, **_select(kwargs, {"model_url", "input_task_id", "target_formats"}))
    if provider == "fal":
        return falai.remesh(
            target_path,
            config,
            http=http,
            endpoint=endpoint,
            metadata_dir=metadata_dir,
            **_select(kwargs, {"model_url", "image_file", "provider_options", "poll_interval", "timeout_seconds"}),
        )
    if provider == "tripo":
        return tripo3d.convert_model(
            target_path,
            config,
            http=http,
            model=endpoint,
            metadata_dir=metadata_dir,
            **_select(kwargs, {"model_url", "image_file", "input_task_id", "target_formats", "provider_options", "poll_interval", "timeout_seconds"}),
        )
    raise ValueError(f"Unsupported 3D provider: {provider}")


def plan_3d(kind, item, config):
    options = item.get("provider_options") or {}
    provider = _provider(config, options)
    if provider == "hunyuan3d":
        api = config["hunyuan3d"]
        model = _hunyuan_plan_model(kind, options, api)
        formats = options.get("target_formats") or (["fbx"] if kind == "animation" else api.get("target_formats", ["glb", "fbx"]))
        protocol_kind = "pro" if kind == "model-3d" else kind
        return {
            "provider": "hunyuan3d",
            "model": model,
            "protocol": f"hunyuan3d-{protocol_kind}",
            "target_formats": formats,
            **({"prompt": item["prompt"]} if item.get("prompt") else {}),
        }
    if provider == "meshy":
        api = config["meshy"]
        return {
            "provider": "meshy",
            "model": options.get("ai_model") or api.get("ai_model", "latest"),
            "protocol": "meshy-text-to-3d" if kind == "model-3d" else f"meshy-{kind}",
            "target_formats": options.get("target_formats") or api.get("target_formats", ["fbx", "glb"]),
            **({"prompt": item["prompt"]} if item.get("prompt") else {}),
        }
    if provider == "fal":
        model = options.get("model") or options.get("endpoint") or falai.DEFAULT_3D_ENDPOINT
        if kind in {"rig", "animation", "convert"} or options.get("kind") in {"rig", "animate", "convert"}:
            protocol = f"fal-{kind}"
        elif "text-to-3d" in model or options.get("kind") == "text_to_3d":
            protocol = "fal-text-to-3d"
        else:
            protocol = "fal-image-to-3d"
        return {
            "provider": "fal",
            "model": model,
            "protocol": protocol,
            **({"prompt": item["prompt"]} if item.get("prompt") else {}),
        }
    if provider == "tripo":
        if kind in {"rig", "animation", "convert"} or options.get("kind") in {"rig", "animate", "convert"}:
            protocol = f"tripo-{kind}"
        else:
            has_image = bool(options.get("image_url") or options.get("image_file"))
            protocol = "tripo-text-to-3d" if (item.get("prompt") and not has_image) else "tripo-image-to-3d"
        return {
            "provider": "tripo",
            "model": options.get("model") or config.get("tripo", {}).get("model", "v3.1-20260211"),
            "protocol": protocol,
            **({"prompt": item["prompt"]} if item.get("prompt") else {}),
        }
    return {"provider": provider, "model": "unknown", "protocol": kind}


def _hunyuan_plan_model(kind, options, api):
    if kind == "model-3d":
        return f"{options.get('generation_mode') or api.get('generation_mode', 'pro')}-{options.get('model') or api.get('model', '3.1')}"
    if kind == "animation":
        return options.get("motion_model") or options.get("model") or "HY-Motion-1.0"
    if kind == "rig":
        return "auto-rigging"
    if kind == "convert":
        return "convert"
    return api.get("model", "3.1")


def _provider(config, values):
    options = values.get("provider_options") if isinstance(values.get("provider_options"), dict) else {}
    explicit = values.get("provider") or options.get("provider")
    if explicit:
        return explicit.lower()
    model = str(values.get("model") or options.get("model") or values.get("endpoint") or options.get("endpoint") or "").lower()
    if model.startswith(("fal-ai/", "meshy/", "hunyuan-3d/", "tripo3d/", "hitem3d/", "hyper3d/")):
        return "fal"
    return (config.get("three_d", {}).get("provider") or "meshy").lower()


def _strip_provider(kwargs):
    cleaned = dict(kwargs)
    cleaned.pop("provider", None)
    if isinstance(cleaned.get("provider_options"), dict):
        options = dict(cleaned["provider_options"])
        options.pop("provider", None)
        cleaned["provider_options"] = options
    return cleaned


def _select(values, keys):
    return {key: value for key, value in values.items() if key in keys and value is not None}
