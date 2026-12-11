# Electron Desktop Config App

The Electron desktop app in `desktop/` is a **config-only** visual interface for humans to:

1. Select **which AI model** each workflow step of each use-case category (`frontend-2d`, `concept-art`, `scene-3d`, `model-3d`, `skybox`, `video`) uses.
2. Enter and manage API keys for RunningHub, Volcengine Ark, fal.ai, Tripo3D, Koukoutu, PicWish, Meshy, Tencent Hunyuan 3D, and APIYI.
3. Configure default output directory, default cutout provider, and provider base URLs / timeouts.

It reads and writes the exact same `%USERPROFILE%/.generate-art-assets/config.json` (plus `.bak` backup) consumed by `scripts/art_assets.py`.

## Commands

From `desktop/`:

```bash
# Install dependencies (first time)
npm install

# Sync catalog.json from skills/generate-art-assets/catalog.json and launch in dev mode
npm run dev

# Typecheck and build production bundles into desktop/out/
npm run typecheck
npm run build

# Launch built Electron app
npm run preview

# Package standalone portable Windows .exe into desktop/dist/
npm run dist:win
```

## Architecture

- **Single source of truth:** `skills/generate-art-assets/catalog.json` is copied into `desktop/src/shared/catalog.json` automatically via `scripts/sync-catalog.mjs` (`predev` / `prebuild` / `pretypecheck`).
- **Main process (`src/main/config-store.ts`):** Loads `%USERPROFILE%/.generate-art-assets/config.json`, deep-merges onto `default_config()`, keeps `koukoutu.api_key` and `cutout.koukoutu.api_key` synchronized, validates `use_cases` entries against `catalog.json`, and writes a `.bak` backup before saving.
- **Renderer (`src/renderer/src/App.tsx`):** Three tabs:
  1. `1. 用途分类与模型选择` — cards for `frontend-2d`, `concept-art`, `scene-3d`, `model-3d`, `skybox`, `video` with project chips, key-readiness badges, and per-step model dropdowns.
  2. `2. API 密钥配置` — masked inputs with show/hide toggles for every provider.
  3. `3. 平台参数与输出目录` — output directory, default cutout provider, base URLs, timeouts, and Tripo texture quality.
