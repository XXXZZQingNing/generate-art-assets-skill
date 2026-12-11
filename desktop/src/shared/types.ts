export interface CatalogModelEntry {
  provider: string;
  model: string;
  label: string;
  path?: string;
  variant?: string;
  kind?: string;
  rig_type?: string;
  bone_template?: string;
  app_id?: string;
  gif?: boolean;
  svg?: boolean;
  layer_decomposition?: boolean;
  skybox?: boolean;
  wildcard?: boolean;
  default?: boolean;
}

export interface CatalogStep {
  id: string;
  label: string;
  required?: boolean;
  models: CatalogModelEntry[];
}

export interface CatalogCategory {
  id: string;
  label: string;
  description: string;
  projects: string[];
  steps: CatalogStep[];
}

export interface CatalogProviderInfo {
  label: string;
  config_key: string;
  needs: string[];
}

export interface CatalogData {
  version: number;
  note?: string;
  providers: Record<string, CatalogProviderInfo>;
  categories: CatalogCategory[];
}

export interface UseCaseStepSelection {
  provider: string;
  model: string;
}

export type UseCasesBlock = Record<string, Record<string, UseCaseStepSelection>>;

export interface AppConfig {
  apiyi: {
    api_key: string;
    base_url: string;
    image_model: string;
    aspect_ratio: string;
  };
  runninghub: {
    api_key: string;
    base_url: string;
    timeout_sec: number;
    params: {
      image_transport: string;
      resolution: string;
      quality: string;
      background: string;
      output_format: string;
      frame_count: number;
      frame_duration_ms: number;
    };
  };
  volcengine: {
    api_key: string;
    base_url: string;
    params: {
      size: string;
      output_format: string;
      watermark: boolean;
      web_search: boolean;
    };
  };
  fal: {
    api_key: string;
    queue_base_url: string;
  };
  tripo: {
    api_key: string;
    base_url: string;
    model: string;
    texture: boolean;
    pbr: boolean;
    texture_quality: string;
  };
  cutout: {
    provider: string;
    koukoutu: {
      api_key: string;
      background_model: string;
    };
    picwish: {
      api_key: string;
    };
  };
  koukoutu: {
    api_key: string;
    background_model: string;
  };
  meshy: {
    api_key: string;
    base_url: string;
    ai_model: string;
    target_formats: string[];
  };
  three_d: {
    provider: string;
  };
  hunyuan3d: {
    secret_id: string;
    secret_key: string;
    region: string;
    endpoint: string;
    generation_mode: string;
    model: string;
    target_formats: string[];
    enable_pbr: boolean;
    face_count: number;
    generate_type: string;
  };
  output: {
    default_dir: string;
  };
  use_cases: UseCasesBlock;
  [extraKey: string]: unknown;
}

export interface ArtConfigApi {
  getCatalog: () => Promise<CatalogData>;
  getConfig: () => Promise<{ config: AppConfig; configPath: string }>;
  saveConfig: (config: AppConfig) => Promise<{ config: AppConfig; configPath: string }>;
  resetUseCases: () => Promise<{ config: AppConfig; configPath: string }>;
  openConfigFolder: () => Promise<void>;
}
