# Generate Art Assets Skill

`generate-art-assets` is a Codex skill for turning real project art slots into AI-generated game and web assets. It helps Codex inspect Unity, Three.js, and web projects, draft an asset manifest, preview prompts for approval, then generate images, UI sprites, cutouts, textures, and Meshy 3D models through the bundled CLI.

The installable skill lives at:

```text
skills/generate-art-assets
```

## Requirements

- Codex with custom skill support.
- Python 3.10 or newer.
- API keys only for the providers you plan to use:
  - APIYI for image generation, including Nano Banana / Gemini-compatible and OpenAI Images-compatible models.
  - Koukoutu for background removal.
  - Meshy for 3D generation, rigging, animation, and conversion.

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

Generate a single image after project specs and prompt approval:

```powershell
python scripts/art_assets.py generate-image --prompt "Stylized gold coin icon" --target .\GeneratedArt\coin.png --model gpt-image-2 --size 512x512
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
