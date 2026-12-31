/** The desktop app (ADR 0025): what Rust does for the interface. */
import { invoke } from '@tauri-apps/api/core';
import { listen } from '@tauri-apps/api/event';

import { offlineFiles } from './desktopOffline';
import { type ServerRecord, desktopSessionStorage } from './desktopStorage';
import {
  type AppLink,
  type AppUpdate,
  type AppWindow,
  type Platform,
  type SaveResult,
  type ServerCheck,
  type ServerControl,
  type StoredServer,
  type TrayAction,
  webPlatform,
} from './platform';

/** How long the web engine may take to confirm what Rust found. */
const CHECK_TIMEOUT_MS = 10_000;

/** The web engine has to reach the server too: the interface uses it, and may judge a
 * certificate differently than Rust. */
async function checkServer(address: string): Promise<ServerCheck> {
  const checked = await invoke<ServerCheck>('check_server', { address });
  if (checked.outcome !== 'ok') return checked;
  const reached = await fetch(`${checked.url}/api/v1/health`, {
    signal: AbortSignal.timeout(CHECK_TIMEOUT_MS),
  }).then(
    (response) => response.ok,
    () => false,
  );
  return reached ? checked : { ...checked, outcome: 'blocked' };
}

interface SaveAnswer {
  saved: boolean;
}

interface Progress {
  id: string;
  name: string;
  received: number;
  total: number | null;
}

let downloads = 0;

/** Names one download in its progress events. */
function downloadId(): string {
  // Not every web engine offers it on the app's origin.
  return globalThis.crypto?.randomUUID?.() ?? `download-${Date.now()}-${++downloads}`;
}

async function result(answer: Promise<SaveAnswer>): Promise<SaveResult> {
  try {
    return (await answer).saved ? 'saved' : 'cancelled';
  } catch {
    return 'failed';
  }
}

const appWindow: AppWindow = {
  listen: async (handlers) => {
    await Promise.all([
      listen('close-requested', () => handlers.close()),
      listen('quit-requested', () => handlers.quit()),
      listen<{ action: TrayAction }>('tray-action', ({ payload }) => handlers.tray(payload.action)),
    ]);
  },
  hide: () => invoke('window_hide'),
  quit: () => invoke('app_quit'),
  setTray: (state) => invoke('tray_state', { ...state }),
};

const appLink: AppLink = {
  listen: async (received) => {
    await listen('connect-link', () => received());
  },
  take: () => invoke('link_take'),
};

function appUpdate(asksForSignIn: boolean): AppUpdate {
  return {
    state: () => invoke('update_state'),
    download: async (token, progress) => {
      const unlisten = await listen<{ received: number; total: number | null }>(
        'update-progress',
        ({ payload }) => progress(payload.received, payload.total),
      );
      try {
        return await invoke('update_download', { token });
      } finally {
        unlisten();
      }
    },
    install: () => invoke('update_install'),
    asksForSignIn,
  };
}

export async function desktopPlatform(): Promise<Platform> {
  // `tauri dev` uses the dev server, which proxies the API like in the browser.
  if (import.meta.env.DEV) return webPlatform;

  let server = await invoke<StoredServer | null>('server_get');
  const record: ServerRecord = {
    current: () => server,
    save: async (next) => {
      await invoke('server_set', { server: next });
      server = next;
    },
  };
  const control: ServerControl = {
    ...record,
    check: checkServer,
    clearWebData: () => invoke('web_data_clear'),
    localNetwork: null,
  };
  const device = await invoke<{ name: string; platform: string }>('device_info');
  const { storage, kept } = await desktopSessionStorage(record);

  return {
    serverBase: () => server?.url ?? '',
    choosesServer: true,
    server: control,
    appWindow,
    appLink,
    appUpdate: appUpdate(device.platform === 'macOS'),
    offlineFiles,
    player: null,
    back: null,
    volumeControl: true,
    handheld: false,
    appLicenses: import.meta.env.ANTHOLOGY_APP_LICENSES || null,
    sessionStorage: storage,
    signInKept: kept,
    describeDevice: () => ({
      name: device.name.slice(0, 128),
      type: 'desktop',
      platform: device.platform.slice(0, 128),
    }),
    confirmsSaving: true,
    saveUrl: async (path, name, onProgress) => {
      const id = downloadId();
      const unlisten = await listen<Progress>('download-progress', ({ payload }) => {
        if (payload.id !== id) return;
        const { name: chosen, received, total } = payload;
        onProgress?.({ name: chosen, received, total });
      });
      try {
        return await result(invoke<SaveAnswer>('save_url', { id, path, name }));
      } finally {
        unlisten();
      }
    },
    saveBlob: async (blob, name) =>
      result(
        invoke<SaveAnswer>('save_bytes', new Uint8Array(await blob.arrayBuffer()), {
          headers: { 'x-file-name': encodeURIComponent(name) },
        }),
      ),
    // A new window is never opened: the native side shows the address in the system's browser.
    openExternal: webPlatform.openExternal,
    // Without the route: a fresh start decides where to go.
    reload: () => {
      history.replaceState(null, '', location.pathname);
      location.reload();
    },
  };
}
