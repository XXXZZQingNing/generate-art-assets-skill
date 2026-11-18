---
name: generate-art-assets
description: Generate game and frontend art assets with AI APIs via use-case-based routing (frontend-2d, concept-art, scene-3d, model-3d). Use when an agent needs to inspect a project's art slots, create or run an art asset manifest, generate 2D/UI images or GIFs (RunningHub Image 2.5/2.6 or Volcengine Seedream), generate scene/model concept art (fal.ai), remove backgrounds (Koukoutu / RunningHub / fal.ai / PicWish), or generate/rig/animate/convert 3D models (fal.ai Hunyuan3D v3 / Meshy v6, Tripo3D, direct Meshy / Hunyuan 3D).
---

# Generate Art Assets

## Overview

Turn project art slots into generated files via `scripts/art_assets.py`.

**Division of responsibility:**
- **The human** uses the Electron desktop config app (`desktop/`) to configure API keys and choose **which model** each use-case step uses (saved in `%USERPROFILE%/.generate-art-assets/config.json` under `use_cases`).
- **The AI** inspects the target project, classifies each slot into one of the **4 use-case categories** (`frontend-2d`, `concept-art`, `scene-3d`, `model-3d`), decides `target_path`, `size` / `aspect_ratio`, `format`, and writes the prompt. Do not hardcode a model when `--use-case` / manifest `use_case` can honor the user's configured model choice.

## 4 Use-Case Categories (`catalog.json`)

Inspect the active model choices at any time with:

```bash
python scripts/art_assets.py list-catalog
```

| Category (`use_case`) | Purpose | Typical Projects | Steps (`step`) & Selectable Models |
| --- | --- | --- | --- |
| `frontend-2d` | Kiosk / web UI images, posters, sprites, icons, animated GIFs, cutouts | `AR动漫连拍`, `yycsi.cloud主站页面`, `云环境备案部署/web`, `击鼓纳福`, `真2D压感跑酷`, `标准发布/*` | `image`: RunningHub Image 2.5 (`flare/edit`, `sunburst/edit`, `flare/image-to-image`, `dola-seedream-5.0-flash`) and Image 2.6 (`rhart-image-g-2.6-official-token-flare-edit`, still image), Volcengine (`doubao-seedream-4.5` / `4.0` / `5.0-lite` / `5.0-pro` / `5.0-flash`), APIYI (`gpt-image-2.5-flare`)<br>`gif`: RunningHub Image 2.6 (`rhart-image-g-2.6-official-token-flare-edit`)<br>`cutout`: Koukoutu (`background-removal`, `stamp-background-removal`), RunningHub AI-app, fal.ai (`fal-ai/birefnet/v2`, `fal-ai/bria/background/remove`), PicWish |
| `concept-art` | Scene concept plates & 3D-model reference sheets (image-blaster flow) | `3D/image-blaster/source`, `体感迷宫/art`, `7个3D小人/art/references`, `AI风格模板大全` | `image`: fal.ai `fal-ai/nano-banana-2/edit` (default), `openai/gpt-image-2/edit`, or `wildcard` |
| `scene-3d` | In-game 3D scene assets (concept plate -> image-to-3D) | `3D/image-blaster/worlds`, `压感跑酷/场地`, `2D压感跑酷/场地`, `3dgs` | `concept`: fal.ai `fal-ai/nano-banana-2/edit`, `openai/gpt-image-2/edit`<br>`image_to_3d`: fal.ai `fal-ai/hunyuan3d-v3/image-to-3d` (default), `fal-ai/meshy/v6/image-to-3d`, Tripo3D `v3.1-20260211` |
| `model-3d` | In-game 3D props / characters (concept -> image-to-3D or text-to-3D -> rig/animate/convert) | `跳跃叠月饼`, `7个3D小人`, `wanxin-photobooth/AR` | `concept`: fal.ai / RunningHub / Volcengine<br>`image_to_3d`: fal.ai `hunyuan3d-v3` / `meshy/v6`, Tripo3D `v3.1-20260211`<br>`text_to_3d`: Tripo3D `v3.1-20260211`, fal.ai Meshy v6 / Hunyuan3D v3.1 Pro, Meshy, Hunyuan 3D 3.1<br>`rig` (humanoid): Tripo3D `v1.0`, Meshy, fal.ai `fal-ai/meshy/rigging`, Hunyuan<br>`rig_creature` (animal/creature): Tripo3D `v2.5` (default), Hunyuan<br>`animate`: Tripo3D `animations/retarget`, Meshy, fal.ai `meshy/rigging/multi-animation` / `fal-ai/hunyuan-motion`, Hunyuan<br>`convert`: Tripo3D `models/convert`, Meshy, fal.ai `tripo3d/tripo/remesh`, Hunyuan |
| `skybox` | Equirectangular game sky / HDRI panorama | `3D/image-blaster/worlds`, `压感跑酷`, `体感迷宫`, `霓虹骑行` | `image`: fal.ai `fal-ai/nano-banana-2` (default, wide ratio `21:9`), `openai/gpt-image-2`, `fal-ai/nano-banana-2/edit` |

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
| Generate 2D / concept image | `generate-image --use-case <cat> [--step <step>] --prompt ... --target ...` |
| Generate animated GIF (RunningHub 2.6) | `generate-gif --prompt ... --target ... [--size 512x512] [--frame-count 9] [--frame-duration-ms 200]` |
| Remove background / cutout | `remove-background --image-file ... --target ... [--use-case frontend-2d --step cutout] [--cutout-provider ...]` |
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
- Model request fields, ratios, and pixel limits for other software: [model-integration.md](references/model-integration.md)
- API endpoints & auth: [api-reference.md](references/api-reference.md)
- Manifest schema: [manifest.md](references/manifest.md)
- Project workflows: [project-workflows.md](references/project-workflows.md)
- Git ignore: [gitignore.md](references/gitignore.md)
