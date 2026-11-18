import { app, BrowserWindow, ipcMain, shell } from 'electron';
import { dirname, join } from 'node:path';
import { CATALOG } from '@shared/defaults';
import type { AppConfig } from '@shared/types';
import { loadConfigFile, resetUseCasesInFile, resolveConfigPath, saveConfigFile } from './config-store';

function registerIpc(): void {
  ipcMain.handle('catalog:get', () => CATALOG);
  ipcMain.handle('config:get', () => loadConfigFile());
  ipcMain.handle('config:save', (_event, nextConfig: AppConfig) => saveConfigFile(nextConfig));
  ipcMain.handle('config:reset-use-cases', () => resetUseCasesInFile());
  ipcMain.handle('config:open-folder', async () => {
    const configPath = resolveConfigPath();
    await shell.openPath(dirname(configPath));
  });
}

function createWindow(): BrowserWindow {
  const win = new BrowserWindow({
    width: 1180,
    height: 820,
    minWidth: 920,
    minHeight: 640,
    title: 'Generate Art Assets — 模型与密钥配置',
    backgroundColor: '#0f141c',
    autoHideMenuBar: true,
    webPreferences: {
      preload: join(__dirname, '../preload/index.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  if (process.env.ELECTRON_RENDERER_URL) {
    void win.loadURL(process.env.ELECTRON_RENDERER_URL);
  } else {
    void win.loadFile(join(__dirname, '../renderer/index.html'));
  }
  return win;
}

app.whenReady().then(() => {
  registerIpc();
  createWindow();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});
