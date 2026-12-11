# Manifest

Use a manifest when generating more than one asset. Every `size`, `format`, and `target_path` must come from **inspected project specs** — see [project-inspection.md](project-inspection.md). Paths are relative to `--output-root`.

**Gates before API calls:**
1. Inspect project -> show spec table -> user confirms dimensions/paths
2. `preview-manifest --format text` -> user confirms prompts
3. `run-manifest --confirmed`

## Shape (with `use_case` and `step`)

```json
{
  "items": [
    {
      "id": "kiosk-bg",
      "type": "image",
      "use_case": "frontend-2d",
      "step": "image",
      "prompt": "Festive red and gold drum game background, vertical 9:16, no text",
      "target_path": "public/assets/bg-standby.png",
      "size": "1152x2048",
      "format": "png"
    },
    {
      "id": "brand-logo-svg",
      "type": "svg",
      "use_case": "frontend-2d",
      "step": "svg",
      "prompt": "Minimalist mid-century modern logo for a jazz festival, bold geometric saxophone silhouette, terracotta #D94E34 and navy #14213D, editable live text 'PARIS JAZZ 2026'",
      "target_path": "public/assets/logo-jazz.svg",
      "size": "2K",
      "provider_options": {
        "aspect_ratio": "1:1",
        "thinking_level": "high"
      }
    },
    {
      "id": "loading-spinner",
      "type": "gif",
      "use_case": "frontend-2d",
      "step": "gif",
      "prompt": "Cute jade rabbit bouncing loop icon, clean background",
      "target_path": "public/assets/rabbit-loop.gif",
      "size": "512x512",
      "provider_options": { "frame_count": 9, "frame_duration_ms": 160 }
    },
    {
      "id": "lantern-concept",
      "type": "image",
      "use_case": "scene-3d",
      "step": "concept",
      "prompt": "Single traditional paper lantern prop, centered on plain white background, 1:1",
      "target_path": "worlds/lantern/source/lantern-ref.png"
    },
    {
      "id": "scene-concept-layers",
      "type": "layer-decomposition",
      "use_case": "concept-art",
      "step": "layer_decomposition",
      "prompt": "将游戏概念图中的远景天空、中景建筑、前景植被、主角和道具分别拆分为独立透明图层，并自然补全底图",
      "target_path": "worlds/lantern/source/concept_layers",
      "size": "2K",
      "provider_options": {
        "image_file": "worlds/lantern/source/concept-plate.png",
        "max_images": 40,
        "text_recognition": true
      }
    },
    {
      "id": "lantern-mesh",
      "type": "model-3d",
      "use_case": "scene-3d",
      "step": "image_to_3d",
      "target_path": "worlds/lantern/output/lantern.glb",
      "provider_options": { "image_file": "worlds/lantern/source/lantern-ref.png" }
    },
    {
      "id": "standby-trailer",
      "type": "video",
      "use_case": "video",
      "step": "generate",
      "prompt": "0-4秒：【远景】灯笼古街夜景缓缓推进。<微风与远处鼓乐> 4-8秒：【特写】@图片1 的红灯笼随风轻晃，暖光洒落石板路。无字幕，无水印。",
      "target_path": "public/assets/standby-trailer.mp4",
      "format": "mp4",
      "provider_options": {
        "resolution": "1080p",
        "ratio": "16:9",
        "duration": 8,
        "reference_images": ["worlds/lantern/source/lantern-ref.png"],
        "return_last_frame": true
      }
    }
  ]
}
```

## Item Fields

| Field | Required | Notes |
| --- | --- | --- |
| `id` | yes | Stable short identifier for metadata and review |
| `type` | yes | `image`, `svg`, `gif`, `video`, `cutout`, `layer-decomposition`, `upsample`, `dense-perception`, `texture`, `ui-sprite`, `model-3d`, `rig`, `animation`, `convert` |
| `target_path` | yes | Output path relative to output root (for `svg`, `.svg` file + companion `.preview.png`; for `layer-decomposition`, output directory or `layers.json` path) |
| `use_case` | recommended | `frontend-2d`, `concept-art`, `scene-3d`, `model-3d`, `skybox`, or `video` (resolves user's chosen model from `config["use_cases"]`) |
| `step` | no | Workflow step inside `use_case` (e.g. `image`, `svg`, `gif`, `cutout`, `layer_decomposition`, `upsample`, `dense_perception`, `concept`, `image_to_3d`, `text_to_3d`, `rig`, `animate`, `convert`, `generate`, `video_to_image`) |
| `prompt` | for generated image/svg/gif/video/model types | Concise art direction and production constraints; `model-3d` / `layer-decomposition` / `upsample` / `dense-perception` may rely on `provider_options.image_url` / `image_file`, and `video` Step-2 draft upscaling may omit `prompt` when `provider_options.draft_task_id` is set |
| `size` | recommended for images/svgs/gifs | Legal pixels or ratio token (`3:4`, `16:9`, `512x512` for GIF; `1K`/`2K`/`4K`/`8K` for Nano Banana 3 / `svg` / `upsample`; `1k`/`2k`/`4k` for RunningHub NB2.1 skybox; `auto`/`1K`/`1.5K`/`2K` for Seedream `layer-decomposition`) |
| `format` | no | `png`, `jpeg`, `webp`, `svg`, `gif`, `mp4`, `mov` |
| `background` | no | `auto`, `transparent` (native RGBA on Nano Banana 3 / Seedream 5.5 / RunningHub; requires `png` on Nano Banana 3 & Seedream 5.5), `opaque` (image types only; never on `svg`, `layer-decomposition`, or `video-to-image`) |
| `postprocess` | no | e.g. `remove-background` |
| `provider_options` | no | Per-item overrides (`provider`, `model`, `image_url`, `image_file`, `image_urls`, `image_files`, `background`, `aspect_ratio`, `resolution`, `thinking_level`, `webhook_url`, `system_prompt`, `seed`, `safety_tolerance`, `mask_url`, `mask_file`, `video_url`, `video_file`, `pdf_url`, `pdf_file`, `enable_web_search`, `enable_image_search`, `save_preview`, `preview_target`, `num_layers`, `layers`, `objects`, `marked_image_url`, `marked_image_file`, `placement`, `task`, `target`, `max_images`, `text_recognition`, `frame_count`, `frame_duration_ms`, `target_formats`, and Seedance video options) |
