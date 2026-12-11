# Image & GIF Model Routing

Legal `size` / `aspectRatio` / `resolution` values for each model are in [model-integration.md](model-integration.md). Image 2.6 takes `size` (`auto` or `WxH`) and does not take `aspectRatio` or `resolution`. Seedream 5.0 Pro and Flash stop at `2K` (max 4,624,220 pixels) and use a different pixel table from Seedream 4.5 / Lite.

`art_assets_lib/images.py` routes `generate-image` and manifest image items (`image`, `texture`, `ui-sprite`) across four providers, and `runninghub.py` handles `generate-gif` (`type: "gif"`).

## Provider Resolution Order

1. Explicit `--provider` or `provider_options.provider`
2. `--use-case` / manifest `use_case` (resolved via `catalog.json` + `config["use_cases"][use_case][step]`)
3. Inferred from model id prefix:
   - `rhart-*`, `dola-*` -> `runninghub`
   - `doubao-seedream*` -> `volcengine`
   - `fal-ai/*`, `openai/*`, `google/*` -> `fal`
   - Everything else (`gpt-image-*`, `gemini-*`, etc.) -> `apiyi`

---

## 1. RunningHub (`art_assets_lib/runninghub.py`)

- **Base URL:** `config["runninghub"]["base_url"]` (default `https://www.runninghub.ai`), prefix `/openapi/v2`
- **Auth:** `Authorization: Bearer <runninghub.api_key>`
- **Submit:** `POST /openapi/v2/{model.path}`
- **Poll:** `POST /openapi/v2/query` with `{"taskId": "<id>"}` every 3s until `status == "SUCCESS"`
- **Download:** First `results[].url` downloaded immediately (URLs expire in 24h)

| Model ID | Submit Path | Notes |
| --- | --- | --- |
| `rhart-image-g-2.5-official-token-flare-edit` | `rhart-image-g-2.5-official-token/flare/edit` | Default `frontend-2d.image`. Sends `prompt`, `imageUrls`, `resolution` (`1k`/`2k`/`4k`), `aspectRatio`, `quality`, `background`, `outputFormat` |
| `rhart-image-g-2.5-official-token-sunburst-edit` | `rhart-image-g-2.5-official-token/sunburst/edit` | Same field rules as Flare edit |
| `rhart-image-g-2.5-flare-image-to-image` | `rhart-image-g-2.5/flare/image-to-image` | Economy i2i (`prompt`, `imageUrls`, `resolution`, `aspectRatio`) |
| `dola-seedream-5.0-flash-image-to-image` | `dola-Seedream-5.0-flash/image-to-image` | RunningHub Seedream 5.0 Flash wrapper |
| `rhart-image-g-2.6-official-token-flare-edit` | `rhart-image-g-2.6-official-token/flare/edit` | Selectable for `frontend-2d.image` (still PNG/JPEG/WebP) and `frontend-2d.gif`. Still images send `size` (`auto` or `WxH`; a ratio such as `16:9` maps to `2048x1152`) and `outputFormat`, and do **not** send `resolution` or `aspectRatio`. GIF sends `outputFormat: "gif"`, `frameCount` (2–16), `frameDurationMs` (20–2000) |
| `rhart-image-n-nb21-official-text-to-image` | `rhart-image-n-nb21-official/text-to-image` | Selectable for `skybox.image`. Pure text-to-image (`prompt` 1–20000 chars, required `resolution` in `1k`/`2k`/`4k`, optional `aspectRatio` in `1:1`/`16:9`/`9:16`/`4:3`/`3:4`/`3:2`/`2:3`/`5:4`/`4:5`/`21:9`/`1:4`/`4:1`/`1:8`/`8:1` defaulting to `21:9` for `skybox`, optional `thinkingLevel` in `minimal`/`medium`/`high`). Does **not** send `imageUrls`, `outputFormat`, `quality`, or `background` |

---

## 2. Volcengine Ark / 火山方舟 (`art_assets_lib/volcengine.py`, `art_assets_lib/layers.py`)

- **Base URL:** `config["volcengine"]["base_url"]` (default `https://ark.cn-beijing.volces.com`), endpoint `POST /api/v3/images/generations`
- **Auth:** `Authorization: Bearer <volcengine.api_key>`
- **Models:**
  - `doubao-seedream-4-5-251128` (`seedream-4.5`)
  - `doubao-seedream-4-0-250828` (`seedream-4.0`)
  - `doubao-seedream-5-0-lite-260128` (`seedream-5.0-lite`)
  - `doubao-seedream-5-0-pro-260628` (`seedream-5.0-pro`)
  - `doubao-seedream-5-0-flash-260915` (`seedream-5.0-flash`)
  - `doubao-seedream-5-5-261028` (`seedream-5.5` — native RGBA text/multi-ref, multi-round editing, 1+99 layer decomposition, rich-text OCR)
- **Image generation request:** `model`, `prompt`, `size` (tier `"1K"` / `"1.5K"` / `"2K"` or `"WxH"`, up to `2880x2880` / `3840x2160` on 5.5), `response_format` (`"b64_json"` default), `watermark: false`, optional `image` (string for 1 ref or array of up to 10 refs on 5.5), `output_format` (`png` / `jpeg` on 5.0 & 5.5), `background` (`auto` / `transparent` / `opaque` on 5.5; `transparent` requires `output_format: "png"`), `sequential_image_generation: "disabled"` on 4.x only.
- **Layer decomposition (`decompose-layers` / `type: "layer-decomposition"`):** `layer_decomposition: true`, single PNG/JPEG `image`, `size` in `auto` / `1K` / `1.5K` / `2K` (no `WxH`), `layer_decomposition_options: { max_images: 2..100, text_recognition: bool }` (5.5 only), and **never** sends `background`. Saves `base.<ext>`, `layer_XX.png`, `layers.json` (with `z_index`, `bounding_box`, `text_recognition`), and `preview.html`.

---

## 3. fal.ai (`art_assets_lib/falai.py`)

- **Queue URL:** `https://queue.fal.run/{endpoint}`
- **Auth:** `Authorization: Key <fal.api_key>`
- **Flow:** Submit -> poll `status_url?logs=1` until `COMPLETED` -> GET `response_url` -> download remote file URLs (or decode `data:` URIs when `sync_mode: true`).
- **Image models (`frontend-2d.image`, `concept-art.image`, `scene-3d.concept`, `model-3d.concept`, `skybox.image`):**
  - `fal-ai/nano-banana-2/edit` (default for `concept-art` / `scene-3d` / `model-3d`)
  - `google/nano-banana-3` (text-to-image: `1K`/`2K`/`4K`/`8K`, `background: auto|transparent|opaque` where `transparent` requires `output_format: "png"`, `thinking_level: minimal|medium|high`, `system_prompt`, `seed`, `enable_web_search`, `enable_image_search`, extreme aspect ratios `4:1`/`1:4`/`8:1`/`1:8`)
  - `google/nano-banana-3/edit` (same + up to 14 `image_urls`, lossless binary PNG `mask_url`, `video_url` max 15MB or YouTube URL, `pdf_url` max 15MB)
  - `google/nano-banana-3/video-to-image` (`video.video_to_image`: `video_url` required + up to 14 optional `image_urls`; does not accept `background`)
  - `openai/gpt-image-2/edit`
- **Direct Layered SVG (`generate-svg` / `type: "svg"` / `frontend-2d.svg` / `concept-art.svg`):**
  - `google/nano-banana-3/svg-layering`: sends `prompt`, optional `system_prompt`, up to 14 `image_urls`, `aspect_ratio`, `resolution` (`1K`–`8K`), `thinking_level`, `seed`, `sync_mode`, `safety_tolerance`. Never sends `output_format` or `background`. Saves `<target>.svg` (named groups + live editable text) and companion `<target>.preview.png` unless `--no-preview`.
- **Super-Resolution Upsample (`upsample-image` / `type: "upsample"`):**
  - `google/nano-banana-3/upsample`: 1–14 `image_urls`, `resolution` (`2K`/`4K`/`8K`; `8K` requires `>=2K` input), `output_format` (`png`/`jpeg`/`webp`).
- **Layer Decomposition (`decompose-layers` / `type: "layer-decomposition"`):**
  - `google/nano-banana-3/layer-decomposition`: single `image_url`, `num_layers` (3–6, default 4) or explicit `layers` descriptions (3–6 items), `resolution` (`1K`–`8K`, default `2K`), `thinking_level` (default `high`). Outputs `base.png`, `layer_01.png..layer_0N.png`, `layers.json`, and `preview.html`.
- **Multi-Object Cutout (`remove-background` / `type: "cutout"`):**
  - `google/nano-banana-3/segment`: `image_url`, optional `objects` list, `marked_image_url`, `prompt`, `placement` (`original` | `centered`), `resolution` (`1K`–`8K`).
- **Dense Perception (`dense-perception` / `type: "dense-perception"`):**
  - `google/nano-banana-3/dense-perception`: `image_url`, `task` (`instance_segmentation` | `metric_depth` | `surface_normals`), optional `target` category and steering `prompt`, `resolution` (`1K`–`8K`), `thinking_level` (default `high`).

---

## 4. APIYI (`art_assets_lib/apiyi.py`)

 Kept for legacy / direct `gpt-image-*` and `gemini-*` calls. Default model `gpt-image-2.5-flare` with `3:4` (`1536x2048`) when `size` and `aspect_ratio` are omitted.
