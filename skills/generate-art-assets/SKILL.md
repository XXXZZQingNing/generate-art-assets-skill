---
name: generate-art-assets
description: Generate game and frontend art assets with AI APIs via use-case-based routing (frontend-2d, concept-art, scene-3d, model-3d, skybox, video). Use when an agent needs to inspect a project's art slots, create or run an art asset manifest, generate 2D/UI images, native RGBA PNGs, GIFs, or direct editable layered SVGs (fal.ai Nano Banana 3 SVG Layering / RunningHub / Volcengine Seedream 4.0–5.5), upscale images to 8K, generate depth/normal/instance-segmentation maps (Nano Banana 3 Dense Perception), decompose art into RGBA layers + rich-text OCR (Seedream 5.5 / Nano Banana 3), generate/edit/extend videos (Seedance 2.0/2.5) or video-to-image, remove backgrounds (Koukoutu / RunningHub / fal.ai BiRefNet / Nano Banana 3 Segment / PicWish), or generate/rig/animate/convert 3D models.
---

# Generate Art Assets

## Overview

Turn project art slots into generated files via `scripts/art_assets.py`.

**Division of responsibility:**
- **The human** uses the Electron desktop config app (`desktop/`) to configure API keys and choose **which model** each use-case step uses (saved in `%USERPROFILE%/.generate-art-assets/config.json` under `use_cases`).
- **The AI** inspects the target project, classifies each slot into one of the **use-case categories** (`frontend-2d`, `concept-art`, `scene-3d`, `model-3d`, `skybox`, `video`), decides `target_path`, `size` / `aspect_ratio` / `resolution`, `format`, and writes the prompt. Do not hardcode a model when `--use-case` / manifest `use_case` can honor the user's configured model choice.

## Use-Case Categories (`catalog.json`)

Inspect the active model choices at any time with:

```bash
python scripts/art_assets.py list-catalog
```

| Category (`use_case`) | Purpose | Typical Projects | Steps (`step`) & Selectable Models |
| --- | --- | --- | --- |
| `frontend-2d` | Kiosk / web UI images, logos, posters, editable layered SVGs, sprites, icons, animated GIFs, 8K upsampling, cutouts, layer decomposition | `AR动漫连拍`, `yycsi.cloud主站页面`, `云环境备案部署/web`, `击鼓纳福`, `真2D压感跑酷`, `标准发布/*` | `image`: RunningHub Image 2.5/2.6, Volcengine Seedream 4.0–5.5, fal.ai `google/nano-banana-3` & `/edit`, `openai/gpt-image-2.6/{flare\|sunburst}/{text-to-image\|edit}` (native RGBA / SVG / GIF / markup edit / quality up to `max`), APIYI<br>`svg`: fal.ai `google/nano-banana-3/svg-layering` (default), `openai/gpt-image-2.6/flare/text-to-image` (`output_format: svg`)<br>`gif`: RunningHub Image 2.6 (`rhart-image-g-2.6-official-token-flare-edit`, default), fal.ai `openai/gpt-image-2.6/flare/text-to-image` & `/edit` (`output_format: gif`)<br>`cutout`: Koukoutu, RunningHub AI-app, fal.ai (`fal-ai/birefnet/v2`, `bria/rmbg-3` w/ optional prompt, `fal-ai/bria/background/remove`, `google/nano-banana-3/segment`), PicWish<br>`layer_decomposition`: Volcengine `doubao-seedream-5-5-261028` (default, up to 99 layers + rich-text OCR), `5-0-pro`, `5-0-flash`, fal.ai `google/nano-banana-3/layer-decomposition` (3–6 aligned PNG layers up to 8K)<br>`upsample`: fal.ai `google/nano-banana-3/upsample` (default — 1–14 images to 2K/4K/8K) |
| `concept-art` | Scene concept plates, 3D-model reference sheets, layered SVGs, layer decomposition, 8K upsampling, and dense perception maps | `3D/image-blaster/source`, `体感迷宫/art`, `7个3D小人/art/references`, `AI风格模板大全` | `image`: fal.ai `fal-ai/nano-banana-2/edit` (default), `google/nano-banana-3/edit`, `google/nano-banana-3`, `openai/gpt-image-2.6/{flare\|sunburst}/edit` & `flare/text-to-image`, `openai/gpt-image-2/edit`, Volcengine `doubao-seedream-5-5-261028`, or `wildcard`<br>`svg`: fal.ai `google/nano-banana-3/svg-layering` (default), `openai/gpt-image-2.6/flare/text-to-image`<br>`layer_decomposition`: Volcengine `doubao-seedream-5-5-261028` (default, 1 base + up to 99 RGBA layers + rich-text OCR), `5-0-pro`, `5-0-flash`, fal.ai `google/nano-banana-3/layer-decomposition` (3–6 layers, up to 8K)<br>`upsample`: fal.ai `google/nano-banana-3/upsample` (default)<br>`dense_perception`: fal.ai `google/nano-banana-3/dense-perception` (default — `metric_depth` / `surface_normals` / `instance_segmentation`) |
| `scene-3d` | In-game 3D scene assets (concept plate -> image-to-3D) | `3D/image-blaster/worlds`, `压感跑酷/场地`, `2D压感跑酷/场地`, `3dgs` | `concept`: fal.ai `fal-ai/nano-banana-2/edit` (default), `google/nano-banana-3/edit`, `google/nano-banana-3`, `openai/gpt-image-2.6/{flare\|sunburst}/edit` & `flare/text-to-image`, `openai/gpt-image-2/edit`, Volcengine `doubao-seedream-5-5-261028`<br>`image_to_3d`: fal.ai `fal-ai/hunyuan3d-v3/image-to-3d` (default), `hunyuan-3d/v3.6/image-to-3d`, `meshy/v7.5/image-to-3d` & `/multi-image-to-3d`, `tripo3d/h3.5/image-to-3d` & `/multiview-to-3d`, `hitem3d/hi3d/v3.0/image-to-3d` & `/multi-view-to-3d`, `fal-ai/meshy/v6/image-to-3d`, Tripo3D `v3.1-20260211` |
| `model-3d` | In-game 3D props / characters (concept -> image-to-3D or text-to-3D -> rig/animate/convert) | `跳跃叠月饼`, `7个3D小人`, `wanxin-photobooth/AR` | `concept`: fal.ai (`nano-banana-2/edit`, `google/nano-banana-3/edit`, `google/nano-banana-3`, `gpt-image-2.6`, `gpt-image-2/edit`) / RunningHub / Volcengine<br>`image_to_3d`: fal.ai `hunyuan3d-v3` / `hunyuan-3d/v3.6` / `meshy/v7.5` (single & multi-image) / `tripo3d/h3.5` (single & multiview) / `hitem3d/hi3d/v3.0` (single & multi-view) / `meshy/v6`, Tripo3D `v3.1-20260211`<br>`text_to_3d`: Tripo3D `v3.1-20260211`, fal.ai `meshy/v7.5/text-to-3d` / `tripo3d/h3.5/text-to-3d` / `hunyuan-3d/v3.6/text-to-3d` / Meshy v6 / Hunyuan3D v3.1 Pro, Meshy, Hunyuan 3D 3.1<br>`rig` (humanoid): Tripo3D `v1.0`, Meshy, fal.ai `fal-ai/meshy/rigging` (fingers + UE5/Unity/Mixamo/Rigify templates) / `hyper3d/rigging`, Hunyuan<br>`rig_creature` (animal/creature): Tripo3D `v2.5` (default), fal.ai `hyper3d/rigging` (quadruped/bird/dragon/kaiju/custom), Hunyuan<br>`animate`: Tripo3D `animations/retarget`, Meshy, fal.ai `meshy/rigging/multi-animation` / `hyper3d/rigging` / `fal-ai/hunyuan-motion`, Hunyuan<br>`convert`: Tripo3D `models/convert`, Meshy, fal.ai `tripo3d/tripo/remesh`, Hunyuan |
| `skybox` | Equirectangular game sky / HDRI panorama | `3D/image-blaster/worlds`, `压感跑酷`, `体感迷宫`, `霓虹骑行` | `image`: fal.ai `fal-ai/nano-banana-2` (default, wide ratio `21:9`), `google/nano-banana-3` (up to 8K), `google/nano-banana-3/edit`, `openai/gpt-image-2.6/{flare\|sunburst}/text-to-image` & `flare/edit`, `openai/gpt-image-2`, `fal-ai/nano-banana-2/edit`; RunningHub `rhart-image-n-nb21-official-text-to-image` (`rhart-image-n-nb21-official/text-to-image`, `1k`/`2k`/`4k`, `21:9`/`4:1`/`8:1`, `thinkingLevel`) |
| `video` | Promo trailers, cutscenes, standby loops, video editing & extension, and video-to-image synthesis | Kiosk standby videos, game trailers, intro/outro cutscenes, interactive video | `generate`: Volcengine `doubao-seedance-2-5-260628` (default), `doubao-seedance-2-5-flash-261115`, `doubao-seedance-2-0-260128`, `doubao-seedance-2-0-fast-260128`, `doubao-seedance-2-0-mini-260615`; fal.ai `kling/v4/{text-to-video\|image-to-video\|reference-to-video\|video-to-video/edit}` (720p–4K HDR, 3–30s, multi-prompt & native audio), `alibaba/happy-wan/prime/{text-to-video\|image-to-video\|reference-to-video\|edit-video\|extend-video}` (480p–1080p + audio)<br>`video_to_image`: fal.ai `google/nano-banana-3/video-to-image` (default — generate images/posters from direct video or YouTube URLs) |

See [use-cases.md](references/use-cases.md) for multi-step workflow recipes.

## Project Spec Gate

**Do not draft prompts or call generation until real slot specs are read from the project.**

1. Inspect the target project: scenes, components, CSS/Canvas layout, existing assets, art docs.
2. Build a spec table (`id`, `use_case`, `step`, `source`, `size`/`aspect_ratio`, `format`, `target_path`).
3. Show the spec table to the user and wait for confirmation.
4. Only then draft prompts and manifest items.

Inspection checklist: [project-inspection.md](references/project-inspection.md)

## Prompt Approval Gate

**Do not call any paid generation command until the user explicitly approves the prompts.**

1. Draft manifest from confirmed specs (`use_case`, `step`, `prompt`, `target_path`, `size`, `format`).
2. Run `preview-manifest --format text` (batch) or present the planned provider/model + prompt in chat.
3. **Stop and wait** for explicit approval ("确认", "开始生成", "OK").
4. Run `run-manifest --confirmed` or single-item CLI commands.

## Commands

Use `python scripts/art_assets.py --help` and command-level `--help` for exact flags.

| Need | Command |
| --- | --- |
| Inspect categories, steps & active models | `list-catalog [--category <id>] [--step <id>]` |
| Generate 2D / concept / video-to-image (supports native RGBA `--background transparent`, 8K, mask/PDF/video context & multi-ref) | `generate-image --use-case <cat> [--step <step>] --prompt ... --target ... [--background auto\|transparent\|opaque] [--resolution 1K\|2K\|4K\|8K] [--thinking-level minimal\|medium\|high] [--mask-file ...] [--video-url ...]` |
| Generate direct editable layered SVG + PNG preview (fal.ai Nano Banana 3 SVG Layering) | `generate-svg --prompt ... --target out.svg [--use-case frontend-2d --step svg] [--aspect-ratio ...] [--resolution 1K\|2K\|4K\|8K] [--thinking-level minimal\|medium\|high] [--image-file ...] [--no-preview]` |
| Upscale 1–14 images to 2K / 4K / 8K (Nano Banana 3 Upsample) | `upsample-image --image-file ... --target out.png [--resolution 2K\|4K\|8K] [--output-format png\|jpeg\|webp]` |
| Generate pixel-aligned depth / 3D normal / instance segmentation map (Nano Banana 3 Dense Perception) | `dense-perception --image-file ... --task metric_depth\|surface_normals\|instance_segmentation --target out.png [--target-object ...] [--prompt ...] [--resolution 1K\|2K\|4K\|8K]` |
| Decompose concept art / poster into RGBA layers (Seedream 5.5 up to 99 layers + OCR, or Nano Banana 3 3–6 layers up to 8K) | `decompose-layers --image-file ... --target ... [--model ...] [--prompt ...] [--size auto\|1K\|1.5K\|2K] [--max-images 40 --text-recognition \| --num-layers 4 --resolution 2K]` |
| Generate animated GIF (RunningHub 2.6) | `generate-gif --prompt ... --target ... [--size 512x512] [--frame-count 9] [--frame-duration-ms 200]` |
| Generate / edit / extend video (Volcengine Seedance 2.0 / 2.5) | `generate-video --prompt ... --target ... [--resolution 480p\|720p\|1080p\|4k] [--ratio ...] [--duration 4..30\|-1] [--output-format mp4\|mov] [--task-type auto\|reference\|edit\|extend] [--draft \| --draft-task-id ...]` |
| Manage async video tasks (`get`/`list`/`delete`/`download`) | `video-task --action <get\|list\|delete\|download> [--task-id ...] [--target ...]` |
| Remove background / cutout (supports Nano Banana 3 Segment multi-object & visual markup) | `remove-background --image-file ... --target ... [--use-case frontend-2d --step cutout] [--cutout-provider ...] [--model google/nano-banana-3/segment --object ... --placement original\|centered]` |
| Generate 3D model (text or image) | `generate-3d --use-case <scene-3d\|model-3d> [--step <image_to_3d\|text_to_3d>] [--image-file ... \| --prompt ...] --target ...` |
| Rig / animate / convert 3D | `rig`, `animate`, `convert` |
| Validate / preview / run manifest | `validate-manifest`, `preview-manifest --format text`, `run-manifest --confirmed` |
| Fallback web config UI | `config-ui` |

## Configuration

- Shared config file: `%USERPROFILE%/.generate-art-assets/config.json`
- Electron desktop config app: `desktop/` (`npm run dev` or `npm run build && npm run preview`). See [desktop-app.md](references/desktop-app.md).
- Never put API keys in a repository, generated manifest, frontend bundle, or logs.

## References

- Use-case categories & pipelines: [use-cases.md](references/use-cases.md)
- Electron desktop config app: [desktop-app.md](references/desktop-app.md)
- Project inspection (sizes, paths): [project-inspection.md](references/project-inspection.md)
- Image & GIF routing rules: [image-routing.md](references/image-routing.md)
- Seedance 2.0 / 2.5 video generation & prompting guide: [video-generation.md](references/video-generation.md)
- Model request fields, ratios, and pixel limits for other software: [model-integration.md](references/model-integration.md)
- API endpoints & auth: [api-reference.md](references/api-reference.md)
- Manifest schema: [manifest.md](references/manifest.md)
- Project workflows: [project-workflows.md](references/project-workflows.md)
- Git ignore: [gitignore.md](references/gitignore.md)
