import React, { useEffect, useState } from 'react';
import {
  buildDefaultConfig,
  buildDefaultUseCases,
  CATALOG,
  isProviderConfigured,
  pickDefaultModel,
} from '@shared/defaults';
import type { AppConfig, ArtConfigApi, CatalogData, CatalogModelEntry } from '@shared/types';

declare global {
  interface Window {
    artConfigApi?: ArtConfigApi;
  }
}

type TabId = 'use-cases' | 'keys' | 'defaults';

function encodeModelValue(provider: string, model: string): string {
  return `${provider}::${model}`;
}

function decodeModelValue(encoded: string): { provider: string; model: string } {
  const idx = encoded.indexOf('::');
  if (idx < 0) return { provider: '', model: encoded };
  return { provider: encoded.slice(0, idx), model: encoded.slice(idx + 2) };
}

interface SecretInputProps {
  label: string;
  hint?: string;
  value: string;
  placeholder?: string;
  onChange: (next: string) => void;
}

function SecretInput({ label, hint, value, placeholder, onChange }: SecretInputProps) {
  const [visible, setVisible] = useState(false);
  const configured = value.trim().length > 0;
  return (
    <div className="field">
      <label>
        <span>
          {label} {hint ? <small>({hint})</small> : null}
        </span>
        <span className={`badge ${configured ? 'ok' : 'warn'}`}>
          {configured ? '已配置' : '未填写'}
        </span>
      </label>
      <div className="secret-row">
        <input
          type={visible ? 'text' : 'password'}
          value={value}
          placeholder={placeholder ?? '输入 API Key...'}
          onChange={(e) => onChange(e.target.value)}
        />
        <button type="button" className="btn" onClick={() => setVisible((v) => !v)}>
          {visible ? '隐藏' : '显示'}
        </button>
      </div>
    </div>
  );
}

export function App() {
  const [catalog, setCatalog] = useState<CatalogData>(CATALOG);
  const [config, setConfig] = useState<AppConfig>(() => buildDefaultConfig(''));
  const [configPath, setConfigPath] = useState<string>(
    '%USERPROFILE%/.generate-art-assets/config.json',
  );
  const [activeTab, setActiveTab] = useState<TabId>('use-cases');
  const [statusText, setStatusText] = useState<string>('');
  const [dirty, setDirty] = useState<boolean>(false);

  useEffect(() => {
    const api = window.artConfigApi;
    if (!api) return;
    void Promise.all([api.getCatalog(), api.getConfig()]).then(([cat, loaded]) => {
      setCatalog(cat);
      setConfig(loaded.config);
      setConfigPath(loaded.configPath);
      setDirty(false);
    });
  }, []);

  const updateConfig = (updater: (draft: AppConfig) => void) => {
    setConfig((prev) => {
      const next = structuredClone(prev);
      updater(next);
      return next;
    });
    setDirty(true);
    setStatusText('有未保存修改');
  };

  const handleSave = async () => {
    const api = window.artConfigApi;
    if (!api) {
      setStatusText('当前运行在浏览器预览模式（无 Electron IPC）');
      return;
    }
    const saved = await api.saveConfig(config);
    setConfig(saved.config);
    setConfigPath(saved.configPath);
    setDirty(false);
    setStatusText(`已保存 (${new Date().toLocaleTimeString()})`);
  };

  const handleResetUseCases = async () => {
    const api = window.artConfigApi;
    if (api) {
      const saved = await api.resetUseCases();
      setConfig(saved.config);
      setDirty(false);
      setStatusText('已恢复默认用途模型');
    } else {
      updateConfig((d) => {
        d.use_cases = buildDefaultUseCases(catalog);
      });
    }
  };

  const selectStepModel = (catId: string, stepId: string, encoded: string) => {
    const { provider, model } = decodeModelValue(encoded);
    updateConfig((draft) => {
      draft.use_cases[catId] = draft.use_cases[catId] || {};
      draft.use_cases[catId][stepId] = { provider, model };
      if (catId === 'frontend-2d' && stepId === 'cutout') {
        draft.cutout.provider = provider;
        if (provider === 'koukoutu') {
          draft.cutout.koukoutu.background_model = model;
          draft.koukoutu.background_model = model;
        }
      }
    });
  };

  const getStepSelection = (
    catId: string,
    stepId: string,
    models: CatalogModelEntry[],
  ): { provider: string; model: string } => {
    const saved = config.use_cases?.[catId]?.[stepId];
    if (saved && models.some((m) => m.provider === saved.provider && m.model === saved.model)) {
      return saved;
    }
    const def = pickDefaultModel(models);
    return def ? { provider: def.provider, model: def.model } : { provider: '', model: '' };
  };

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-title">
          <h1>Generate Art Assets — 美术资源配置中心</h1>
          <p>
            配置文件：<code>{configPath}</code>（AI 自动决定提示词/尺寸/比例，你只需在此选择各流程使用的模型与密钥）
          </p>
        </div>
        <div className="topbar-actions">
          <span className={`status-pill ${!dirty && statusText ? 'saved' : ''}`}>
            {statusText || '已就绪'}
          </span>
          {window.artConfigApi ? (
            <button
              type="button"
              className="btn"
              onClick={() => void window.artConfigApi?.openConfigFolder()}
            >
              打开配置目录
            </button>
          ) : null}
          <button type="button" className="btn" onClick={() => void handleResetUseCases()}>
            重置默认模型
          </button>
          <button type="button" className="btn btn-primary" onClick={() => void handleSave()}>
            保存配置
          </button>
        </div>
      </header>

      <nav className="tabs">
        <button
          type="button"
          className={`tab-btn ${activeTab === 'use-cases' ? 'active' : ''}`}
          onClick={() => setActiveTab('use-cases')}
        >
          1. 用途分类与模型选择
        </button>
        <button
          type="button"
          className={`tab-btn ${activeTab === 'keys' ? 'active' : ''}`}
          onClick={() => setActiveTab('keys')}
        >
          2. API 密钥配置
        </button>
        <button
          type="button"
          className={`tab-btn ${activeTab === 'defaults' ? 'active' : ''}`}
          onClick={() => setActiveTab('defaults')}
        >
          3. 平台参数与输出目录
        </button>
      </nav>

      <main className="content">
        {activeTab === 'use-cases' ? (
          <div className="grid-cards">
            {catalog.categories.map((cat) => (
              <section key={cat.id} className="card">
                <div className="card-header">
                  <h2>{cat.label}</h2>
                  <span className="card-id">{cat.id}</span>
                </div>
                <p className="card-desc">{cat.description}</p>
                <div className="project-chips">
                  {cat.projects.map((proj) => (
                    <span key={proj} className="chip">
                      {proj}
                    </span>
                  ))}
                </div>
                <div className="step-list">
                  {cat.steps.map((step) => {
                    const selected = getStepSelection(cat.id, step.id, step.models);
                    const keyReady = isProviderConfigured(config, selected.provider, catalog);
                    const providerLabel =
                      catalog.providers[selected.provider]?.label ?? selected.provider;
                    return (
                      <div key={step.id} className="step-row">
                        <div className="step-row-header">
                          <span className="step-title">
                            {step.label}{' '}
                            <small style={{ color: 'var(--muted)' }}>
                              ({cat.id}.{step.id})
                            </small>
                          </span>
                          <div className="step-meta">
                            <span>平台：{providerLabel}</span>
                            <span className={`badge ${keyReady ? 'ok' : 'warn'}`}>
                              {keyReady ? 'Key 已配' : '待配 Key'}
                            </span>
                          </div>
                        </div>
                        <select
                          value={encodeModelValue(selected.provider, selected.model)}
                          onChange={(e) => selectStepModel(cat.id, step.id, e.target.value)}
                        >
                          {step.models.map((m) => (
                            <option
                              key={encodeModelValue(m.provider, m.model)}
                              value={encodeModelValue(m.provider, m.model)}
                            >
                              [{m.provider}] {m.label} ({m.model})
                            </option>
                          ))}
                        </select>
                      </div>
                    );
                  })}
                </div>
              </section>
            ))}
          </div>
        ) : null}

        {activeTab === 'keys' ? (
          <div className="grid-cards">
            <section className="card">
              <div className="card-header">
                <h2>2D / GIF 图像生成平台</h2>
                <span className="card-id">RunningHub & Volcengine</span>
              </div>
              <SecretInput
                label="RunningHub API Key"
                hint="Image 2.5 / Image 2.6 GIF / NB2.1 天空盒 / AI-app 抠图共用"
                value={config.runninghub.api_key}
                onChange={(v) =>
                  updateConfig((d) => {
                    d.runninghub.api_key = v;
                  })
                }
              />
              <SecretInput
                label="火山方舟 Volcengine Ark API Key"
                hint="doubao-seedream 4.0 / 4.5 / 5.0 / 5.5 & doubao-seedance 2.0 / 2.5"
                value={config.volcengine.api_key}
                onChange={(v) =>
                  updateConfig((d) => {
                    d.volcengine.api_key = v;
                  })
                }
              />
              <SecretInput
                label="APIYI API Key (可选兼容通道)"
                hint="GPT Image / Gemini"
                value={config.apiyi.api_key}
                onChange={(v) =>
                  updateConfig((d) => {
                    d.apiyi.api_key = v;
                  })
                }
              />
            </section>

            <section className="card">
              <div className="card-header">
                <h2>概念图与 3D 生成平台</h2>
                <span className="card-id">fal.ai / Tripo3D / Meshy / 混元3D</span>
              </div>
              <SecretInput
                label="fal.ai API Key (FAL_KEY)"
                hint="Nano Banana 3 / GPT Image 2.6 (图/GIF/SVG) / Bria RMBG-3.0 / Hunyuan3D v3.6 / Meshy v7.5 / Tripo H3.5 / Hi3D v3.0 / Hyper3D Rigging / Kling 4.0 / HappyWan Prime"
                value={config.fal.api_key}
                onChange={(v) =>
                  updateConfig((d) => {
                    d.fal.api_key = v;
                  })
                }
              />
              <SecretInput
                label="Tripo3D API Key"
                hint="openapi.tripo3d.ai/v3 文生3D / 图生3D"
                value={config.tripo.api_key}
                onChange={(v) =>
                  updateConfig((d) => {
                    d.tripo.api_key = v;
                  })
                }
              />
              <SecretInput
                label="Meshy API Key (直连)"
                hint="文生3D / 骨骼绑定 / 动画 / 转换"
                value={config.meshy.api_key}
                onChange={(v) =>
                  updateConfig((d) => {
                    d.meshy.api_key = v;
                  })
                }
              />
              <SecretInput
                label="腾讯混元 3D SecretId"
                hint="ai3d.tencentcloudapi.com"
                value={config.hunyuan3d.secret_id}
                onChange={(v) =>
                  updateConfig((d) => {
                    d.hunyuan3d.secret_id = v;
                  })
                }
              />
              <SecretInput
                label="腾讯混元 3D SecretKey"
                value={config.hunyuan3d.secret_key}
                onChange={(v) =>
                  updateConfig((d) => {
                    d.hunyuan3d.secret_key = v;
                  })
                }
              />
            </section>

            <section className="card">
              <div className="card-header">
                <h2>抠图 / 去背景平台</h2>
                <span className="card-id">Koukoutu & PicWish</span>
              </div>
              <SecretInput
                label="抠抠图 Koukoutu API Key"
                hint="默认去背景通道"
                value={config.cutout.koukoutu.api_key || config.koukoutu.api_key}
                onChange={(v) =>
                  updateConfig((d) => {
                    d.cutout.koukoutu.api_key = v;
                    d.koukoutu.api_key = v;
                  })
                }
              />
              <SecretInput
                label="佐糖 PicWish API Key"
                hint="techsz.aoscdn.com"
                value={config.cutout.picwish.api_key}
                onChange={(v) =>
                  updateConfig((d) => {
                    d.cutout.picwish.api_key = v;
                  })
                }
              />
            </section>
          </div>
        ) : null}

        {activeTab === 'defaults' ? (
          <div className="grid-cards">
            <section className="card">
              <div className="card-header">
                <h2>输出目录与默认抠图通道</h2>
                <span className="card-id">output & cutout</span>
              </div>
              <div className="field">
                <label>默认输出根目录 (output.default_dir)</label>
                <input
                  type="text"
                  value={config.output.default_dir}
                  onChange={(e) =>
                    updateConfig((d) => {
                      d.output.default_dir = e.target.value;
                    })
                  }
                />
              </div>
              <div className="field">
                <label>默认抠图平台 (cutout.provider)</label>
                <select
                  value={config.cutout.provider}
                  onChange={(e) =>
                    updateConfig((d) => {
                      d.cutout.provider = e.target.value;
                    })
                  }
                >
                  <option value="koukoutu">koukoutu (抠抠图)</option>
                  <option value="runninghub">runninghub (RunningHub AI-app)</option>
                  <option value="fal">fal (fal.ai BiRefNet / Bria)</option>
                  <option value="picwish">picwish (佐糖 PicWish)</option>
                </select>
              </div>
            </section>

            <section className="card">
              <div className="card-header">
                <h2>RunningHub 与火山方舟网关</h2>
                <span className="card-id">runninghub & volcengine</span>
              </div>
              <div className="field">
                <label>RunningHub Base URL</label>
                <input
                  type="text"
                  value={config.runninghub.base_url}
                  onChange={(e) =>
                    updateConfig((d) => {
                      d.runninghub.base_url = e.target.value;
                    })
                  }
                />
              </div>
              <div className="field">
                <label>RunningHub 超时（秒）</label>
                <input
                  type="number"
                  min={15}
                  max={600}
                  value={config.runninghub.timeout_sec}
                  onChange={(e) =>
                    updateConfig((d) => {
                      d.runninghub.timeout_sec = Number(e.target.value) || 90;
                    })
                  }
                />
              </div>
              <div className="field">
                <label>Volcengine Ark Base URL</label>
                <input
                  type="text"
                  value={config.volcengine.base_url}
                  onChange={(e) =>
                    updateConfig((d) => {
                      d.volcengine.base_url = e.target.value;
                    })
                  }
                />
              </div>
              <label className="checkbox-row">
                <input
                  type="checkbox"
                  checked={config.volcengine.params.watermark}
                  onChange={(e) =>
                    updateConfig((d) => {
                      d.volcengine.params.watermark = e.target.checked;
                    })
                  }
                />
                Volcengine 生成图片/视频添加水印 (watermark)
              </label>
            </section>

            <section className="card">
              <div className="card-header">
                <h2>fal.ai 与 Tripo3D 网关</h2>
                <span className="card-id">fal & tripo</span>
              </div>
              <div className="field">
                <label>fal.ai Queue Base URL</label>
                <input
                  type="text"
                  value={config.fal.queue_base_url}
                  onChange={(e) =>
                    updateConfig((d) => {
                      d.fal.queue_base_url = e.target.value;
                    })
                  }
                />
              </div>
              <div className="field">
                <label>Tripo3D Base URL</label>
                <input
                  type="text"
                  value={config.tripo.base_url}
                  onChange={(e) =>
                    updateConfig((d) => {
                      d.tripo.base_url = e.target.value;
                    })
                  }
                />
              </div>
              <div className="field">
                <label>Tripo3D 贴图质量 (texture_quality)</label>
                <select
                  value={config.tripo.texture_quality}
                  onChange={(e) =>
                    updateConfig((d) => {
                      d.tripo.texture_quality = e.target.value;
                    })
                  }
                >
                  <option value="detailed">detailed</option>
                  <option value="standard">standard</option>
                </select>
              </div>
            </section>
          </div>
        ) : null}
      </main>
    </div>
  );
}
