import { copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { homedir } from 'node:os';
import { dirname, join } from 'node:path';
import { buildDefaultConfig, buildDefaultUseCases, CATALOG, deepMerge } from '@shared/defaults';
import type { AppConfig } from '@shared/types';

export function resolveHomeDir(): string {
  return process.env.USERPROFILE || process.env.HOME || homedir();
}

export function resolveConfigPath(customPath?: string): string {
  if (customPath) return customPath;
  if (process.env.ART_ASSETS_CONFIG_PATH) return process.env.ART_ASSETS_CONFIG_PATH;
  return join(resolveHomeDir(), '.generate-art-assets', 'config.json');
}

export function defaultOutputDir(): string {
  return join(resolveHomeDir(), '.generate-art-assets', 'outputs');
}

function normalizeSyncedFields(config: AppConfig): AppConfig {
  const koukoutuKey = config.cutout?.koukoutu?.api_key || config.koukoutu?.api_key || '';
  const koukoutuModel =
    config.cutout?.koukoutu?.background_model || config.koukoutu?.background_model || 'background-removal';
  config.koukoutu = {
    ...config.koukoutu,
    api_key: koukoutuKey,
    background_model: koukoutuModel,
  };
  config.cutout = {
    ...config.cutout,
    koukoutu: {
      ...config.cutout?.koukoutu,
      api_key: koukoutuKey,
      background_model: koukoutuModel,
    },
  };
  // Validate every use_cases step against the catalog; fall back to catalog default if invalid.
  const defaults = buildDefaultUseCases(CATALOG);
  for (const cat of CATALOG.categories) {
    config.use_cases[cat.id] = config.use_cases[cat.id] || {};
    for (const step of cat.steps) {
      const current = config.use_cases[cat.id][step.id];
      const valid =
        current &&
        step.models.some((m) => m.provider === current.provider && m.model === current.model);
      if (!valid && defaults[cat.id]?.[step.id]) {
        config.use_cases[cat.id][step.id] = { ...defaults[cat.id][step.id] };
      }
    }
  }
  return config;
}

export function loadConfigFile(customPath?: string): { config: AppConfig; configPath: string } {
  const configPath = resolveConfigPath(customPath);
  const defaults = buildDefaultConfig(defaultOutputDir());
  if (!existsSync(configPath)) {
    return { config: normalizeSyncedFields(defaults), configPath };
  }
  const raw = readFileSync(configPath, 'utf-8').replace(/^\uFEFF/, '');
  const parsed = JSON.parse(raw) as Record<string, unknown>;
  const merged = deepMerge(defaults, parsed);
  return { config: normalizeSyncedFields(merged), configPath };
}

export function saveConfigFile(
  incoming: AppConfig,
  customPath?: string,
): { config: AppConfig; configPath: string } {
  const configPath = resolveConfigPath(customPath);
  const existing = existsSync(configPath) ? loadConfigFile(configPath).config : buildDefaultConfig(defaultOutputDir());
  const merged = normalizeSyncedFields(deepMerge(existing, incoming));

  mkdirSync(dirname(configPath), { recursive: true });
  if (existsSync(configPath)) {
    try {
      copyFileSync(configPath, `${configPath}.bak`);
    } catch {
      // ignore backup failure
    }
  }
  writeFileSync(configPath, `${JSON.stringify(merged, null, 2)}\n`, 'utf-8');
  return { config: merged, configPath };
}

export function resetUseCasesInFile(customPath?: string): { config: AppConfig; configPath: string } {
  const { config, configPath } = loadConfigFile(customPath);
  config.use_cases = buildDefaultUseCases(CATALOG);
  return saveConfigFile(config, configPath);
}
