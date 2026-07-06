# Project Workflows

**First:** read real slot specs from the project — [project-inspection.md](project-inspection.md). Do not generate from folder names or generic sizes alone.

## Unity

- Prefer `FBX` for Unity import and `GLB` for web reuse.
- Keep prefab root objects, colliders, and scripts intact; replace visual meshes/materials only.
- Common folders:
  - `Assets/_Surf/Models/`
  - `Assets/_Surf/Textures/`
  - `Assets/_Surf/UI/Sprites/`
  - `Assets/_Surf/VFX/`
- UI sprites should usually be PNG. Enable Sprite import settings inside Unity after generation.
- For PBR assets, request base color, normal, roughness/smoothness, AO, and emission only when the target material actually uses them.

## Frontend / Three.js / WebXR

- Prefer `GLB` for runtime models.
- Keep image outputs web-friendly: PNG for transparency, WebP/JPEG for opaque backgrounds.
- Avoid generating UI text into small icons unless the project explicitly needs baked text.
- Store source prompts and metadata with output assets for later iteration.

## Sunset Surf Example

For the included `美术资源清单.md`, use it as a **draft**: map sections to manifest types, then **verify each size and path** against the Unity project before generating.

- `3D 模型清单` -> `model-3d` items, Meshy text-to-3D, output `fbx` and/or `glb`
- `材质与贴图清单` -> `texture` items; default Nano Banana (irregular sizes auto-fallback to `gpt-image-2`)
- `UI 美术资源` -> `ui-sprite` items; exact-pixel slots use `provider_options.model: "gpt-image-2"`, then `remove-background` when needed
- `VFX / 粒子贴图` -> `image` or `texture`, alpha-friendly art + cutout if needed

Audio is outside v1 for this skill.
