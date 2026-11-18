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
- Binary upload (for cutout): `POST /openapi/v2/media/upload/binary` (multipart `file`)
- Cutout AI-app: `POST /openapi/v2/run/ai-app/1873566699474571266` with `nodeInfoList`
- Poll: `POST /openapi/v2/query` with `{"taskId": "<id>"}` until `status == "SUCCESS"`

### 2. Volcengine Ark (`art_assets_lib/volcengine.py`)
- Endpoint: `POST https://ark.cn-beijing.volces.com/api/v3/images/generations`
- Auth: `Authorization: Bearer <volcengine.api_key>`
- Models: `doubao-seedream-4-5-251128`, `doubao-seedream-4-0-250828`, `doubao-seedream-5-0-lite-260128`, `doubao-seedream-5-0-pro-260628`, `doubao-seedream-5-0-flash-260915`

### 3. fal.ai (`art_assets_lib/falai.py`)
- Queue endpoint: `POST https://queue.fal.run/{endpoint}`
- Auth: `Authorization: Key <fal.api_key>`
- Poll `status_url?logs=1` until `COMPLETED`, then GET `response_url`
- Image endpoints: `fal-ai/nano-banana-2/edit`, `openai/gpt-image-2/edit`
- Image-to-3D endpoints: `fal-ai/hunyuan3d-v3/image-to-3d`, `fal-ai/meshy/v6/image-to-3d`
- Cutout endpoints: `fal-ai/birefnet/v2`, `fal-ai/bria/background/remove`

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
