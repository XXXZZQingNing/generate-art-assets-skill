import { contextBridge, ipcRenderer } from 'electron';
import type { AppConfig, ArtConfigApi } from '@shared/types';

const api: ArtConfigApi = {
  getCatalog: () => ipcRenderer.invoke('catalog:get'),
  getConfig: () => ipcRenderer.invoke('config:get'),
  saveConfig: (config: AppConfig) => ipcRenderer.invoke('config:save', config),
  resetUseCases: () => ipcRenderer.invoke('config:reset-use-cases'),
  openConfigFolder: () => ipcRenderer.invoke('config:open-folder'),
};

contextBridge.exposeInMainWorld('artConfigApi', api);
