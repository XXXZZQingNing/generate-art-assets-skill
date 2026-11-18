# Use-Case Categories & Workflows

`catalog.json` at the skill root defines four top-level use-case categories. Each category is a pipeline of steps, and each step has a candidate list of models.

- **Human:** picks which model each step uses in the Electron desktop app (`desktop/`). Choices are saved in `%USERPROFILE%/.generate-art-assets/config.json` under `use_cases.<category>.<step> = { provider, model }`.
- **AI:** inspects the project, selects `use_case` and `step`, and decides `prompt`, `size` / `aspect_ratio`, `output_format`, and `target_path`.

Run `python scripts/art_assets.py list-catalog` to see every category, step, candidate model, and the user's currently active selection.

---

## 1. `frontend-2d` — 前端 / 普通 2D 图片

Used for kiosk UI screens, buttons, banners, posters, sprites, and animated GIFs (`AR动漫连拍`, `yycsi.cloud主站页面`, `云环境备案部署/web`, `击鼓纳福`, `真2D压感跑酷`, `标准发布/*`).

### Steps

1. **`image` (required)** — 2D image generation
   - RunningHub (`runninghub`):
     - `rhart-image-g-2.5-official-token-flare-edit` (default)
     - `rhart-image-g-2.6-official-token-flare-edit` (still image; uses `size`, not `resolution` / `aspectRatio`)
     - `rhart-image-g-2.5-official-token-sunburst-edit`
     - `rhart-image-g-2.5-flare-image-to-image`
     - `dola-seedream-5.0-flash-image-to-image`
   - Volcengine Ark (`volcengine`):
     - `doubao-seedream-4-5-251128` (`seedream-4.5`)
     - `doubao-seedream-4-0-250828` (`seedream-4.0`)
     - `doubao-seedream-5-0-lite-260128` (`seedream-5.0-lite`)
     - `doubao-seedream-5-0-pro-260628` (`seedream-5.0-pro`)
     - `doubao-seedream-5-0-flash-260915` (`seedream-5.0-flash`)
   - APIYI (`apiyi`): `gpt-image-2.5-flare`
2. **`gif` (optional)** — animated GIF generation
   - RunningHub `rhart-image-g-2.6-official-token-flare-edit` (`outputFormat: "gif"`, supports `size` such as `512x512` or `960x960`, `frameCount` 2–16, `frameDurationMs` 20–2000).
3. **`cutout` (optional)** — background removal
   - `koukoutu`: `background-removal` (default), `stamp-background-removal`
   - `runninghub`: `runninghub-cutout` (AI-app `1873566699474571266`)
   - `fal`: `fal-ai/birefnet/v2`, `fal-ai/bria/background/remove`
   - `picwish`: `picwish-segmentation`

---

## 2. `concept-art` — 概念图（场景 / 模型概念）

Used for scene plates, style frames, and centered 3D object reference images following the `D:\26-9-7\3D\image-blaster` fal.ai workflow (`3D/image-blaster/source`, `体感迷宫/art`, `7个3D小人/art/references`, `AI风格模板大全`).

### Steps

1. **`image` (required)** — fal.ai queue generation/edit
   - `fal-ai/nano-banana-2/edit` (default)
   - `openai/gpt-image-2/edit`
   - `wildcard` (requires explicit user-confirmed fal endpoint via `falai.wildcard`)

---

## 3. `scene-3d` — 3D 游戏场景资源

Used for in-game 3D scene/venue props (`3D/image-blaster/worlds`, `压感跑酷/场地`, `2D压感跑酷/场地`, `3dgs`).

### Steps

1. **`concept` (required)** — generate or clean a centered reference PNG via fal.ai (`fal-ai/nano-banana-2/edit` or `openai/gpt-image-2/edit`).
2. **`image_to_3d` (required)** — convert the concept PNG into a 3D GLB mesh:
   - `fal`: `fal-ai/hunyuan3d-v3/image-to-3d` (default), `fal-ai/meshy/v6/image-to-3d`
   - `tripo`: `v3.1-20260211` (`POST /v3/generation/image-to-model`)

---

## 4. `model-3d` — 3D 模型资源

Used for standalone in-game 3D characters, props, and AR models (`跳跃叠月饼`, `7个3D小人`, `wanxin-photobooth/AR`).

### Steps

1. **`concept` (optional)** — generate a clean 1:1 front/3-quarter reference image on a plain background (`fal`, `runninghub`, or `volcengine`).
2. **`image_to_3d` (optional)** — convert the reference image to 3D (`fal` Hunyuan3D v3 / Meshy v6, or `tripo` `v3.1-20260211`).
3. **`text_to_3d` (optional)** — direct text-to-3D when no concept image is used (`tripo` `v3.1-20260211`, fal.ai `fal-ai/meshy/v6/text-to-3d` or `fal-ai/hunyuan-3d/v3.1/pro/text-to-3d`, direct `meshy`, or `hunyuan3d` `3.1`).
4. **`rig` (optional)** — humanoid / biped rigging (`tripo` `v1.0-20240301`, `meshy`, fal.ai `fal-ai/meshy/rigging`, or `hunyuan3d`).
5. **`rig_creature` (optional)** — non-humanoid / animal / creature rigging (`tripo` `v2.5-20260210` default, or `hunyuan3d`). The AI picks `step: "rig"` for humanoid characters and `step: "rig_creature"` for four-legged / winged / creature meshes.
6. **`animate` (optional)** — motion (`tripo` `animations/retarget`, `meshy`, fal.ai `meshy/rigging/multi-animation` or `fal-ai/hunyuan-motion`, or `hunyuan3d`).
7. **`convert` (optional)** — remesh / format export (`tripo` `models/convert` GLTF/FBX/USDZ/OBJ/STL, `meshy`, fal.ai `tripo3d/tripo/remesh`, or `hunyuan3d`).

---

## 5. `skybox` — 天空盒

Equirectangular panorama for in-game skies (`3D/image-blaster/worlds`, `压感跑酷`, `体感迷宫`, `霓虹骑行`). Always fal.ai.

- `fal-ai/nano-banana-2` (default). Prompt should describe a seamless 360 panorama. The model has no `2:1` preset, so the request uses `21:9` unless the AI passes another legal ratio.
- `openai/gpt-image-2`
- `fal-ai/nano-banana-2/edit` when expanding an existing plate into a skybox.
