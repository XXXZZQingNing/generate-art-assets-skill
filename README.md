# Generate Art Assets Skill

`generate-art-assets` is a Codex skill for turning real project art slots into AI-generated game and web assets. It helps Codex inspect Unity, Three.js, and web projects, draft an asset manifest, preview prompts for approval, then generate images, UI sprites, cutouts, textures, and 3D models through the bundled CLI.

The installable skill lives at:

```text
skills/generate-art-assets
```

## Requirements

- Codex or Cursor with custom skill support.
- Python 3.10 or newer (standard library only, no third-party Python packages required).
- Optional: Node.js 20+ only if you want to run the Electron desktop config app from source (otherwise download the prebuilt Windows `.exe` from [GitHub Releases](https://github.com/XXXZZQingNing/generate-art-assets-skill/releases)).
- API keys only for the providers you plan to use (`RunningHub`, `Volcengine Ark`, `fal.ai`, `Tripo3D`, `Koukoutu`, `PicWish`, `Meshy`, `Tencent Hunyuan 3D`, or `APIYI`).

API keys are stored in `%USERPROFILE%\.generate-art-assets\config.json` (`~/.generate-art-assets/config.json`) by the configuration UI. Do not commit local config files, manifests with secrets, generated batches, or `metadata.jsonl`.

## Install

Install this repository's skill path with Codex's GitHub skill installer:

```text
Repository: XXXZZQingNing/generate-art-assets-skill
Path: skills/generate-art-assets
```

Or install by GitHub URL:

```text
https://github.com/XXXZZQingNing/generate-art-assets-skill/tree/main/skills/generate-art-assets
```

If installing manually for Codex, copy the skill folder into your Codex skills directory:

```powershell
$dest = if ($env:CODEX_HOME) { "$env:CODEX_HOME\skills\generate-art-assets" } else { "$env:USERPROFILE\.codex\skills\generate-art-assets" }
Copy-Item -Recurse -Force .\skills\generate-art-assets $dest
```

Restart Codex after installing so the skill is discovered.

## Cursor

Cursor can use this skill too. Copy the same skill folder into your project's Cursor skills directory:

```powershell
New-Item -ItemType Directory -Force .cursor\skills | Out-Null
Copy-Item -Recurse -Force .\skills\generate-art-assets .cursor\skills\generate-art-assets
```

Reload the Cursor window so Agent can discover `generate-art-assets`.

## Model integration spec

Other software that calls these image APIs directly should follow [skills/generate-art-assets/references/model-integration.md](skills/generate-art-assets/references/model-integration.md). It lists, per model, the request fields that are actually sent, the aspect-ratio enums, the size tiers, and the custom pixel limits. That includes Image 2.6 (`size` only, no `aspectRatio`), Seedream 5.0 Pro / Flash (max `2K`, its own pixel table), and the difference between Seedream 4.0 / 4.5 / Lite.

## First Run & Desktop Config App

Recommended: use the **Electron desktop config app** (`desktop/`) to configure API keys and choose which model each use-case step (`frontend-2d`, `concept-art`, `scene-3d`, `model-3d`, `skybox`, `video`) uses.

**Option A — Prebuilt Windows `.exe` (no Node.js required):**

Download the portable Windows executable (`Art-Assets-Config-*-win-x64-portable.exe`) from [GitHub Releases](https://github.com/XXXZZQingNing/generate-art-assets-skill/releases) and double-click to launch.

**Option B — Run Electron from source:**

```powershell
cd desktop
npm install
npm run dev
```

To build a portable Windows `.exe` locally into `desktop\dist\`:

```powershell
cd desktop
npm run dist:win
```

**Option C — Fallback Python Web Config UI (legacy keys only):**

```powershell
python skills/generate-art-assets/scripts/art_assets.py config-ui
```

The skill deliberately gates paid generation:

1. Inspect the target project for real asset sizes and paths.
2. Show the slot spec table to the user for confirmation.
3. Preview manifest prompts.
4. Run generation only after explicit prompt approval.

## CLI Examples

Preview a manifest:

```powershell
python scripts/art_assets.py preview-manifest art-manifest.json --output-root .\GeneratedArt --format text
```

Run a confirmed batch:

```powershell
python scripts/art_assets.py run-manifest art-manifest.json --output-root .\GeneratedArt --confirmed
```

`run-manifest` runs up to 3 manifest items concurrently by default. Use `--max-workers 1` to force sequential execution when a provider is rate-limiting or you want the old behavior.

Generate a single image after project specs and prompt approval:

```powershell
python scripts/art_assets.py generate-image --prompt "Stylized gold coin icon" --target .\GeneratedArt\coin.png
```

That call uses the default model `gpt-image-2.5-flare` and 3:4 (`1536x2048`). Pass `--size` or `--model` when the project slot needs something else. Official sizes must be legal (16-pixel edges, about 0.65MP–8.3MP).

Generate a native RGBA transparent PNG with Volcengine Seedream 5.5 (`doubao-seedream-5-5-261028`):

```powershell
python scripts/art_assets.py generate-image --model doubao-seedream-5-5-261028 --background transparent --size 2K --prompt "Stylized crystal badge icon, transparent background" --target .\GeneratedArt\badge.png
```

Decompose a game concept plate or poster into 1 base plate + up to 99 transparent PNG layers (plus `layers.json`, rich-text OCR, and an interactive `preview.html`):

```powershell
python scripts/art_assets.py decompose-layers --image-file .\concept.png --target .\GeneratedArt\concept_layers --prompt "将前景、中景建筑、角色与道具拆分为独立透明图层，并自然补全底图" --size 2K --max-images 40 --text-recognition
```

Generate a direct, self-contained editable layered SVG (+ flat PNG preview) with fal.ai Google Nano Banana 3 (`google/nano-banana-3/svg-layering`):

```powershell
python scripts/art_assets.py generate-svg --prompt "Minimalist jazz festival poster, geometric saxophone, terracotta #D94E34 and navy #14213D, title 'PARIS JAZZ 2026'" --target .\GeneratedArt\jazz-poster.svg --aspect-ratio 3:4 --resolution 2K --thinking-level high
```

Upscale images to 4K / 8K or generate pixel-aligned depth / 3D normal / instance-segmentation maps with Nano Banana 3:

```powershell
python scripts/art_assets.py upsample-image --image-file .\poster-2k.png --target .\GeneratedArt\poster-8k.png --resolution 8K
python scripts/art_assets.py dense-perception --image-file .\concept.png --task surface_normals --target .\GeneratedArt\concept-normals.png --resolution 2K
```

Generate a 360 skybox panorama with RunningHub NB2.1 (`rhart-image-n-nb21-official-text-to-image`, `1k`/`2k`/`4k`, default `21:9` for `skybox`):

```powershell
python scripts/art_assets.py generate-image --use-case skybox --model rhart-image-n-nb21-official-text-to-image --resolution 2k --thinking-level medium --prompt "Seamless 360 equirectangular twilight desert skybox panorama, no text" --target .\GeneratedArt\skybox.png
```

Generate a 3D model with the default Hunyuan 3D backend:

```powershell
python scripts/art_assets.py generate-3d --prompt "Stylized low-poly surfboard prop" --target .\GeneratedArt\surfboard.glb --target-formats glb,fbx
```

fal.ai also offers Tencent Hy3D 3.6. Pick it in the desktop app under the image-to-3D or text-to-3D step. The ids are `hunyuan-3d/v3.6/image-to-3d` and `hunyuan-3d/v3.6/text-to-3d`. The previous Hunyuan3D v3 choice stays the default, so an existing saved config does not switch by itself.

Optional fields go in the manifest `provider_options`: `generate_type` (`Normal` for a textured mesh, `Geometry` for a white mesh), `face_count` (1000 to 2000000), `enable_pbr`, `texture_resolution` (`2k`, `4k`, or `8k`), `texture_format`, and `seamless_texture`. Text-to-3D can also set `style` to `qinghuaci`, `china_style`, `sculpture`, `cartoon`, or `cyberpunk`. A single reference image is enough. Extra camera views use `view_images`.

Use Meshy for a specific 3D item when needed:

```powershell
python scripts/art_assets.py generate-3d --provider meshy --prompt "Stylized gold coin" --target .\GeneratedArt\coin.glb --target-formats glb
```

## Test

Run the unit test suite from the repository root:

```powershell
python -m unittest discover -s skills\generate-art-assets\tests
```

Validate the skill metadata with Codex's skill creator validator:

```powershell
python -m pip install PyYAML
$codexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { "$env:USERPROFILE\.codex" }
python "$codexHome\skills\.system\skill-creator\scripts\quick_validate.py" skills\generate-art-assets
```

## License

MIT
