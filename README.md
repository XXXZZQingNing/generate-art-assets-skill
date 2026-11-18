# Generate Art Assets Skill

`generate-art-assets` is a Codex skill for turning real project art slots into AI-generated game and web assets. It helps Codex inspect Unity, Three.js, and web projects, draft an asset manifest, preview prompts for approval, then generate images, UI sprites, cutouts, textures, and 3D models through the bundled CLI.

The installable skill lives at:

```text
skills/generate-art-assets
```

## Requirements

- Codex with custom skill support.
- Python 3.10 or newer.
- API keys only for the providers you plan to use:
  - APIYI for image generation. The default model is `gpt-image-2.5-flare` at 3:4 (`1536x2048`) when a call does not set `size`.
  - Koukoutu for background removal.
  - Tencent Hunyuan 3D for the default 3D generation, rigging, text-to-motion, and conversion path.
  - Meshy as an optional fallback 3D provider.

API keys are stored in the user's home directory by the configuration UI. Do not commit local config files, manifests with secrets, generated batches, or `metadata.jsonl`.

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

## First Run

From the installed skill directory, open the configuration UI:

```powershell
python scripts/art_assets.py config-ui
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

Generate a 3D model with the default Hunyuan 3D backend:

```powershell
python scripts/art_assets.py generate-3d --prompt "Stylized low-poly surfboard prop" --target .\GeneratedArt\surfboard.glb --target-formats glb,fbx
```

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
python C:\Users\15815\.codex\skills\.system\skill-creator\scripts\quick_validate.py skills\generate-art-assets
```

## License

MIT
