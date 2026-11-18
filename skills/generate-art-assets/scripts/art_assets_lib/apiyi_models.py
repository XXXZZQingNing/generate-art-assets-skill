"""APIYI image model catalog.

Field rules follow the photobooth client: official GPT Image (including 2.5 Flare),
legacy gpt-image-1, ChatGPT-reverse ``-all``, and Firefly-reverse ``-vip``.
"""

import re
from math import gcd

DEFAULT_IMAGE_MODEL = "gpt-image-2.5-flare"
DEFAULT_ASPECT_RATIO = "3:4"
FALLBACK_IMAGE_MODEL = "gpt-image-2.5-flare"

QUALITY_V2 = ("auto", "low", "medium", "high")
QUALITY_V25 = ("auto", "low", "medium", "high", "xhigh", "max")

# 2K pixels shared by official custom sizes and the VIP 30-size list.
RATIO_PIXELS = {
    "1:1": "2048x2048",
    "2:3": "1360x2048",
    "3:2": "2048x1360",
    "3:4": "1536x2048",
    "4:3": "2048x1536",
    "4:5": "1632x2048",
    "5:4": "2048x1632",
    "9:16": "1152x2048",
    "16:9": "2048x1152",
    "21:9": "2048x864",
}

# Prompt prefixes for ``-all`` models. Empty means "follow the input image".
RATIO_PREFIX = {
    "16:9": "横版 16:9",
    "9:16": "竖屏 9:16",
    "4:3": "4:3",
    "3:4": "3:4",
    "3:2": "3:2 尺寸",
    "2:3": "2:3 尺寸",
    "2:5": "2:5 竖屏",
    "5:2": "5:2 横屏",
    "1:1": "1:1",
    "4:5": "4:5",
    "5:4": "5:4",
    "21:9": "21:9",
}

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

OFFICIAL_SIZES = (
    "auto",
    "1024x1024",
    "1536x1024",
    "1024x1536",
    "2048x2048",
    "2048x1152",
    "3840x2160",
    "2160x3840",
)

LEGACY_SIZES = (
    "auto",
    "1024x1024",
    "1024x1536",
    "1536x1024",
)

VIP_SIZES = (
    "auto",
    "1280x1280",
    "848x1280",
    "1280x848",
    "960x1280",
    "1280x960",
    "1024x1280",
    "1280x1024",
    "720x1280",
    "1280x720",
    "1280x544",
    "2048x2048",
    "1360x2048",
    "2048x1360",
    "1536x2048",
    "2048x1536",
    "1632x2048",
    "2048x1632",
    "1152x2048",
    "2048x1152",
    "2048x864",
    "2880x2880",
    "2336x3520",
    "3520x2336",
    "2480x3312",
    "3312x2480",
    "2560x3216",
    "3216x2560",
    "2160x3840",
    "3840x2160",
    "3840x1632",
)

GPT_IMAGE_ALIASES = {
    "gpt-image-2.5-vip": "gpt-image-2.5-sunburst-vip",
}

_RATIO_RE = re.compile(r"^\d+:\d+$")


def resolve_gpt_image_id(model_id):
    return GPT_IMAGE_ALIASES.get(model_id, model_id)


def gpt_image_fallbacks(model_id):
    wire = resolve_gpt_image_id(model_id)
    if wire in {"gpt-image-2.5-sunburst-vip", "gpt-image-2.5-flare-vip"}:
        return ["gpt-image-2-vip"]
    return []


def infer_gpt_image_channel(model_id):
    if model_id.endswith("-all"):
        return "chatgpt-reverse"
    if model_id.endswith("-vip"):
        return "firefly-reverse"
    if model_id == "gpt-image-1" or model_id == "gpt-image-1.5" or model_id.startswith("gpt-image-1"):
        return "legacy"
    return "official"


def parse_size(size):
    match = re.fullmatch(r"(\d+)x(\d+)", str(size or "").strip(), flags=re.IGNORECASE)
    if not match:
        return None
    width, height = int(match.group(1)), int(match.group(2))
    if width < 1 or height < 1:
        return None
    return width, height


def canonical_size(size):
    parsed = parse_size(size)
    if not parsed:
        return None
    return f"{parsed[0]}x{parsed[1]}"


def aspect_ratio_from_size(size):
    parsed = parse_size(size)
    if not parsed:
        return None
    width, height = parsed
    divisor = gcd(width, height) or 1
    return f"{width // divisor}:{height // divisor}"


def is_ratio_token(value):
    return bool(_RATIO_RE.fullmatch(str(value or "").strip()))


def validate_custom_size(width, height):
    if not isinstance(width, int) or not isinstance(height, int) or width < 1 or height < 1:
        return "宽高必须是正整数"
    if width % 16 != 0 or height % 16 != 0:
        return "两边都必须是 16 的倍数"
    if max(width, height) > 3840:
        return "最大边不能超过 3840"
    if max(width, height) / min(width, height) > 3:
        return "长短边比例不能超过 3:1"
    pixels = width * height
    if pixels < 655_360:
        return "总像素不能低于约 0.65MP（655,360）"
    if pixels > 8_294_400:
        return "总像素不能超过约 8.3MP（8,294,400）"
    return None


def _official(model_id, quality):
    return {
        "id": model_id,
        "family": "gpt-image",
        "channel": "official",
        "size_options": OFFICIAL_SIZES,
        "allow_custom_size": True,
        "quality_options": quality,
        "supports_output_format": True,
        "timeout_ms": 600_000,
    }


def _reverse_all(model_id):
    return {
        "id": model_id,
        "family": "gpt-image",
        "channel": "chatgpt-reverse",
        "size_options": (),
        "allow_custom_size": False,
        "quality_options": (),
        "supports_output_format": False,
        "timeout_ms": 300_000,
    }


def _reverse_vip(model_id, quality):
    return {
        "id": model_id,
        "family": "gpt-image",
        "channel": "firefly-reverse",
        "size_options": VIP_SIZES,
        "allow_custom_size": False,
        "quality_options": quality,
        "supports_output_format": False,
        "timeout_ms": 360_000,
    }


def _legacy(model_id):
    return {
        "id": model_id,
        "family": "gpt-image",
        "channel": "legacy",
        "size_options": LEGACY_SIZES,
        "allow_custom_size": False,
        "quality_options": QUALITY_V2,
        "supports_output_format": True,
        "timeout_ms": 300_000,
    }


def _gemini(model_id, supports_image_size, timeout_ms):
    return {
        "id": model_id,
        "family": "gemini",
        "channel": None,
        "supports_image_size": supports_image_size,
        "timeout_ms": timeout_ms,
    }


_MODELS = {
    item["id"]: item
    for item in (
        _official("gpt-image-2.5-flare", QUALITY_V25),
        _official("gpt-image-2.5-sunburst", QUALITY_V25),
        _official("gpt-image-2.5-flare-2026-09-08", QUALITY_V25),
        _official("gpt-image-2.5-sunburst-2026-09-08", QUALITY_V25),
        _official("gpt-image-2", QUALITY_V2),
        _official("gpt-image-2-2026-04-21", QUALITY_V2),
        _reverse_all("gpt-image-2.5-all"),
        _reverse_all("gpt-image-2-all"),
        _reverse_vip("gpt-image-2.5-sunburst-vip", QUALITY_V25),
        _reverse_vip("gpt-image-2.5-flare-vip", QUALITY_V25),
        _reverse_vip("gpt-image-2-vip", QUALITY_V2),
        _legacy("gpt-image-1.5"),
        _legacy("gpt-image-1"),
        _legacy("gpt-image-1-mini"),
        _gemini("gemini-3-pro-image-preview", True, 600_000),
        _gemini("gemini-3.1-flash-image-preview", True, 600_000),
        _gemini("gemini-3.1-flash-lite-image", False, 300_000),
        _gemini("gemini-2.5-flash-image", False, 300_000),
    )
}


def is_gemini_model(model_id):
    text = str(model_id or "").lower()
    return text.startswith("gemini") or "banana" in text


def is_gpt_image_model(model_id):
    return str(model_id or "").lower().startswith("gpt-image")


def model_def(model_id):
    found = _MODELS.get(model_id)
    if found:
        return found
    if is_gemini_model(model_id):
        return _gemini(model_id, True, 360_000)
    channel = infer_gpt_image_channel(model_id)
    quality = QUALITY_V25 if "2.5" in model_id else QUALITY_V2
    if channel == "chatgpt-reverse":
        return _reverse_all(model_id)
    if channel == "firefly-reverse":
        defined = _reverse_vip(model_id, quality)
        defined["timeout_ms"] = 300_000
        return defined
    if channel == "legacy":
        return _legacy(model_id)
    return _official(model_id, quality)


def pick_quality(defn, quality):
    options = tuple(defn.get("quality_options") or ())
    if not quality or quality == "auto" or not options:
        return None, None
    if quality in options:
        return quality, None
    fallback = next((item for item in reversed(options) if item != "auto"), None)
    if not fallback:
        return None, None
    return fallback, f"质量 {quality} 不被 {defn['id']} 支持，已降到 {fallback}"


def preset_sizes(defn):
    return {value for value in defn.get("size_options") or () if value != "auto"}


def ratio_prefix(ratio):
    if not ratio:
        return ""
    return RATIO_PREFIX.get(ratio, ratio)


def image_size_label(size):
    parsed = parse_size(size) if size else None
    if not parsed:
        return "2K"
    return "1K" if max(parsed) <= 1024 else "2K"
