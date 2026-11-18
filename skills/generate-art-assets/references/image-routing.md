# Image & GIF Model Routing

Legal `size` / `aspectRatio` / `resolution` values for each model are in [model-integration.md](model-integration.md). Image 2.6 takes `size` (`auto` or `WxH`) and does not take `aspectRatio` or `resolution`. Seedream 5.0 Pro and Flash stop at `2K` (max 4,624,220 pixels) and use a different pixel table from Seedream 4.5 / Lite.

`art_assets_lib/images.py` routes `generate-image` and manifest image items (`image`, `texture`, `ui-sprite`) across four providers, and `runninghub.py` handles `generate-gif` (`type: "gif"`).

## Provider Resolution Order

1. Explicit `--provider` or `provider_options.provider`
2. `--use-case` / manifest `use_case` (resolved via `catalog.json` + `config["use_cases"][use_case][step]`)
3. Inferred from model id prefix:
   - `rhart-*`, `dola-*` -> `runninghub`
   - `doubao-seedream*` -> `volcengine`
   - `fal-ai/*`, `openai/*` -> `fal`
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

---

## 2. Volcengine Ark / 火山方舟 (`art_assets_lib/volcengine.py`)

- **Base URL:** `config["volcengine"]["base_url"]` (default `https://ark.cn-beijing.volces.com`), endpoint `POST /api/v3/images/generations`
- **Auth:** `Authorization: Bearer <volcengine.api_key>`
- **Models:**
  - `doubao-seedream-4-5-251128` (`seedream-4.5`)
  - `doubao-seedream-4-0-250828` (`seedream-4.0`)
  - `doubao-seedream-5-0-lite-260128` (`seedream-5.0-lite`)
  - `doubao-seedream-5-0-pro-260628` (`seedream-5.0-pro`)
  - `doubao-seedream-5-0-flash-260915` (`seedream-5.0-flash`)
- **Request:** `model`, `prompt`, `size` (tier `"2K"` or `"WxH"`), `response_format: "b64_json"`, `watermark: false`, optional `image` (data URI or URL), `sequential_image_generation: "disabled"` on 4.x, `output_format` on 5.0.

---

## 3. fal.ai (`art_assets_lib/falai.py`)

- **Queue URL:** `https://queue.fal.run/{endpoint}`
- **Auth:** `Authorization: Key <fal.api_key>`
- **Flow:** Submit -> poll `status_url?logs=1` until `COMPLETED` -> GET `response_url` -> download remote file URLs.
- **Image models (`concept-art.image`, `scene-3d.concept`, `model-3d.concept`):**
  - `fal-ai/nano-banana-2/edit` (default)
  - `openai/gpt-image-2/edit`

---

## 4. APIYI (`art_assets_lib/apiyi.py`)

 Kept for legacy / direct `gpt-image-*` and `gemini-*` calls. Default model `gpt-image-2.5-flare` with `3:4` (`1536x2048`) when `size` and `aspect_ratio` are omitted.
