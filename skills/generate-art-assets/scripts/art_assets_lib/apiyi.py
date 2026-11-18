import base64
import json
import re
import time
import urllib.error
from pathlib import Path

from .apiyi_models import (
    DEFAULT_ASPECT_RATIO,
    DEFAULT_IMAGE_MODEL,
    FALLBACK_IMAGE_MODEL,
    NANO_BANANA_RATIOS,
    RATIO_PIXELS,
    aspect_ratio_from_size,
    canonical_size,
    gpt_image_fallbacks,
    image_size_label,
    is_gemini_model,
    is_gpt_image_model,
    is_ratio_token,
    model_def,
    parse_size,
    pick_quality,
    preset_sizes,
    ratio_prefix,
    resolve_gpt_image_id,
    validate_custom_size,
)
from .http_client import HttpClient
from .metadata import write_metadata

_UPSTREAM_UNAVAILABLE = re.compile(r"unavailable|choose another model|try again later|饱和", re.IGNORECASE)


class ApiyiRequestError(RuntimeError):
    def __init__(self, status, message):
        self.status = status
        self.detail = message
        super().__init__(format_ai_http_error(status, message))


class _NoGeminiImage(Exception):
    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


def format_ai_http_error(status, message):
    if is_upstream_unavailable(status, message):
        return (
            "当前模型上游暂时不可用（HTTP 429）。可稍后重试，或改用 GPT Image 2 VIP / 2.5 All"
            "（同价 $0.03）或官转 Flare / Sunburst。"
        )
    if status == 429 and re.search(r"quality", message or "", re.IGNORECASE):
        return f"画质参数不被该模型接受：{message}"
    if status in {401, 403}:
        return f"API 密钥无效或无权访问该模型（HTTP {status}）"
    return f"AI 接口错误 HTTP {status}: {message}"


def is_upstream_unavailable(status, message):
    return status == 429 and bool(_UPSTREAM_UNAVAILABLE.search(message or ""))


def plan_image_generation(prompt, target_path, config, **kwargs):
    api = config["apiyi"]
    target = Path(target_path)
    options = dict(kwargs.get("provider_options") or {})
    requested_model = kwargs.get("model") or options.get("model") or api.get("image_model") or DEFAULT_IMAGE_MODEL
    output_format = _output_format(kwargs.get("output_format") or options.get("output_format"), target)
    quality = _clean(kwargs.get("quality") or options.get("quality"))
    raw_size = _clean(kwargs.get("size") if kwargs.get("size") is not None else options.get("size"))
    raw_ratio = _clean(kwargs.get("aspect_ratio") or options.get("aspect_ratio"))
    spec = _size_spec(raw_size, raw_ratio, api)
    plan = {
        "provider": "apiyi",
        "requested_model": requested_model,
        "model": requested_model,
        "prompt": prompt,
        "size": None,
        "output_format": None,
        "protocol": "openai-images",
        "aspect_ratio": spec.get("ratio"),
        "_inputs": {"prompt": prompt, "target_path": str(target_path), "kwargs": dict(kwargs)},
    }
    if is_gemini_model(requested_model) and kwargs.get("_allow_ratio_fallback", True):
        if spec.get("ratio") and spec["ratio"] not in NANO_BANANA_RATIOS and spec["kind"] != "auto":
            return _plan_ratio_fallback(prompt, target_path, config, requested_model, spec, quality, output_format, options, kwargs)
    if is_gemini_model(requested_model):
        return _finish_gemini_plan(plan, requested_model, spec, options)
    if is_gpt_image_model(requested_model):
        return _finish_gpt_plan(plan, requested_model, spec, quality, output_format, options)
    plan["generic"] = True
    plan["model"] = requested_model
    plan["size"] = raw_size or "1024x1024"
    plan["aspect_ratio"] = raw_ratio
    plan["output_format"] = output_format
    if quality and quality != "auto":
        plan["quality"] = quality
    plan["timeout"] = options.get("timeout", 600)
    return plan


def generate_image(prompt, target_path, config, http=None, metadata_dir=None, **kwargs):
    api = config["apiyi"]
    if not api.get("api_key"):
        raise RuntimeError("Missing apiyi.api_key in config")
    target = Path(target_path)
    plan = plan_image_generation(prompt, target, config, **kwargs)
    if plan.get("size_error"):
        raise RuntimeError(plan["size_error"])
    client = http or HttpClient()
    if plan["protocol"] == "gemini":
        content, request_id, used_model = _generate_gemini(client, api, plan)
    else:
        content, request_id, used_model = _generate_openai(client, api, plan, config)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return write_metadata(
        {
            "provider": "apiyi",
            "model": used_model,
            "prompt": prompt,
            "request_id": request_id,
            "output_paths": [str(target)],
        },
        metadata_dir or target.parent,
    )


def _plan_ratio_fallback(prompt, target_path, config, requested_model, spec, quality, output_format, options, kwargs):
    fallback = options.get("fallback_model") or FALLBACK_IMAGE_MODEL
    forwarded = {
        key: value
        for key, value in options.items()
        if key not in {"model", "size", "aspect_ratio", "image_size", "fallback_model"}
    }
    inner_kwargs = {
        "model": fallback,
        "quality": quality,
        "output_format": output_format,
        "provider_options": forwarded,
        "_allow_ratio_fallback": False,
    }
    if spec.get("pixels"):
        inner_kwargs["size"] = spec["pixels"]
    elif spec.get("ratio"):
        inner_kwargs["aspect_ratio"] = spec["ratio"]
    if "timeout" in kwargs:
        inner_kwargs["timeout"] = kwargs["timeout"]
    if "timeout" in options:
        inner_kwargs["timeout"] = options["timeout"]
    planned = plan_image_generation(prompt, target_path, config, **inner_kwargs)
    planned["requested_model"] = requested_model
    planned["fallback_reason"] = f"aspect ratio {spec.get('ratio')} not supported by Nano Banana"
    return planned


def _finish_gemini_plan(plan, requested_model, spec, options):
    defn = model_def(requested_model)
    aspect = None if spec["kind"] == "auto" else spec.get("ratio")
    plan["protocol"] = "gemini"
    plan["model"] = requested_model
    plan["channel"] = None
    plan["aspect_ratio"] = aspect
    plan["timeout"] = options.get("timeout", defn["timeout_ms"] / 1000)
    if defn.get("supports_image_size"):
        plan["image_size"] = options.get("image_size") or image_size_label(spec.get("pixels"))
    return plan


def _finish_gpt_plan(plan, requested_model, spec, quality, output_format, options):
    wire = resolve_gpt_image_id(requested_model)
    defn = model_def(wire)
    size, size_error, size_warning = _channel_size(defn, spec)
    picked, quality_warning = pick_quality(defn, quality)
    plan["model"] = wire
    plan["channel"] = defn["channel"]
    plan["prompt"] = _prompt_for_channel(plan["prompt"], defn, spec)
    plan["size"] = size
    plan["aspect_ratio"] = spec.get("ratio")
    plan["size_error"] = size_error
    plan["size_warning"] = size_warning
    plan["quality_warning"] = quality_warning
    plan["timeout"] = options.get("timeout", defn["timeout_ms"] / 1000)
    if picked:
        plan["quality"] = picked
    if defn.get("supports_output_format"):
        plan["output_format"] = output_format
    if defn["channel"] in {"chatgpt-reverse", "firefly-reverse"}:
        plan["response_format"] = "b64_json"
    return plan


def _channel_size(defn, spec):
    channel = defn["channel"]
    if channel == "chatgpt-reverse" or spec["kind"] == "auto":
        return None, None, None
    pixels = spec.get("pixels")
    if channel == "firefly-reverse":
        if pixels and pixels in preset_sizes(defn):
            return pixels, None, None
        shown = pixels or spec.get("ratio") or "auto"
        return None, None, f"尺寸 {shown} 不在 {defn['id']} 的 30 档内，已忽略"
    if not pixels:
        return None, f"不支持的画面比例：{spec.get('ratio')}", None
    if pixels in preset_sizes(defn):
        return pixels, None, None
    if not defn.get("allow_custom_size"):
        return None, None, f"尺寸 {pixels} 不在 {defn['id']} 预设内，已忽略"
    parsed = parse_size(pixels)
    if not parsed:
        return None, f"输出尺寸格式无效：{pixels}", None
    error = validate_custom_size(*parsed)
    if error:
        return None, f"输出尺寸不合法：{error}", None
    return pixels, None, None


def _prompt_for_channel(prompt, defn, spec):
    if defn["channel"] != "chatgpt-reverse" or spec["kind"] == "auto" or not spec.get("ratio"):
        return prompt
    prefix = ratio_prefix(spec["ratio"])
    if not prefix:
        return prompt
    return f"{prefix}，{prompt}"


def _size_spec(raw_size, raw_ratio, api):
    if raw_size and raw_size.lower() == "auto":
        return {"kind": "auto", "pixels": None, "ratio": None}
    pixels = canonical_size(raw_size) if raw_size else None
    if pixels:
        return {"kind": "pixels", "pixels": pixels, "ratio": aspect_ratio_from_size(pixels)}
    if raw_ratio:
        ratio = raw_ratio
    elif raw_size and is_ratio_token(raw_size):
        ratio = raw_size
    else:
        ratio = _clean(api.get("aspect_ratio")) or DEFAULT_ASPECT_RATIO
    return {"kind": "ratio", "pixels": RATIO_PIXELS.get(ratio), "ratio": ratio}


def _generate_openai(client, api, plan, config):
    if plan.get("generic"):
        candidates = [plan["model"]]
    else:
        candidates = _unique([plan["model"], *gpt_image_fallbacks(plan["model"])])
    last_error = None
    for model_id in candidates:
        current = plan if model_id == plan["model"] else _replan(plan, model_id, config)
        if current.get("size_error"):
            raise RuntimeError(current["size_error"])
        started = time.monotonic()
        try:
            data, headers = _post_json(
                client,
                api["base_url"].rstrip("/") + "/v1/images/generations",
                {"Authorization": f"Bearer {api['api_key']}"},
                _payload(current),
                current.get("timeout", 600),
            )
            return _extract_openai_image_bytes(data, client), _request_id(headers), model_id
        except ApiyiRequestError as exc:
            last_error = exc
            upstream = is_upstream_unavailable(exc.status, exc.detail)
            instant = (time.monotonic() - started) < 4
            if not upstream or not instant or model_id == candidates[-1]:
                raise
    raise last_error or RuntimeError("AI 接口未返回图片")


def _replan(plan, model_id, config):
    inputs = plan["_inputs"]
    kwargs = dict(inputs["kwargs"])
    kwargs["model"] = model_id
    kwargs["_allow_ratio_fallback"] = False
    return plan_image_generation(inputs["prompt"], inputs["target_path"], config, **kwargs)


def _generate_gemini(client, api, plan):
    image_config = {}
    if plan.get("aspect_ratio"):
        image_config["aspectRatio"] = plan["aspect_ratio"]
    if plan.get("image_size"):
        image_config["imageSize"] = plan["image_size"]
    generation_config = {"responseModalities": ["IMAGE"]}
    if image_config:
        generation_config["imageConfig"] = image_config
    payload = {
        "contents": [{"role": "user", "parts": [{"text": plan["prompt"]}]}],
        "generationConfig": generation_config,
    }
    url = api["base_url"].rstrip("/") + f"/v1beta/models/{plan['model']}:generateContent"
    headers = {
        "Authorization": f"Bearer {api['api_key']}",
        "x-goog-api-key": api["api_key"],
    }
    last_reason = "未返回图片"
    for _attempt in range(2):
        data, response_headers = _post_json(client, url, headers, payload, plan.get("timeout", 600))
        try:
            return _extract_gemini_image_bytes(data), _request_id(response_headers), plan["model"]
        except _NoGeminiImage as exc:
            last_reason = exc.reason
            if last_reason not in {"IMAGE_SAFETY", "SAFETY"}:
                break
    raise RuntimeError(f"AI 未生成图片：{last_reason}")


def _payload(plan):
    payload = {"model": plan["model"], "prompt": plan["prompt"]}
    if plan.get("size"):
        payload["size"] = plan["size"]
    if plan.get("quality"):
        payload["quality"] = plan["quality"]
    if plan.get("output_format"):
        payload["output_format"] = plan["output_format"]
    if plan.get("response_format"):
        payload["response_format"] = plan["response_format"]
    return payload


def _post_json(client, url, headers, payload, timeout):
    try:
        return client.request_json("POST", url, headers=headers, payload=payload, timeout=timeout)
    except ApiyiRequestError:
        raise
    except urllib.error.HTTPError as exc:
        raise ApiyiRequestError(exc.code, _error_message(exc)) from exc


def _error_message(exc):
    raw = exc.read().decode("utf-8", errors="replace")
    try:
        body = json.loads(raw)
    except json.JSONDecodeError:
        return (raw[:300] or getattr(exc, "reason", "") or "")
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])
        if body.get("message"):
            return str(body["message"])
    return raw[:300] or getattr(exc, "reason", "") or ""


def _extract_openai_image_bytes(data, client):
    item = (data.get("data") or [{}])[0]
    if item.get("b64_json"):
        value = item["b64_json"].split(",", 1)[-1]
        return _b64decode(value)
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
    block = (data.get("promptFeedback") or {}).get("blockReason")
    raise _NoGeminiImage(finish or block or "未返回图片")


def _b64decode(value):
    return base64.b64decode(value)


def _output_format(value, target):
    text = _clean(value) or target.suffix.lstrip(".") or "png"
    if text.lower() == "jpg":
        return "jpeg"
    return text


def _clean(value):
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _unique(items):
    result = []
    for item in items:
        if item not in result:
            result.append(item)
    return result


def _request_id(headers):
    return headers.get("x-request-id") or headers.get("X-Request-Id")
