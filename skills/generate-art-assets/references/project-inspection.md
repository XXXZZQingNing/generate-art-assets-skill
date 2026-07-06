# Project Inspection

Read the **target project** before writing manifests or choosing `size`, `format`, `target_path`, or 3D bounds. A separate art checklist (e.g. `美术资源清单.md`) is a draft — **verify against the live project** when possible.

## Spec sources (priority)

1. **Live project:** scenes, prefabs, UI layout, import settings, scripts that reference asset paths
2. **Project art doc:** slot IDs, suggested prompts, target folders
3. **Never:** CLI default config, generic 1024×1024, or guessing from asset name alone

If live data and a doc disagree, use live data and note the delta to the user.

## What to collect per asset type

| Type | Real specs to find | Where to look |
| --- | --- | --- |
| UI sprite / image | Pixel size, aspect ratio, 9-slice borders, alpha need | Canvas Scaler, `RectTransform`, existing `Image`/`SpriteRenderer`, Figma/CSS if linked |
| Texture / PBR | Resolution, power-of-two, channels used, sRGB vs linear | Material slots, `TextureImporter`, shader (URP Lit, etc.) |
| VFX particle | Billboard size, alpha, tileable | Particle renderer, existing VFX materials |
| Sky / HDR | Panorama ratio (e.g. 2:1), format | Skybox material, volume profile |
| 3D model | Bounds (m), triangle budget, pivot, facing (+Z Unity), collider unchanged | Prefab `Visual` child, `MeshFilter`, spawn prefab docs |
| Meshy output format | `fbx` Unity, `glb` web | Target engine / import pipeline |

Record findings in a short **spec table** before drafting prompts.

## Unity checklist

- Asset root folder (e.g. `Assets/_Surf/…`) and mirror path in `target_path`
- UI: reference resolution vs canvas scale; use **designed pixel size** for generation, not scaled runtime size unless intentional
- Textures: max size per platform; normal map = DirectX normal in Unity
- Prefabs: replace mesh/material under `Visual` only; keep root collider and scripts
- Import: Sprite (2D and UI) for UI; Default/Normal map for others

## Web / Three.js checklist

- Canvas or layout CSS width/height for UI art
- `GLB` for runtime 3D; PNG/WebP rules from delivery target
- `@2x` / DPR: generate at intended **logical or physical** size — match project convention

## Present specs before prompts

Show the user a spec summary **before** `preview-manifest`:

```markdown
| id | slot | source | size | format | path |
| --- | --- | --- | --- | --- | --- |
| ui-logo | Title Image | Game.unity Canvas/Title RectTransform 1024×512 | 1024x512 | png | Assets/.../UI_Logo.png |
```

Wait for user confirmation that specs are correct, then draft prompts and run `preview-manifest --format text` for prompt approval.

## Red flags — stop and inspect

- Every item uses `1024x1024` without project evidence
- `target_path` does not exist in project tree and no folder plan was agreed
- UI button size does not match any `RectTransform` or design doc
- 3D prompt has no size/triangle guidance when prefab collider size is known
- Skipping straight from art doc to `run-manifest` without opening the project
