# Project Workflows

**First:** read real slot specs from the project — [project-inspection.md](project-inspection.md). Do not generate from folder names or generic sizes alone.

## Mapping Projects to the 4 Use-Case Categories

| Use-Case (`use_case`) | Projects in Workspace | Output Conventions |
| --- | --- | --- |
| `frontend-2d` | `D:\A\AR动漫连拍`, `D:\A\yycsi.cloud主站页面`, `D:\26-9-7\云环境备案部署\web`, `D:\26-9-7\击鼓纳福`, `D:\26-9-7\真2D压感跑酷`, `D:\A通用\标准发布\*` | Use `step: "image"` (RunningHub Image 2.5 or 2.6, or Volcengine Seedream) for PNG/WebP/JPG UI, posters, and backgrounds; `step: "gif"` (RunningHub 2.6) for animated GIFs; `step: "cutout"` when transparent sprites/stickers are needed. |
| `concept-art` | `D:\26-9-7\3D\image-blaster\worlds\*\source`, `D:\26-9-7\体感迷宫\art`, `D:\26-9-7\压感跑酷\art\references`, `D:\26-9-7\AI风格模板大全` | Use `step: "image"` (fal.ai `fal-ai/nano-banana-2/edit`, `openai/gpt-image-2/edit`, or Volcengine `doubao-seedream-5-5-261028` for native RGBA / multi-round editing) for concept plates and reference sheets; use `step: "layer_decomposition"` (`decompose-layers`) to split a game concept plate into 1 base plate + up to 99 transparent PNG layers + `layers.json` + interactive `preview.html` (and optional rich-text OCR). |
| `scene-3d` | `D:\26-9-7\3D\image-blaster\worlds`, `D:\26-9-7\压感跑酷`, `D:\26-9-7\2D压感跑酷`, `D:\26-9-7\3dgs` | Two-step pipeline: `step: "concept"` (fal.ai image) -> `step: "image_to_3d"` (fal.ai Hunyuan3D v3 / v3.6 / Meshy v6 or Tripo3D `v3.1-20260211`) outputting `.glb`. |
| `model-3d` | `D:\26-9-7\跳跃叠月饼`, `D:\26-9-7\压感跑酷\7个3D小人`, `D:\A\wanxin-photobooth\resources\AR Templates` | Either `step: "concept"` + `step: "image_to_3d"`, or direct `step: "text_to_3d"` (Tripo3D, fal.ai Meshy v6 / Hunyuan3D v3.6 / v3.1, Meshy, Hunyuan3D), followed by optional `rig`, `animate`, `convert`. fal.ai choices for those steps are `fal-ai/meshy/rigging`, `meshy/rigging/multi-animation` or `fal-ai/hunyuan-motion`, and `tripo3d/tripo/remesh`. |
| `skybox` | `D:\26-9-7\3D\image-blaster\worlds`, race and maze kiosks that need a sky | `step: "image"` on fal.ai (`fal-ai/nano-banana-2`, `google/nano-banana-3`, `openai/gpt-image-2`, or `fal-ai/nano-banana-2/edit`) or RunningHub (`rhart-image-n-nb21-official-text-to-image`). Prompt a seamless 360 panorama. Default wide ratio is `21:9`. |

## Frontend / Electron + React / Three.js

- Prefer `GLB` for runtime 3D models in Three.js / React Three Fiber / 8th Wall WebAR.
- Keep 2D outputs web-friendly: PNG for transparency, WebP/JPEG for opaque backgrounds, GIF via RunningHub 2.6 when animated stickers/icons are needed.
- Store `metadata.jsonl` alongside generated batches for provenance.

## Unity (when applicable, e.g. `美术资源清单.md`)

- Prefer `FBX` for Unity import and `GLB` for web reuse.
- Keep prefab root objects, colliders, and scripts intact; replace visual meshes/materials only.
