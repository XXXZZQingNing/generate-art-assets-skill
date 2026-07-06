# Image Model Routing

The CLI picks the HTTP protocol from the model id. Both paths share `apiyi.api_key` and `apiyi.base_url`.

| Model id pattern | Protocol | Examples |
| --- | --- | --- |
| Starts with `gemini` | Gemini native (Nano Banana) | `gemini-3-pro-image-preview` (default) |
| Anything else | OpenAI Images | `gpt-image-2`, `gpt-image-1`, `seedream-*`, `flux-*` |

Override per call: `--model` or manifest `provider_options.model`.

## Nano Banana defaults

- **Resolution:** longest edge ≤1024 → `1K`; otherwise → `2K`. No auto-4K.
- **4K:** `provider_options.image_size: "4K"` on that item only.
- **Aspect ratio:** derived from `size` (e.g. `1920x1080` → `16:9`) unless `provider_options.aspect_ratio` is set.

### Supported aspect ratios

`1:1`, `2:3`, `3:2`, `3:4`, `4:3`, `4:5`, `5:4`, `9:16`, `16:9`, `21:9`

### Auto-fallback to gpt-image-2

When the configured model is Nano (`gemini-*`) and the derived ratio is **not** in the list above, the CLI sends the request to `gpt-image-2` at the exact `size` pixels instead.

- Change fallback target: `provider_options.fallback_model`
- `metadata.jsonl` records the model that actually ran

**Examples:**

| `size` | Derived ratio | Actual model |
| --- | --- | --- |
| `1024x1024` | 1:1 | Nano @ 1K |
| `1920x1080` | 16:9 | Nano @ 2K |
| `1024x512` | 2:1 ✗ | gpt-image-2 @ 1024×512 |
| `520x90` (9-slice button) | 52:9 ✗ | gpt-image-2 @ 520×90 |

For assets that always need exact pixels, set `provider_options.model: "gpt-image-2"` explicitly.

## When to override the default

| Need | Model |
| --- | --- |
| General textures, posters, Chinese text | Default Nano |
| Exact pixel UI, irregular ratios | `gpt-image-2` (or rely on auto-fallback) |
| Native transparent background | `gpt-image-1` + `background: transparent` |
| Fast/cheap drafts | `gemini-2.5-flash-image` or `gpt-image-1-mini` |

Nano does not emit transparent backgrounds. Run `remove-background` (Koukoutu) after generation for cutouts.

## Manifest examples

**Default Nano (regular ratio):**

```json
{
  "id": "menu-bg",
  "type": "image",
  "prompt": "Sunset ocean game menu, 16:9, no text",
  "target_path": "UI/Sprites/UI_Menu_BG.png",
  "size": "1920x1080",
  "format": "png"
}
```

**Exact-pixel UI (explicit gpt-image-2):**

```json
{
  "id": "btn-normal",
  "type": "ui-sprite",
  "prompt": "Rounded orange game button, 9-slice friendly",
  "target_path": "UI/Sprites/UI_Btn_Normal.png",
  "size": "520x90",
  "format": "png",
  "postprocess": ["remove-background"],
  "provider_options": { "model": "gpt-image-2" }
}
```
