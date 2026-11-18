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
      "id": "lantern-mesh",
      "type": "model-3d",
      "use_case": "scene-3d",
      "step": "image_to_3d",
      "target_path": "worlds/lantern/output/lantern.glb",
      "provider_options": { "image_file": "worlds/lantern/source/lantern-ref.png" }
    }
  ]
}
```

## Item Fields

| Field | Required | Notes |
| --- | --- | --- |
| `id` | yes | Stable short identifier for metadata and review |
| `type` | yes | `image`, `gif`, `cutout`, `texture`, `ui-sprite`, `model-3d`, `rig`, `animation`, `convert` |
| `target_path` | yes | Output path relative to output root |
| `use_case` | recommended | `frontend-2d`, `concept-art`, `scene-3d`, or `model-3d` (resolves user's chosen model from `config["use_cases"]`) |
| `step` | no | Workflow step inside `use_case` (e.g. `image`, `gif`, `cutout`, `concept`, `image_to_3d`, `text_to_3d`, `rig`, `animate`, `convert`) |
| `prompt` | for generated image/gif/model types | Concise art direction and production constraints; `model-3d` may use `provider_options.image_url` or `provider_options.image_file` instead |
| `size` | recommended for images/gifs | Legal pixels or ratio token (`3:4`, `16:9`, `512x512` for GIF, etc.) |
| `format` | no | `png`, `jpeg`, `webp`, `gif` |
| `postprocess` | no | e.g. `remove-background` |
| `provider_options` | no | Per-item overrides (`provider`, `model`, `image_url`, `image_file`, `frame_count`, `frame_duration_ms`, `aspect_ratio`, `target_formats`, etc.) |
