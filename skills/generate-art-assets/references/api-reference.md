# API Reference

Per-model request fields, aspect ratios, size tiers, and custom pixel limits live in [model-integration.md](model-integration.md). Use that document when another app calls these models directly. This page only lists endpoints and auth.

## Shared Config (`%USERPROFILE%/.generate-art-assets/config.json`)

Both the Python CLI (`scripts/art_assets.py`) and the Electron desktop app (`desktop/`) read and write `%USERPROFILE%/.generate-art-assets/config.json`.

Key blocks:
- `runninghub`: `{ api_key, base_url: "https://www.runninghub.ai", timeout_sec: 90, params: { image_transport, resolution, quality, background, output_format, frame_count, frame_duration_ms } }`
- `volcengine`: `{ api_key, base_url: "https://ark.cn-beijing.volces.com", params: { size, output_format, watermark, web_search } }`
- `fal`: `{ api_key, queue_base_url: "https://queue.fal.run" }`
- `tripo`: `{ api_key, base_url: "https://openapi.tripo3d.ai/v3", model: "v3.1-20260211", texture: true, pbr: true, texture_quality: "detailed" }`
- `cutout`: `{ provider: "koukoutu", koukoutu: { api_key, background_model }, picwish: { api_key } }` (RunningHub cutout reuses `runninghub.api_key`; fal cutout reuses `fal.api_key`)
- `meshy`, `hunyuan3d`, `apiyi`, `koukoutu`, `three_d`, `output`: preserved for backward compatibility
- `use_cases`: per-category, per-step `{ provider, model }` selection seeded from `catalog.json`

## Providers

### 1. RunningHub (`art_assets_lib/runninghub.py`)
- Base URL: `https://www.runninghub.ai/openapi/v2`
- Auth: `Authorization: Bearer <runninghub.api_key>`
- Image 2.5 submit: `POST /openapi/v2/{path}` (`rhart-image-g-2.5-official-token/flare/edit`, `.../sunburst/edit`, `rhart-image-g-2.5/flare/image-to-image`, `dola-Seedream-5.0-flash/image-to-image`)
- Image 2.6 GIF submit: `POST /openapi/v2/rhart-image-g-2.6-official-token/flare/edit` with `outputFormat: "gif"`, `size`, `frameCount`, `frameDurationMs`
- NB2.1 text-to-image (skybox) submit: `POST /openapi/v2/rhart-image-n-nb21-official/text-to-image` with `prompt`, `resolution` (`1k`/`2k`/`4k`), optional `aspectRatio`, optional `thinkingLevel` (`minimal`/`medium`/`high`)
- Binary upload (for cutout): `POST /openapi/v2/media/upload/binary` (multipart `file`)
- Cutout AI-app: `POST /openapi/v2/run/ai-app/1873566699474571266` with `nodeInfoList`
- Poll: `POST /openapi/v2/query` with `{"taskId": "<id>"}` until `status == "SUCCESS"`

### 2. Volcengine Ark (`art_assets_lib/volcengine.py`, `art_assets_lib/layers.py`, `art_assets_lib/volcengine_video.py`)
- Auth: `Authorization: Bearer <volcengine.api_key>`
- Image endpoint: `POST https://ark.cn-beijing.volces.com/api/v3/images/generations`
  - Seedream models: `doubao-seedream-4-5-251128`, `doubao-seedream-4-0-250828`, `doubao-seedream-5-0-lite-260128`, `doubao-seedream-5-0-pro-260628`, `doubao-seedream-5-0-flash-260915`, `doubao-seedream-5-5-261028` (native RGBA + 1–99 layer decomposition + rich-text OCR)
- Video async task endpoints:
  - Create task: `POST https://ark.cn-beijing.volces.com/api/v3/contents/generations/tasks`
  - Query task: `GET https://ark.cn-beijing.volces.com/api/v3/contents/generations/tasks/{task_id}`
  - List tasks: `GET https://ark.cn-beijing.volces.com/api/v3/contents/generations/tasks`
  - Cancel/delete task: `DELETE https://ark.cn-beijing.volces.com/api/v3/contents/generations/tasks/{task_id}`
  - Seedance models: `doubao-seedance-2-5-260628`, `doubao-seedance-2-5-flash-261115`, `doubao-seedance-2-0-260128`, `doubao-seedance-2-0-fast-260128`, `doubao-seedance-2-0-mini-260615` (see [video-generation.md](video-generation.md))

### 3. fal.ai (`art_assets_lib/falai.py`)
- Queue endpoint: `POST https://queue.fal.run/{endpoint}`
- Auth: `Authorization: Key <fal.api_key>`
- Poll `status_url?logs=1` until `COMPLETED`, then GET `response_url`
- Image endpoints: `fal-ai/nano-banana-2/edit`, `openai/gpt-image-2/edit`, `google/nano-banana-3`, `google/nano-banana-3/edit`, `google/nano-banana-3/video-to-image`, `openai/gpt-image-2.6/{flare|sunburst}/{text-to-image|edit}` (supports PNG/JPEG/WebP/GIF, plus `output_format: "svg"` on text-to-image)
- Direct SVG layering endpoints: `google/nano-banana-3/svg-layering` (default), `openai/gpt-image-2.6/flare/text-to-image` (`output_format: "svg"`)
- Layer decomposition endpoint: `google/nano-banana-3/layer-decomposition` (3–6 aligned PNG layers: Layer 0 background + transparent RGBA foregrounds)
- Upsample endpoint: `google/nano-banana-3/upsample` (1–14 images to `2K` / `4K` / `8K`)
- Dense perception endpoint: `google/nano-banana-3/dense-perception` (`instance_segmentation` / `metric_depth` / `surface_normals`)
- Cutout / segmentation endpoints: `fal-ai/birefnet/v2`, `bria/rmbg-3` (RMBG-3.0, optional `prompt`), `fal-ai/bria/background/remove`, `google/nano-banana-3/segment`
- Image-to-3D endpoints: `fal-ai/hunyuan3d-v3/image-to-3d`, `hunyuan-3d/v3.6/image-to-3d`, `meshy/v7.5/image-to-3d`, `meshy/v7.5/multi-image-to-3d`, `tripo3d/h3.5/image-to-3d`, `tripo3d/h3.5/multiview-to-3d`, `hitem3d/hi3d/v3.0/image-to-3d`, `hitem3d/hi3d/v3.0/multi-view-to-3d`, `fal-ai/meshy/v6/image-to-3d`
- Text-to-3D endpoints: `meshy/v7.5/text-to-3d`, `tripo3d/h3.5/text-to-3d`, `hunyuan-3d/v3.6/text-to-3d`, `fal-ai/meshy/v6/text-to-3d`, `fal-ai/hunyuan-3d/v3.1/pro/text-to-3d`
- Rigging / animation endpoints: `fal-ai/meshy/rigging` (`include_fingers`, `skeleton_template`), `meshy/rigging/multi-animation`, `hyper3d/rigging` (`bone_template`: `auto|human|quadruped|bird|dragon|kaiju|custom`, `animation_presets`, `animation_urls`), `fal-ai/hunyuan-motion`
- Video endpoints: `kling/v4/{text-to-video|image-to-video|reference-to-video|video-to-video/edit}` (720p/1080p/4K, HDR, 3–30s), `alibaba/happy-wan/prime/{text-to-video|image-to-video|reference-to-video|edit-video|extend-video}` (480p/720p/1080p + audio)
- Hunyuan 3D v3.6 sends `image_url` (not v3's `input_image_url`). Optional fields: `generate_type` (`Normal` or `Geometry`), `face_count` (1000–2000000), `face_strict_mode`, `enable_pbr`, `texture_resolution` (`2k` / `4k` / `8k`), `texture_format` (`png` / `jpeg` / `jpg` / `webp`), `seamless_texture`. Image-to-3D may also send `view_images`, `bake_lighting`, and `ao_strength` (only with extra views). Text-to-3D may send `style` (`qinghuaci`, `china_style`, `sculpture`, `cartoon`, `cyberpunk`). Output GLB is `model_glb.url`.

### 4. Tripo3D (`art_assets_lib/tripo3d.py`)
- Base URL: `https://openapi.tripo3d.ai/v3`
- Auth: `Authorization: Bearer <tripo.api_key>`
- File upload: `POST /v3/files` (multipart `file`) -> `data.file_token`
- Text-to-3D: `POST /v3/generation/text-to-model`
- Image-to-3D: `POST /v3/generation/image-to-model`
- Poll: `GET /v3/tasks/{task_id}` until `data.status == "success"`, then download `data.output.model_url`

### 5. Cutout Orchestrator (`art_assets_lib/cutout.py`)
- Dispatches on `cutout.provider` (`koukoutu` | `runninghub` | `fal` | `picwish`) or `--use-case frontend-2d --step cutout`.
- PicWish endpoint: `POST https://techsz.aoscdn.com/api/tasks/visual/segmentation` with header `X-API-KEY`.

### 6. Meshy (`art_assets_lib/meshy.py`) & Tencent Hunyuan 3D (`art_assets_lib/hunyuan3d.py`)
- Direct text/image-to-3D, rigging, animation, and format conversion.
