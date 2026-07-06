import base64
from math import gcd
from pathlib import Path

from .http_client import HttpClient
from .metadata import write_metadata

# Aspect ratios Nano Banana (Gemini image) can emit. Anything outside this set
# is generated with the OpenAI Images fallback model so exact pixels are kept.
NANO_BANANA_RATIOS = {
    "1:1",
    "2:3",
    "3:2",
    "3:4",
    "4:3",
    "4:5",
    "5:4",
    "9:16",
    "16:9",
    "21:9",
}
OPENAI_FALLBACK_MODEL = "gpt-image-2"


def plan_image_generation(prompt, target_path, config, **kwargs):
    api = config["apiyi"]
    target = Path(target_path)
    options = dict(kwargs.get("provider_options") or {})
    requested_model = kwargs.get("model") or options.get("model") or api.get("image_model", "gemini-3-pro-image-preview")
    size = kwargs.get("size") or options.get("size")
    output_format = (
        kwargs.get("output_format")
        or options.get("output_format")
        or target.suffix.lstrip(".")
        or "png"
    )
    plan = {
        "provider": "apiyi",
        "requested_model": requested_model,
        "model": requested_model,
        "prompt": prompt,
        "size": size or ("1024x1024" if not _is_gemini_model(requested_model) else None),
        "output_format": output_format,
        "protocol": "openai-images",
    }
    if _is_gemini_model(requested_model):
        aspect_ratio = options.get("aspect_ratio") or _aspect_ratio_from_size(size)
        plan["aspect_ratio"] = aspect_ratio
        plan["image_size"] = options.get("image_size") or _image_size_label(size)
        plan["protocol"] = "gemini"
        if aspect_ratio and aspect_ratio not in NANO_BANANA_RATIOS:
            plan["model"] = options.get("fallback_model") or OPENAI_FALLBACK_MODEL
            plan["protocol"] = "openai-images"
            plan["fallback_reason"] = f"aspect ratio {aspect_ratio} not supported by Nano Banana"
            plan["size"] = size or "1024x1024"
    return plan


def generate_image(prompt, target_path, config, http=None, metadata_dir=None, **kwargs):
    api = config["apiyi"]
    if not api.get("api_key"):
        raise RuntimeError("Missing apiyi.api_key in config")
    target = Path(target_path)
    options = dict(kwargs.get("provider_options") or {})
    plan = plan_image_generation(prompt, target, config, **kwargs)
    model = plan["model"]
    client = http or HttpClient()

    if plan["protocol"] == "gemini":
        aspect_ratio = plan.get("aspect_ratio")
        content, request_id = _generate_gemini(client, api, model, prompt, target, options, kwargs, aspect_ratio)
    else:
        content, request_id = _generate_openai(client, api, model, prompt, target, options, kwargs)

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return write_metadata(
        {
            "provider": "apiyi",
            "model": model,
            "prompt": prompt,
            "request_id": request_id,
            "output_paths": [str(target)],
        },
        metadata_dir or target.parent,
    )


def _is_gemini_model(model):
    return str(model).lower().startswith("gemini")


def _generate_openai(client, api, model, prompt, target, options, kwargs):
    payload = {
        "model": model,
        "prompt": prompt,
        "size": kwargs.get("size") or options.get("size") or "1024x1024",
        "output_format": kwargs.get("output_format")
        or options.get("output_format")
        or target.suffix.lstrip(".")
        or "png",
        "n": 1,
    }
    quality = kwargs.get("quality") or options.get("quality")
    if quality:
        payload["quality"] = quality
    data, headers = client.request_json(
        "POST",
        api["base_url"].rstrip("/") + "/v1/images/generations",
        headers={"Authorization": f"Bearer {api['api_key']}"},
        payload=payload,
        timeout=options.get("timeout", 600),
    )
    return _extract_openai_image_bytes(data, client), _request_id(headers)


def _generate_gemini(client, api, model, prompt, target, options, kwargs, aspect_ratio):
    size = kwargs.get("size") or options.get("size")
    image_config = {}
    if aspect_ratio:
        image_config["aspectRatio"] = aspect_ratio
    image_size = options.get("image_size") or _image_size_label(size)
    if image_size:
        image_config["imageSize"] = image_size
    generation_config = {"responseModalities": ["TEXT", "IMAGE"]}
    if image_config:
        generation_config["imageConfig"] = image_config
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": generation_config,
    }
    data, headers = client.request_json(
        "POST",
        api["base_url"].rstrip("/") + f"/v1beta/models/{model}:generateContent",
        headers={"Authorization": f"Bearer {api['api_key']}"},
        payload=payload,
        timeout=options.get("timeout", 600),
    )
    return _extract_gemini_image_bytes(data), _request_id(headers)


def _extract_openai_image_bytes(data, client):
    item = (data.get("data") or [{}])[0]
    if item.get("b64_json"):
        value = item["b64_json"].split(",", 1)[-1]
        return base64.b64decode(value)
    if item.get("url"):
        return client.download(item["url"], timeout=120)
    raise RuntimeError("APIYI response did not contain b64_json or url")


def _extract_gemini_image_bytes(data):
    candidates = data.get("candidates") or []
    for candidate in candidates:
        parts = (candidate.get("content") or {}).get("parts") or []
        for part in parts:
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                return base64.b64decode(inline["data"].split(",", 1)[-1])
    finish = candidates[0].get("finishReason") if candidates else None
    raise RuntimeError(f"Gemini response had no inline image data (finishReason={finish})")


def _aspect_ratio_from_size(size):
    dims = _parse_size(size)
    if not dims:
        return None
    width, height = dims
    divisor = gcd(width, height) or 1
    return f"{width // divisor}:{height // divisor}"


def _image_size_label(size):
    # Nano Banana default tops out at 2K; request 4K explicitly via
    # provider_options.image_size when a specific asset truly needs it.
    dims = _parse_size(size)
    if not dims:
        return "2K"
    return "1K" if max(dims) <= 1024 else "2K"


def _parse_size(size):
    text = str(size or "").lower()
    if "x" not in text:
        return None
    try:
        width, height = (int(part) for part in text.split("x", 1))
    except ValueError:
        return None
    if width <= 0 or height <= 0:
        return None
    return width, height


def _request_id(headers):
    return headers.get("x-request-id") or headers.get("X-Request-Id")
