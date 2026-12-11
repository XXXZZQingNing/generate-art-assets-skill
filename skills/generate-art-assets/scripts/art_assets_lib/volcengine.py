"""Volcengine Ark (火山引擎) image generation and layer decomposition with doubao-seedream models.

Bearer auth against ``{base}/api/v3/images/generations``.
Supports Seedream 4.0 / 4.5 / 5.0 Lite / 5.0 Pro / 5.0 Flash / 5.5, including:
- Text-to-image, single-image edit, and multi-reference image generation (up to 10 refs on 5.5)
- Native RGBA transparent background output (``background="transparent"``, ``output_format="png"``)
- Multi-round consistent editing (``background="opaque"`` recommended)
- Layer decomposition (1 base image + up to 99 transparent PNG layers on 5.5)
- Rich-text OCR extraction on regular text layers (``text_recognition=True`` on 5.5)
"""

import base64
import html
import json
import re
from pathlib import Path

from .http_client import HttpClient
from .metadata import write_metadata
from . import provider_http as ph


SEEDREAM_55_MODEL = "doubao-seedream-5-5-261028"
DEFAULT_LAYER_PROMPT = "将图片中的元素拆分成独立图层"

_MODEL_ALIASES = {
    "doubao-seedream-4.0": "doubao-seedream-4-0-250828",
    "doubao-seedream-4-0": "doubao-seedream-4-0-250828",
    "seedream-4.0": "doubao-seedream-4-0-250828",
    "doubao-seedream-4.5": "doubao-seedream-4-5-251128",
    "doubao-seedream-4-5": "doubao-seedream-4-5-251128",
    "seedream-4.5": "doubao-seedream-4-5-251128",
    "doubao-seedream-5.0-lite": "doubao-seedream-5-0-lite-260128",
    "doubao-seedream-5-0-lite": "doubao-seedream-5-0-lite-260128",
    "doubao-seedream-5-0-260128": "doubao-seedream-5-0-lite-260128",
    "seedream-5.0-lite": "doubao-seedream-5-0-lite-260128",
    "doubao-seedream-5.0-pro": "doubao-seedream-5-0-pro-260628",
    "doubao-seedream-5-0-pro": "doubao-seedream-5-0-pro-260628",
    "seedream-5.0-pro": "doubao-seedream-5-0-pro-260628",
    "doubao-seedream-5.0-flash": "doubao-seedream-5-0-flash-260915",
    "doubao-seedream-5-0-flash": "doubao-seedream-5-0-flash-260915",
    "seedream-5.0-flash": "doubao-seedream-5-0-flash-260915",
    "doubao-seedream-5.5": SEEDREAM_55_MODEL,
    "doubao-seedream-5-5": SEEDREAM_55_MODEL,
    "seedream-5.5": SEEDREAM_55_MODEL,
}

_SIZE_TIER_MAP = {
    "auto": "auto",
    "1k": "1K",
    "1.5k": "1.5K",
    "2k": "2K",
    "3k": "3K",
    "4k": "4K",
}
_SEEDREAM_55_TIERS = {"1K", "1.5K", "2K"}
_LAYER_SIZE_TIERS = {"auto", "1K", "1.5K", "2K"}
_BACKGROUNDS = {"auto", "transparent", "opaque"}
_LAYER_INPUT_EXTS = {".png", ".jpg", ".jpeg"}
_SEEDREAM_55_MIN_PIXELS = 1280 * 720  # 921,600
_SEEDREAM_55_MAX_PIXELS = 2880 * 2880  # 8,294,400
_WXH_RE = re.compile(r"^(\d+)[xX](\d+)$")


def resolve_model_id(model):
    if not model:
        return model
    text = str(model).strip()
    return _MODEL_ALIASES.get(text.lower(), text)


def is_seedream_55(model, variant=""):
    m = (model or "").lower()
    v = (variant or "").lower()
    return v == "seedream-5.5" or "5-5" in m or "5.5" in m


def _is_endpoint_id(model):
    return (model or "").lower().startswith("ep-")


def _supports_output_format(model, variant=""):
    m = (model or "").lower()
    v = (variant or "").lower()
    return is_seedream_55(m, v) or "5-0" in m or "5.0" in v or _is_endpoint_id(m)


def _supports_background(model, variant=""):
    m = (model or "").lower()
    v = (variant or "").lower()
    if is_seedream_55(m, v) or _is_endpoint_id(m):
        return True
    return ("5-0-pro" in m or "5-0-flash" in m or v in {"seedream-5.0-pro", "seedream-5.0-flash"})


def _supports_layer_decomposition(model, variant=""):
    return _supports_background(model, variant)


def _supports_layer_options(model, variant=""):
    return is_seedream_55(model, variant) or _is_endpoint_id(model)


def _supports_sequential_disabled(model, variant=""):
    m = (model or "").lower()
    v = (variant or "").lower()
    return v in {"seedream-4.0", "seedream-4.5"} or "-4-" in m


def _max_ref_images(model, variant=""):
    m = (model or "").lower()
    v = (variant or "").lower()
    if is_seedream_55(m, v) or "5-0-pro" in m or "5-0-flash" in m or v in {"seedream-5.0-pro", "seedream-5.0-flash"}:
        return 10
    return 14


def _api(config):
    api = config.get("volcengine") or {}
    if not api.get("api_key"):
        raise RuntimeError("Missing volcengine.api_key in config")
    return api


def _root(api):
    base = api.get("base_url", "https://ark.cn-beijing.volces.com").rstrip("/")
    if not base.endswith("/api/v3"):
        base = base + "/api/v3"
    return base


def _normalize_size(value):
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    lowered = text.lower()
    if lowered in _SIZE_TIER_MAP:
        return _SIZE_TIER_MAP[lowered]
    match = _WXH_RE.match(text)
    if match:
        return f"{int(match.group(1))}x{int(match.group(2))}"
    return text


def _normalize_output_format(fmt):
    if fmt is None:
        return None
    text = str(fmt).strip().lower().lstrip(".")
    if not text:
        return None
    if text == "jpg":
        return "jpeg"
    if text not in {"png", "jpeg"}:
        raise ValueError(f"Volcengine output_format must be 'png' or 'jpeg', got: {fmt}")
    return text


def validate_image_size(size, model, variant=""):
    normalized = _normalize_size(size)
    if not normalized:
        return "2K"
    if not is_seedream_55(model, variant):
        return normalized
    if normalized in _SEEDREAM_55_TIERS:
        return normalized
    match = _WXH_RE.match(normalized)
    if not match:
        raise ValueError(
            f"Seedream 5.5 size must be one of {sorted(_SEEDREAM_55_TIERS)} or 'WxH', got: {size}"
        )
    width, height = int(match.group(1)), int(match.group(2))
    if width <= 0 or height <= 0:
        raise ValueError(f"Seedream 5.5 size width and height must be positive, got: {size}")
    total = width * height
    if total < _SEEDREAM_55_MIN_PIXELS or total > _SEEDREAM_55_MAX_PIXELS:
        raise ValueError(
            f"Seedream 5.5 total pixels ({width}x{height}={total}) must be within "
            f"[{_SEEDREAM_55_MIN_PIXELS}, {_SEEDREAM_55_MAX_PIXELS}] (e.g. 1280x720 to 2880x2880 / 3840x2160)"
        )
    ratio = max(width, height) / min(width, height)
    if ratio > 16:
        raise ValueError(f"Seedream 5.5 aspect ratio ({width}:{height}) must be within [1/16, 16]")
    return normalized


def validate_layer_size(size):
    normalized = _normalize_size(size) or "auto"
    if normalized not in _LAYER_SIZE_TIERS:
        raise ValueError(
            f"Layer decomposition size must be one of auto, 1K, 1.5K, 2K (WxH pixels are not supported), got: {size}"
        )
    return normalized


def _as_list(value):
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [item for item in value if item]
    return [value] if value else []


def _collect_input_images(image_url=None, image_file=None, options=None):
    options = options or {}
    urls = []
    seen = set()

    def _add(val):
        if val and val not in seen:
            seen.add(val)
            urls.append(val)

    for raw in _as_list(image_url) + _as_list(options.get("image_url")) + _as_list(options.get("image_urls")):
        _add(str(raw))

    for raw in _as_list(image_file) + _as_list(options.get("image_file")) + _as_list(options.get("image_files")):
        _add(ph.data_uri(raw))

    for raw in _as_list(options.get("images")) + _as_list(options.get("image")):
        text = str(raw)
        if text.startswith(("http://", "https://", "data:")):
            _add(text)
        else:
            _add(ph.data_uri(text))

    return urls


def generate_image(
    prompt,
    target_path,
    config,
    http=None,
    model=None,
    variant=None,
    size=None,
    output_format=None,
    background=None,
    image_url=None,
    image_file=None,
    image_urls=None,
    image_files=None,
    metadata_dir=None,
    provider_options=None,
    timeout_seconds=240,
    **kwargs,
):
    api = _api(config)
    params = api.get("params") or {}
    options = dict(provider_options or {})
    if image_urls:
        options["image_urls"] = _as_list(options.get("image_urls")) + _as_list(image_urls)
    if image_files:
        options["image_files"] = _as_list(options.get("image_files")) + _as_list(image_files)

    model = resolve_model_id(model or options.get("model") or api.get("model"))
    if not model:
        raise RuntimeError("Volcengine requires a model id (e.g. doubao-seedream-5-5-261028)")
    variant = variant or options.get("variant") or ""

    resolved_size = validate_image_size(size or options.get("size") or params.get("size") or "2K", model, variant)
    response_format = str(options.get("response_format") or "b64_json").strip()
    if response_format not in {"b64_json", "url"}:
        raise ValueError(f"Volcengine response_format must be 'b64_json' or 'url', got: {response_format}")

    body = {
        "model": model,
        "prompt": prompt,
        "size": resolved_size,
        "response_format": response_format,
        "watermark": bool(options.get("watermark", params.get("watermark", False))),
    }

    inputs = _collect_input_images(image_url=image_url, image_file=image_file, options=options)
    if inputs:
        limit = _max_ref_images(model, variant)
        if len(inputs) > limit:
            raise ValueError(f"Model {model} accepts at most {limit} reference images, got {len(inputs)}")
        body["image"] = inputs[0] if len(inputs) == 1 else inputs

    bg_raw = background if background is not None else options.get("background")
    bg = str(bg_raw).strip().lower() if bg_raw else None
    if bg:
        if bg not in _BACKGROUNDS:
            raise ValueError(f"Volcengine background must be one of auto, transparent, opaque, got: {bg_raw}")
        if not _supports_background(model, variant):
            raise ValueError(
                f"Model {model} does not support background='{bg}'. Use doubao-seedream-5-5-261028 for native RGBA."
            )

    explicit_fmt = output_format or options.get("output_format")
    default_fmt = params.get("output_format")
    fmt = _normalize_output_format(explicit_fmt or default_fmt) if (explicit_fmt or default_fmt) else None

    if bg == "transparent":
        if explicit_fmt and _normalize_output_format(explicit_fmt) != "png":
            raise ValueError("Volcengine background='transparent' requires output_format='png' (cannot use jpeg)")
        fmt = "png"

    if fmt and _supports_output_format(model, variant):
        body["output_format"] = fmt
    if bg:
        body["background"] = bg
    if _supports_sequential_disabled(model, variant):
        body["sequential_image_generation"] = "disabled"

    client = http or HttpClient()
    data, _ = ph.post_json(client, _root(api) + "/images/generations", _headers(api), body, int(timeout_seconds))
    _check_error(data)
    content, ext = _extract_image(data, client, fmt or "png")
    target = _apply_ext(Path(target_path), ext)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    record = {
        "provider": "volcengine",
        "model": model,
        "prompt": prompt,
        "output_paths": [str(target)],
    }
    if bg:
        record["background"] = bg
    if inputs:
        record["reference_count"] = len(inputs)
    return write_metadata(record, metadata_dir or target.parent)


def decompose_layers(
    target_path,
    config,
    http=None,
    model=None,
    variant=None,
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
    timeout_seconds=360,
    **kwargs,
):
    """Decompose a single image into 1 base image + transparent PNG layers (+ optional rich-text OCR)."""
    api = _api(config)
    params = api.get("params") or {}
    options = dict(provider_options or {})

    model = resolve_model_id(model or options.get("model") or SEEDREAM_55_MODEL)
    variant = variant or options.get("variant") or ""
    if not _supports_layer_decomposition(model, variant):
        raise ValueError(
            f"Model {model} does not support layer_decomposition. Use {SEEDREAM_55_MODEL}, "
            "doubao-seedream-5-0-pro-260628, or doubao-seedream-5-0-flash-260915."
        )

    effective_url = image_url or options.get("image_url")
    effective_file = image_file or options.get("image_file")
    if isinstance(effective_url, (list, tuple)) or isinstance(effective_file, (list, tuple)):
        raise ValueError("Layer decomposition accepts only a single input image")
    if effective_url and effective_file:
        raise ValueError("Layer decomposition accepts only a single input image (provide image_url or image_file, not both)")
    if not effective_url and not effective_file:
        raise ValueError("Layer decomposition requires an input image (image_url or image_file)")

    if effective_file:
        file_path = Path(effective_file)
        if file_path.suffix.lower() not in _LAYER_INPUT_EXTS:
            raise ValueError(
                f"Layer decomposition only supports PNG and JPEG input images, got: {file_path.suffix or file_path.name}"
            )
    input_image = ph.to_input_url(effective_url, effective_file)

    resolved_size = validate_layer_size(size or options.get("size") or "auto")
    fmt = _normalize_output_format(output_format or options.get("output_format") or params.get("output_format") or "png")
    resp_fmt = str(response_format or options.get("response_format") or "url").strip()
    if resp_fmt not in {"url", "b64_json"}:
        raise ValueError(f"Volcengine response_format must be 'url' or 'b64_json', got: {resp_fmt}")

    effective_prompt = (prompt if prompt is not None else options.get("prompt")) or DEFAULT_LAYER_PROMPT

    layer_opts = {}
    raw_max_images = max_images if max_images is not None else options.get("max_images")
    if raw_max_images is not None:
        if not _supports_layer_options(model, variant):
            raise ValueError(f"max_images is only supported on {SEEDREAM_55_MODEL} (got {model})")
        try:
            max_img_int = int(raw_max_images)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"max_images must be an integer in [2, 100], got: {raw_max_images}") from exc
        if max_img_int < 2 or max_img_int > 100:
            raise ValueError(f"max_images must be within [2, 100], got: {max_img_int}")
        layer_opts["max_images"] = max_img_int

    raw_ocr = text_recognition if text_recognition is not None else options.get("text_recognition")
    if raw_ocr is not None:
        ocr_bool = bool(raw_ocr)
        if ocr_bool and not _supports_layer_options(model, variant):
            raise ValueError(f"text_recognition is only supported on {SEEDREAM_55_MODEL} (got {model})")
        if _supports_layer_options(model, variant):
            layer_opts["text_recognition"] = ocr_bool

    # Note: Do NOT pass "background" in layer decomposition requests (API returns an error).
    body = {
        "model": model,
        "prompt": effective_prompt,
        "image": input_image,
        "layer_decomposition": True,
        "size": resolved_size,
        "output_format": fmt,
        "response_format": resp_fmt,
        "watermark": bool(options.get("watermark", params.get("watermark", False))),
    }
    if layer_opts:
        body["layer_decomposition_options"] = layer_opts

    client = http or HttpClient()
    data, _ = ph.post_json(client, _root(api) + "/images/generations", _headers(api), body, int(timeout_seconds))
    _check_error(data)

    items = data.get("data") or []
    if not items:
        raise RuntimeError(f"Volcengine layer decomposition returned no images: {data}")

    out_dir, manifest_path = _resolve_layer_output_paths(Path(target_path))
    out_dir.mkdir(parents=True, exist_ok=True)

    base_entry = None
    layer_entries = []
    item_errors = []
    saved_paths = []
    next_fallback_z = 1

    for idx, item in enumerate(items):
        if isinstance(item.get("error"), dict) and item["error"].get("message"):
            item_errors.append({"index": idx, "z_index": item.get("z_index"), "message": item["error"]["message"]})
            continue

        z_index = item.get("z_index")
        is_base = (z_index == 0) or (z_index is None and idx == 0 and base_entry is None)
        fallback_ext = fmt if is_base else "png"
        raw_bytes, ext = _extract_item_bytes(item, client, fallback_ext)

        if is_base and base_entry is None:
            filename = f"base.{ext}"
            file_out = out_dir / filename
            file_out.write_bytes(raw_bytes)
            saved_paths.append(str(file_out))
            base_entry = {
                "file": filename,
                "path": str(file_out),
                "z_index": 0,
                "size": item.get("size"),
                "background": item.get("background") or "opaque",
            }
        else:
            if z_index is None:
                z_index = next_fallback_z
                next_fallback_z += 1
            else:
                next_fallback_z = max(next_fallback_z, int(z_index) + 1)
            z_int = int(z_index)
            pad = 3 if z_int >= 100 else 2
            filename = f"layer_{z_int:0{pad}d}.{ext}"
            file_out = out_dir / filename
            file_out.write_bytes(raw_bytes)
            saved_paths.append(str(file_out))
            entry = {
                "z_index": z_int,
                "file": filename,
                "path": str(file_out),
                "size": item.get("size"),
                "background": item.get("background") or "transparent",
            }
            if item.get("bounding_box") is not None:
                entry["bounding_box"] = item["bounding_box"]
            if item.get("text_recognition") is not None:
                entry["text_recognition"] = item["text_recognition"]
            layer_entries.append(entry)

    if base_entry is None and not layer_entries:
        msg = item_errors[0]["message"] if item_errors else "no valid image items"
        raise RuntimeError(f"Volcengine layer decomposition failed: {msg}")

    layer_entries.sort(key=lambda entry: entry["z_index"])
    ocr_z_indices = [entry["z_index"] for entry in layer_entries if entry.get("text_recognition") is not None]

    manifest_data = {
        "provider": "volcengine",
        "model": model,
        "prompt": effective_prompt,
        "source": str(effective_file or effective_url),
        "size": resolved_size,
        "output_dir": str(out_dir),
        "total_images": (1 if base_entry else 0) + len(layer_entries),
        "layer_count": len(layer_entries),
        "ocr_layer_count": len(ocr_z_indices),
        "ocr_z_indices": ocr_z_indices,
        "base": base_entry,
        "layers": layer_entries,
    }
    if item_errors:
        manifest_data["errors"] = item_errors

    manifest_path.write_text(json.dumps(manifest_data, ensure_ascii=False, indent=2), encoding="utf-8")
    output_paths = [str(manifest_path)] + saved_paths

    preview_path = None
    if write_preview and options.get("write_preview", True):
        preview_path = _write_layer_preview_html(out_dir, manifest_data)
        output_paths.append(str(preview_path))

    record = {
        "provider": "volcengine",
        "model": model,
        "prompt": effective_prompt,
        "output_dir": str(out_dir),
        "manifest_path": str(manifest_path),
        "base_path": base_entry["path"] if base_entry else None,
        "layer_count": len(layer_entries),
        "ocr_layer_count": len(ocr_z_indices),
        "output_paths": output_paths,
    }
    if preview_path:
        record["preview_path"] = str(preview_path)
    if item_errors:
        record["errors"] = item_errors
    return write_metadata(record, metadata_dir or out_dir)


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
  .sidebar {{ width: 340px; border-right: 1px solid #263042; padding: 14px; overflow-y: auto; background: #161d29; }}
  .stage-wrap {{ flex: 1; display: flex; align-items: center; justify-content: center; padding: 20px; overflow: auto; }}
  .stage {{ position: relative; display: inline-block; background: repeating-conic-gradient(#1f2736 0% 25%, #2a3447 0% 50%) 50% / 16px 16px; border: 1px solid #303b4f; max-width: 100%; max-height: calc(100vh - 40px); }}
  .stage img.base {{ display: block; max-width: 100%; max-height: calc(100vh - 40px); width: auto; height: auto; }}
  .stage img.layer {{ position: absolute; pointer-events: none; }}
  .card {{ border: 1px solid #2a3548; border-radius: 6px; padding: 8px 10px; margin-bottom: 8px; background: #1b2433; }}
  .card label {{ display: flex; align-items: center; gap: 8px; cursor: pointer; font-weight: 600; }}
  .meta {{ color: #90a4be; font-size: 11px; margin-top: 4px; }}
  .ocr {{ margin-top: 6px; padding: 6px; border-radius: 4px; background: #101621; font-size: 12px; white-space: pre-wrap; }}
  .toolbar {{ display: flex; gap: 6px; margin-bottom: 10px; }}
  button {{ background: #263349; color: #e6edf3; border: 1px solid #384966; border-radius: 4px; padding: 4px 10px; cursor: pointer; }}
  button:hover {{ background: #31415c; }}
</style>
</head>
<body>
<aside class="sidebar">
  <h3 style="margin:0 0 6px">{title}</h3>
  <div id="summary" class="meta" style="margin-bottom:10px"></div>
  <div class="toolbar">
    <button id="showAll" type="button">全部显示</button>
    <button id="hideLayers" type="button">仅看底图</button>
  </div>
  <div id="list"></div>
</aside>
<main class="stage-wrap"><div id="stage" class="stage"></div></main>
<script>
const DATA = {safe_json};
const stage = document.getElementById('stage');
const list = document.getElementById('list');
document.getElementById('summary').textContent =
  `${{DATA.model}} · 共 ${{DATA.total_images}} 张 (${{DATA.layer_count}} 图层, ${{DATA.ocr_layer_count}} OCR)`;

const elems = [];
function addItem(key, label, file, bbox, zIndex, metaText, ocr) {{
  const img = document.createElement('img');
  img.src = file;
  img.className = zIndex === 0 ? 'base' : 'layer';
  img.style.zIndex = String(zIndex);
  if (zIndex > 0) {{
    const norm = bbox && bbox.normalized;
    if (Array.isArray(norm) && norm.length === 4) {{
      img.style.left = (norm[0] / 10) + '%';
      img.style.top = (norm[1] / 10) + '%';
      img.style.width = ((norm[2] - norm[0]) / 10) + '%';
      img.style.height = ((norm[3] - norm[1]) / 10) + '%';
    }} else {{
      img.style.left = '0'; img.style.top = '0'; img.style.width = '100%'; img.style.height = '100%';
    }}
  }}
  stage.appendChild(img);

  const card = document.createElement('div');
  card.className = 'card';
  const cb = document.createElement('input');
  cb.type = 'checkbox'; cb.checked = true;
  cb.addEventListener('change', () => {{ img.style.display = cb.checked ? (zIndex === 0 ? 'block' : '') : 'none'; }});
  const lab = document.createElement('label');
  lab.appendChild(cb);
  lab.appendChild(document.createTextNode(label));
  card.appendChild(lab);
  if (metaText) {{
    const m = document.createElement('div');
    m.className = 'meta'; m.textContent = metaText;
    card.appendChild(m);
  }}
  if (ocr && ocr.text) {{
    const o = document.createElement('div');
    o.className = 'ocr'; o.textContent = 'OCR: ' + ocr.text;
    card.appendChild(o);
  }}
  list.appendChild(card);
  elems.push({{ zIndex, cb, img }});
}}

if (DATA.base) {{
  addItem('base', '底图 (z=0)', DATA.base.file, null, 0, `${{DATA.base.size || ''}} · ${{DATA.base.background || 'opaque'}}`, null);
}}
for (const layer of DATA.layers || []) {{
  const bbox = layer.bounding_box;
  const boxStr = bbox && bbox.absolute ? `box=[${{bbox.absolute.join(', ')}}]` : '';
  addItem(layer.file, `图层 #${{layer.z_index}} (${{layer.file}})`, layer.file, bbox, layer.z_index, `${{layer.size || ''}} ${{boxStr}}`.trim(), layer.text_recognition);
}}
document.getElementById('showAll').onclick = () => elems.forEach(e => {{ e.cb.checked = true; e.img.style.display = e.zIndex === 0 ? 'block' : ''; }});
document.getElementById('hideLayers').onclick = () => elems.forEach(e => {{ const show = e.zIndex === 0; e.cb.checked = show; e.img.style.display = show ? 'block' : 'none'; }});
</script>
</body>
</html>
"""
    preview_file.write_text(doc, encoding="utf-8")
    return preview_file


def _headers(api):
    return {"Authorization": f"Bearer {api['api_key']}"}


def _check_error(data):
    error = data.get("error")
    if isinstance(error, dict) and error.get("message"):
        raise RuntimeError(f"Volcengine error: {error['message']}")


def _extract_item_bytes(item, client, fmt):
    if isinstance(item.get("error"), dict) and item["error"].get("message"):
        raise RuntimeError(f"Volcengine error: {item['error']['message']}")
    if item.get("b64_json"):
        value = item["b64_json"].split(",", 1)[-1]
        raw = base64.b64decode(value)
        return raw, _sniff_ext(raw, fmt)
    if item.get("url"):
        raw = client.download(item["url"], timeout=120)
        ext = _sniff_ext(raw, ph.ext_from_url(item["url"]) or fmt)
        return raw, ext
    raise RuntimeError(f"Volcengine response missing b64_json/url: {item}")


def _extract_image(data, client, fmt):
    items = data.get("data") or []
    if not items:
        raise RuntimeError(f"Volcengine returned no image: {data}")
    return _extract_item_bytes(items[0], client, fmt)


def _sniff_ext(raw, fallback):
    if raw[:4] == b"\x89PNG":
        return "png"
    if raw[:3] == b"\xff\xd8\xff":
        return "jpg"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "webp"
    return "jpg" if fallback == "jpeg" else (fallback or "png")


def _apply_ext(target, ext):
    ext = (ext or "png").lower().lstrip(".")
    if ext == "jpeg":
        ext = "jpg"
    if target.suffix.lower().lstrip(".") == ext:
        return target
    return target.with_suffix("." + ext)


from .volcengine_video import (  # noqa: E402, F401
    SEEDANCE_20_FAST_MODEL,
    SEEDANCE_20_MINI_MODEL,
    SEEDANCE_20_MODEL,
    SEEDANCE_25_FLASH_MODEL,
    SEEDANCE_25_MODEL,
    SEEDANCE_MODELS,
    build_video_request,
    delete_video_task,
    download_video_task,
    generate_video,
    get_video_model_spec,
    get_video_task,
    list_video_tasks,
    plan_video_generation,
    poll_video_task,
    resolve_video_model_id,
)
