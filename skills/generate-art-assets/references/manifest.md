# Manifest

Use a manifest when generating more than one asset. Every `size`, `format`, and `target_path` must come from **inspected project specs** — see [project-inspection.md](project-inspection.md). Paths are relative to `--output-root`.

**Gates before API calls:**
1. Inspect project → show spec table → user confirms dimensions/paths
2. `preview-manifest --format text` → user confirms prompts
3. `run-manifest --confirmed`

## Shape

```json
{
  "items": [
    {
      "id": "menu-bg",
      "type": "image",
      "prompt": "Sunset ocean surf game menu background, 16:9, no text",
      "target_path": "Assets/_Surf/UI/Sprites/UI_Menu_BG.png",
      "size": "1920x1080",
      "format": "png"
    },
    {
      "id": "ui-logo",
      "type": "ui-sprite",
      "prompt": "SUNSET SURF logo, tropical wave typography, transparent background",
      "target_path": "Assets/_Surf/UI/Sprites/UI_Logo_SunsetSurf.png",
      "size": "1024x512",
      "format": "png",
      "postprocess": ["remove-background"]
    },
    {
      "id": "btn-normal",
      "type": "ui-sprite",
      "prompt": "Rounded orange game button, 9-slice friendly borders",
      "target_path": "Assets/_Surf/UI/Sprites/UI_Btn_Normal.png",
      "size": "520x90",
      "format": "png",
      "postprocess": ["remove-background"],
      "provider_options": { "model": "gpt-image-2" }
    }
  ]
}
```

First item uses default Nano Banana. Third item uses `gpt-image-2` for exact pixel dimensions. See [image-routing.md](image-routing.md).

## Item Fields

| Field | Required | Notes |
| --- | --- | --- |
| `id` | yes | Stable short identifier for metadata and review |
| `type` | yes | `image`, `cutout`, `texture`, `ui-sprite`, `model-3d`, `rig`, `animation`, `convert` |
| `target_path` | yes | Output path relative to output root |
| `prompt` | for generated image/model types | Concise art direction and production constraints |
| `size` | recommended for images | Drives Nano ratio/resolution or gpt-image-2 pixels |
| `format` | no | `png`, `jpeg`, `webp` |
| `postprocess` | no | e.g. `remove-background` |
| `provider_options` | no | `model`, `image_size`, `aspect_ratio`, `fallback_model`, `ai_model`, `target_formats`, … |

## Common Overrides

| Asset need | Manifest fields |
| --- | --- |
| Image model | `provider_options.model` — default Nano; `gpt-image-2` for exact pixels |
| Nano resolution | `provider_options.image_size` (`1K` / `2K` / `4K`) |
| Nano aspect ratio | `provider_options.aspect_ratio` |
| Irregular ratio fallback | automatic; override with `provider_options.fallback_model` |
| Meshy model / formats | `provider_options.ai_model`, `provider_options.target_formats` |
| Batch output dir | CLI `run-manifest --output-root <dir>` |

## Guidance

- Complete [project-inspection.md](project-inspection.md) before writing items; cite the spec source per slot when presenting to the user.
- Prefer small batches for expensive providers; hero assets first.
- Keep `metadata.jsonl` with outputs (provider, model, task IDs, paths, prompt hash).
- Do not store API keys in the manifest.
