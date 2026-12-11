# Use-Case Categories & Workflows

`catalog.json` at the skill root defines top-level use-case categories (`frontend-2d`, `concept-art`, `scene-3d`, `model-3d`, `skybox`, `video`). Each category is a pipeline of steps, and each step has a candidate list of models.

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
     - `doubao-seedream-5-5-261028` (`seedream-5.5` — native RGBA text/multi-ref generation, multi-round editing, up to `2880x2880` / `3840x2160`)
   - fal.ai (`fal`):
     - `google/nano-banana-3` (text-to-image, native RGBA transparent PNG, 1K–8K, hex color & font control, extreme ratios up to 8:1/1:8, web/image search grounding)
     - `google/nano-banana-3/edit` (multi-ref editing, binary PNG `mask_url` local editing, PDF/video context, consistent multi-turn edits, native RGBA, 1K–8K)
     - `openai/gpt-image-2.6/flare/text-to-image`, `openai/gpt-image-2.6/flare/edit`, `openai/gpt-image-2.6/sunburst/text-to-image`, `openai/gpt-image-2.6/sunburst/edit` (native RGBA, quality `low`–`max`, `reasoning_effort`, mask/markup edit, up to 16 reference images)
   - APIYI (`apiyi`): `gpt-image-2.5-flare`
2. **`svg` (optional)** — direct editable layered SVG generation
   - fal.ai `google/nano-banana-3/svg-layering` (default): directly outputs a self-contained editable layered `.svg` with named groups and live editable text alongside a flattened `.preview.png`.
   - fal.ai `openai/gpt-image-2.6/flare/text-to-image` (`output_format: "svg"`, optional `svg_model`).
3. **`gif` (optional)** — animated GIF generation
   - RunningHub `rhart-image-g-2.6-official-token-flare-edit` (default; `outputFormat: "gif"`, supports `size` such as `512x512` or `960x960`, `frameCount` 2–16, `frameDurationMs` 20–2000).
   - fal.ai `openai/gpt-image-2.6/flare/text-to-image` and `openai/gpt-image-2.6/flare/edit` (`output_format: "gif"`, `frame_count`, `frame_duration_ms`).
4. **`cutout` (optional)** — background removal / multi-object segmentation
   - `koukoutu`: `background-removal` (default), `stamp-background-removal`
   - `runninghub`: `runninghub-cutout` (AI-app `1873566699474571266`)
   - `fal`: `fal-ai/birefnet/v2`, `bria/rmbg-3` (RMBG-3.0, optional text `prompt` for guided removal), `fal-ai/bria/background/remove`, `google/nano-banana-3/segment` (text/visual-markup multi-object extraction onto RGBA PNGs, `placement: original|centered`, up to 8K)
   - `picwish`: `picwish-segmentation`
5. **`layer_decomposition` (optional)** — poster / UI / sticker layer decomposition + rich-text OCR
   - Volcengine Ark `doubao-seedream-5-5-261028` (default, 1 base + up to 99 RGBA layers, `max_images` 2–100, `text_recognition` OCR), `doubao-seedream-5-0-pro-260628`, `doubao-seedream-5-0-flash-260915`.
   - fal.ai `google/nano-banana-3/layer-decomposition` (3–6 full-canvas registered PNG layers: Layer 0 inpainted background + transparent RGBA foregrounds, optional per-layer descriptions, up to 8K).
6. **`upsample` (optional)** — super-resolution upscaling
   - fal.ai `google/nano-banana-3/upsample` (default): upscales 1–14 images to `2K`, `4K`, or `8K` (`8K` requires at least `2K` input) while preserving composition and aspect ratio.

---

## 2. `concept-art` — 概念图（场景 / 模型概念）

Used for scene plates, style frames, centered 3D object reference images, layered SVG posters/diagrams, RGBA layer decomposition, 8K upsampling, and dense perception maps (`3D/image-blaster/source`, `体感迷宫/art`, `7个3D小人/art/references`, `AI风格模板大全`).

### Steps

1. **`image` (required)** — concept art generation/edit
   - `fal-ai/nano-banana-2/edit` (default)
   - `google/nano-banana-3/edit` (multi-turn consistency, binary PNG mask editing, native RGBA, PDF/video context, up to 8K)
   - `google/nano-banana-3` (text-to-image, native RGBA, up to 8K)
   - `openai/gpt-image-2/edit`
   - `doubao-seedream-5-5-261028` (Volcengine Seedream 5.5 — native RGBA transparent background & multi-round editing)
   - `wildcard` (requires explicit user-confirmed fal endpoint via `falai.wildcard`)
2. **`svg` (optional)** — direct editable layered SVG generation (`google/nano-banana-3/svg-layering`)
3. **`layer_decomposition` (optional)** — split game concept art into 1 base plate + independent transparent PNG layers
   - Volcengine Ark `doubao-seedream-5-5-261028` (default, up to 99 layers + rich-text OCR), `5-0-pro`, `5-0-flash`.
   - fal.ai `google/nano-banana-3/layer-decomposition` (3–6 full-canvas registered PNG layers up to 8K, outputs identical `base.png`, `layer_01.png..layer_0N.png`, `layers.json`, and `preview.html`).
4. **`upsample` (optional)** — upscale concept art to `2K` / `4K` / `8K` (`google/nano-banana-3/upsample`).
5. **`dense_perception` (optional)** — generate pixel-aligned lossless PNG maps (`google/nano-banana-3/dense-perception`) for:
   - `metric_depth` (monocular metric depth map)
   - `surface_normals` (camera-space 3D RGB normal map)
   - `instance_segmentation` (flat-color instance masks with optional `--target-object`)

---

## 3. `scene-3d` — 3D 游戏场景资源

Used for in-game 3D scene/venue props (`3D/image-blaster/worlds`, `压感跑酷/场地`, `2D压感跑酷/场地`, `3dgs`).

### Steps

1. **`concept` (required)** — generate or clean a centered reference PNG via fal.ai (`fal-ai/nano-banana-2/edit`, `google/nano-banana-3/edit`, `google/nano-banana-3`, `openai/gpt-image-2.6/{flare|sunburst}/edit`, `openai/gpt-image-2.6/flare/text-to-image`, `openai/gpt-image-2/edit`, or Volcengine Seedream 5.5).
2. **`image_to_3d` (required)** — convert the concept PNG into a 3D GLB mesh:
   - `fal`: `fal-ai/hunyuan3d-v3/image-to-3d` (default), `hunyuan-3d/v3.6/image-to-3d`, `meshy/v7.5/image-to-3d`, `meshy/v7.5/multi-image-to-3d`, `tripo3d/h3.5/image-to-3d`, `tripo3d/h3.5/multiview-to-3d`, `hitem3d/hi3d/v3.0/image-to-3d`, `hitem3d/hi3d/v3.0/multi-view-to-3d`, `fal-ai/meshy/v6/image-to-3d`
   - `tripo`: `v3.1-20260211` (`POST /v3/generation/image-to-model`)

---

## 4. `model-3d` — 3D 模型资源

Used for standalone in-game 3D characters, props, and AR models (`跳跃叠月饼`, `7个3D小人`, `wanxin-photobooth/AR`).

### Steps

1. **`concept` (optional)** — generate a clean 1:1 front/3-quarter reference image on a plain background (`fal`, `runninghub`, or `volcengine`).
2. **`image_to_3d` (optional)** — convert the reference image(s) to 3D (`fal` Hunyuan3D v3 / Hunyuan3D v3.6 / Meshy v7.5 single & multi-image / Tripo H3.5 single & multiview / Hi3D v3.0 single & multi-view / Meshy v6, or `tripo` `v3.1-20260211`).
3. **`text_to_3d` (optional)** — direct text-to-3D when no concept image is used (`tripo` `v3.1-20260211`, fal.ai `meshy/v7.5/text-to-3d`, `tripo3d/h3.5/text-to-3d`, `hunyuan-3d/v3.6/text-to-3d`, `fal-ai/meshy/v6/text-to-3d`, or `fal-ai/hunyuan-3d/v3.1/pro/text-to-3d`, direct `meshy`, or `hunyuan3d` `3.1`).
4. **`rig` (optional)** — humanoid / biped rigging (`tripo` `v1.0-20240301`, `meshy`, fal.ai `fal-ai/meshy/rigging` with `include_fingers` + `skeleton_template` for UE5/Unity/Mixamo/Rigify, fal.ai `hyper3d/rigging`, or `hunyuan3d`).
5. **`rig_creature` (optional)** — non-humanoid / animal / creature rigging (`tripo` `v2.5-20260210` default, fal.ai `hyper3d/rigging` with `bone_template` `quadruped|bird|dragon|kaiju|custom`, or `hunyuan3d`).
6. **`animate` (optional)** — motion (`tripo` `animations/retarget`, `meshy`, fal.ai `meshy/rigging/multi-animation`, fal.ai `hyper3d/rigging` with `animation_presets`/`animation_urls`, `fal-ai/hunyuan-motion`, or `hunyuan3d`).
7. **`convert` (optional)** — remesh / format export (`tripo` `models/convert` GLTF/FBX/USDZ/OBJ/STL, `meshy`, fal.ai `tripo3d/tripo/remesh`, or `hunyuan3d`).

---

## 5. `skybox` — 天空盒

Equirectangular panorama for in-game skies (`3D/image-blaster/worlds`, `压感跑酷`, `体感迷宫`, `霓虹骑行`). Supports fal.ai and RunningHub.

- `fal-ai/nano-banana-2` (default). Prompt should describe a seamless 360 panorama. The model has no `2:1` preset, so the request uses `21:9` unless the AI passes another legal ratio.
- `google/nano-banana-3` (native 1K/2K up to 8K, supports `21:9` / `4:1` / `8:1` extreme ratios) and `google/nano-banana-3/edit`.
- `openai/gpt-image-2.6/flare/text-to-image`, `openai/gpt-image-2.6/flare/edit`, `openai/gpt-image-2.6/sunburst/text-to-image`.
- `openai/gpt-image-2`
- `fal-ai/nano-banana-2/edit` when expanding an existing plate into a skybox.
- `rhart-image-n-nb21-official-text-to-image` (RunningHub `rhart-image-n-nb21-official/text-to-image`, text-to-image only: `prompt`, `resolution` in `1k`/`2k`/`4k`, optional `aspectRatio` in `1:1`/`16:9`/`9:16`/`4:3`/`3:4`/`3:2`/`2:3`/`5:4`/`4:5`/`21:9`/`1:4`/`4:1`/`1:8`/`8:1` — defaults to `21:9` for `skybox`, optional `thinkingLevel` in `minimal`/`medium`/`high`).

---

## 6. `video` — 视频生成

Used for game trailers, cutscenes, kiosk standby loops, interactive video transitions, video editing, video extension, and video-to-image poster/keyframe generation.

### Steps

1. **`generate` (required)** — text-to-video, first/last frame, omni-reference (`@图片N` / `@视频N` / `@音频N`), video editing (`edit`), video extension (`extend`), and two-step draft upscaling:
   - Volcengine Ark (`volcengine`):
     - `doubao-seedance-2-5-260628` (default): 480p / 720p / 1080p (10bit) / 4K (10bit), 4–30s or `-1`, `mp4` / `mov`, up to 30 images + 10 videos + 10 audios, pure-audio reference, and two-step `draft` mode.
     - `doubao-seedance-2-5-flash-261115`: 480p / 720p, 4–30s or `-1`, `mp4` / `mov`, up to 10 images + 5 videos + 5 audios.
     - `doubao-seedance-2-0-260128`: 480p / 720p / 1080p / 4K, 4–15s or `-1`, `mp4`, up to 9 images + 3 videos + 3 audios.
     - `doubao-seedance-2-0-fast-260128`: 480p / 720p, 4–15s or `-1`, `mp4`, up to 9 images + 3 videos + 3 audios.
     - `doubao-seedance-2-0-mini-260615`: 480p / 720p, 4–15s or `-1`, `mp4`, up to 9 images + 3 videos + 3 audios.
   - fal.ai (`fal`):
     - Kling 4.0: `kling/v4/text-to-video`, `kling/v4/image-to-video`, `kling/v4/reference-to-video`, `kling/v4/video-to-video/edit` (720p / 1080p / 4K, HDR for 1080p/4K, 3–30s, multi-prompt & native audio).
     - Alibaba HappyWan Prime: `alibaba/happy-wan/prime/text-to-video`, `alibaba/happy-wan/prime/image-to-video`, `alibaba/happy-wan/prime/reference-to-video`, `alibaba/happy-wan/prime/edit-video`, `alibaba/happy-wan/prime/extend-video` (480p / 720p / 1080p, native audio).
2. **`video_to_image` (optional)** — generate images / posters from a video (direct video URL/file up to 15MB or YouTube URL) + optional reference images:
   - fal.ai `google/nano-banana-3/video-to-image` (default).

See [video-generation.md](video-generation.md) for API rules, two-step draft workflow, structured prompting, and troubleshooting.
