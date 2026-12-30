/** The sign-in of the desktop app: the refresh token in the credential store of the system. */
import { invoke } from '@tauri-apps/api/core';
import type { Ref } from 'vue';

import { nativeSessionStorage, type ServerRecord } from './nativeStorage';
import type { KeyValueStorage } from './storage';

export type { ServerRecord };

export function desktopSessionStorage(
  server: ServerRecord,
): Promise<{ storage: KeyValueStorage; kept: Ref<boolean> }> {
  return nativeSessionStorage(server, {
    get: () => invoke('secret_get'),
    set: (value) => invoke('secret_set', { value }).then(() => true),
    delete: () => invoke('secret_delete'),
  });
}
