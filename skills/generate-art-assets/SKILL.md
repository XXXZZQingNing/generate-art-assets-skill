---
name: generate-art-assets
description: Use when filling Unity, Three.js, or web game art slots; batch-generating textures, UI sprites, cutouts, or Meshy 3D models; writing or running an art asset manifest; or when the user mentions AI game art, asset dimensions, Nano Banana, gpt-image-2, background removal, text-to-3D, or Meshy rigging.
---

# Generate Art Assets

## Overview

Turn project art slots into files via `scripts/art_assets.py`. **Inspect the live project for real sizes and paths**, write a manifest from those specs, show prompts for approval, then generate. Saved config is keys/fallbacks only — not project requirements.

## Project Spec Gate

**Do not draft prompts or call generation until real slot specs are read from the project.**

| Step | Action |
| --- | --- |
| 1 | Open the target project: scenes, prefabs, UI layout, materials, import settings, art docs |
| 2 | Build a spec table: id, slot, **source**, `size`, `format`, `target_path`, 3D bounds if relevant |
| 3 | Show the spec table to the user; wait for confirmation specs are correct |
| 4 | Only then write manifest prompts sized to those specs |

**Never:**
- Guess `1024x1024` for every asset
- Copy sizes from a doc without checking the live project when the project is available
- Generate from `美术资源清单.md` alone without verifying paths and dimensions

Inspection checklist: [project-inspection.md](references/project-inspection.md)

## Prompt Approval Gate

**Do not call any paid generation command until the user explicitly approves the prompts.**

| Step | Action |
| --- | --- |
| 1 | Draft manifest from confirmed specs (prompt, path, size, model, postprocess) |
| 2 | Run `preview-manifest --format text` (batch) or paste the same fields in chat (single item) |
| 3 | **Stop and wait** for explicit approval ("确认", "开始生成", "OK") |
| 4 | Only then run `run-manifest --confirmed` or `generate-image` / `generate-3d` |

**Never:** run `run-manifest` without `--confirmed`; skip preview; treat silence as approval.

If specs or prompts change, repeat from the relevant gate.

## When to Use

- Replacing placeholder art in Unity / web / mobile projects
- Batch images, cutouts, textures, UI sprites, or Meshy 3D from a manifest
- Single-shot generation (still requires spec check + prompt approval)

**Not for:** audio (v1 out of scope), committing API keys, or generating without project inspection.

## Workflow

```
- [ ] Keys configured once (`config-ui` if needed)
- [ ] Project inspected: real sizes, paths, import rules, style (see project-inspection.md)
- [ ] Spec table shown to user; dimensions/paths confirmed
- [ ] Manifest written from confirmed specs
- [ ] `validate-manifest` passed
- [ ] `preview-manifest --format text` shown; prompts approved
- [ ] `run-manifest --confirmed --output-root <dir>` executed
- [ ] Outputs reviewed; `metadata.jsonl` kept; assets imported safely
```

**Preview prompts:**

```bash
python scripts/art_assets.py preview-manifest art-manifest.json --output-root ./GeneratedArt --format text
```

**Generate (after spec + prompt approval):**

```bash
python scripts/art_assets.py run-manifest art-manifest.json --output-root ./GeneratedArt --confirmed
```

**Single item:** confirm real size/path from project → show prompt + spec in chat → wait for approval → `generate-image` / `generate-3d`.

## Quick Reference

| Need | Command |
| --- | --- |
| Configure keys | `config-ui` |
| Preview prompts (batch) | `preview-manifest --format text` |
| Batch generate | `run-manifest --confirmed` |
| Image / texture / UI | `generate-image` (after gates) |
| 3D | `generate-3d` (after gates) |
| Cutout | `remove-background` |

| Decision | Rule |
| --- | --- |
| `size` / `target_path` | From inspected project slot, not defaults |
| Default image model | `gemini-3-pro-image-preview` (Nano Banana) |
| Nano resolution | Auto `1K`/`2K`; irregular ratio → `gpt-image-2` at exact pixels |
| Exact pixel UI | `provider_options.model: "gpt-image-2"` or auto-fallback |
| Unity 3D | Meshy → `fbx`; web → `glb` |
| Secrets | Never in repo, manifest, frontend, or logs |

Image routing: [image-routing.md](references/image-routing.md)

## Common Mistakes

| Mistake | Fix |
| --- | --- |
| Generating without reading project specs | Inspect project first; show spec table; get confirmation |
| Uniform 1024×1024 for all UI/textures | Per-slot size from RectTransform, importer, or design |
| Art doc overrides live project silently | Prefer live project; note doc vs project deltas |
| Generating before prompt preview | `preview-manifest --format text`; wait for approval |
| Batch without `--confirmed` | CLI refuses until user approved prompts |
| Treating config as project spec | Re-decide every field from the project |

## References

- **Project inspection (sizes, paths):** [project-inspection.md](references/project-inspection.md)
- Image model routing: [image-routing.md](references/image-routing.md)
- API / retries: [api-reference.md](references/api-reference.md)
- Manifest schema: [manifest.md](references/manifest.md)
- Unity / frontend: [project-workflows.md](references/project-workflows.md)
- Git ignore: [gitignore.md](references/gitignore.md)
