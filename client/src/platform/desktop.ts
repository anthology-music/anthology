import { invoke } from '@tauri-apps/api/core';

import type { Platform } from './platform';

export async function desktopPlatform(): Promise<Platform> {
  // `tauri dev` uses the dev server, which proxies the API like in the browser.
  const server = import.meta.env.DEV ? null : await invoke<string | null>('server_get');
  return { serverBase: () => server ?? '' };
}
