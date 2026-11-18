import rawCatalog from './catalog.json';
import type { AppConfig, CatalogData, CatalogModelEntry, UseCasesBlock } from './types';

export const CATALOG: CatalogData = rawCatalog as unknown as CatalogData;

export function pickDefaultModel(models: CatalogModelEntry[]): CatalogModelEntry | undefined {
  return models.find((m) => m.default) ?? models[0];
}

export function buildDefaultUseCases(catalog: CatalogData = CATALOG): UseCasesBlock {
  const block: UseCasesBlock = {};
  for (const cat of catalog.categories) {
    const steps: Record<string, { provider: string; model: string }> = {};
    for (const step of cat.steps) {
      const def = pickDefaultModel(step.models);
      if (def) {
        steps[step.id] = { provider: def.provider, model: def.model };
      }
    }
    block[cat.id] = steps;
  }
  return block;
}

export function buildDefaultConfig(defaultOutputDir = ''): AppConfig {
  return {
    apiyi: {
      api_key: '',
      base_url: 'https://api.apiyi.com',
      image_model: 'gpt-image-2.5-flare',
      aspect_ratio: '3:4',
    },
    runninghub: {
      api_key: '',
      base_url: 'https://www.runninghub.ai',
      timeout_sec: 90,
      params: {
        image_transport: 'base64',
        resolution: '2k',
        quality: 'high',
        background: 'auto',
        output_format: 'png',
        frame_count: 9,
        frame_duration_ms: 200,
      },
    },
    volcengine: {
      api_key: '',
      base_url: 'https://ark.cn-beijing.volces.com',
      params: {
        size: '2K',
        output_format: 'png',
        watermark: false,
        web_search: false,
      },
    },
    fal: {
      api_key: '',
      queue_base_url: 'https://queue.fal.run',
    },
    tripo: {
      api_key: '',
      base_url: 'https://openapi.tripo3d.ai/v3',
      model: 'v3.1-20260211',
      texture: true,
      pbr: true,
      texture_quality: 'detailed',
    },
    cutout: {
      provider: 'koukoutu',
      koukoutu: {
        api_key: '',
        background_model: 'background-removal',
      },
      picwish: {
        api_key: '',
      },
    },
    koukoutu: {
      api_key: '',
      background_model: 'background-removal',
    },
    meshy: {
      api_key: '',
      base_url: 'https://api.meshy.ai',
      ai_model: 'latest',
      target_formats: ['fbx', 'glb'],
    },
    three_d: {
      provider: 'hunyuan3d',
    },
    hunyuan3d: {
      secret_id: '',
      secret_key: '',
      region: 'ap-guangzhou',
      endpoint: 'ai3d.tencentcloudapi.com',
      generation_mode: 'pro',
      model: '3.1',
      target_formats: ['glb', 'fbx'],
      enable_pbr: true,
      face_count: 100000,
      generate_type: 'Normal',
    },
    output: {
      default_dir: defaultOutputDir,
    },
    use_cases: buildDefaultUseCases(CATALOG),
  };
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function deepMerge<T extends Record<string, unknown>>(defaults: T, values: unknown): T {
  const result: Record<string, unknown> = structuredClone(defaults);
  if (!isPlainObject(values)) {
    return result as T;
  }
  for (const [key, value] of Object.entries(values)) {
    const existing = result[key];
    if (isPlainObject(value) && isPlainObject(existing)) {
      result[key] = deepMerge(existing, value);
    } else if (value !== undefined) {
      result[key] = structuredClone(value);
    }
  }
  return result as T;
}

export function getDotted(obj: unknown, dotted: string): unknown {
  let current: unknown = obj;
  for (const part of dotted.split('.')) {
    if (!isPlainObject(current)) return undefined;
    current = current[part];
  }
  return current;
}

export function isProviderConfigured(config: AppConfig, providerId: string, catalog: CatalogData = CATALOG): boolean {
  const info = catalog.providers[providerId];
  if (!info || !info.needs?.length) return true;
  return info.needs.every((dotted) => {
    if (dotted === 'cutout.koukoutu.api_key') {
      const a = String(getDotted(config, 'cutout.koukoutu.api_key') ?? '').trim();
      const b = String(getDotted(config, 'koukoutu.api_key') ?? '').trim();
      return Boolean(a || b);
    }
    const v = getDotted(config, dotted);
    return typeof v === 'string' && v.trim().length > 0;
  });
}
