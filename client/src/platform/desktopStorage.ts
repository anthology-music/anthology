/**
 * The sign-in of the desktop app: the refresh token in the credential store of the system, the
 * device ID next to the server's address. Never a file of the interface's own.
 */
import { invoke } from '@tauri-apps/api/core';
import { ref, type Ref } from 'vue';

import { DEVICE_ID, REFRESH_TOKEN, type StoredServer } from './platform';
import type { KeyValueStorage } from './storage';
import { withWaitingNote } from './waitingNote';

export interface ServerRecord {
  current(): StoredServer | null;
  save(server: StoredServer | null): Promise<void>;
}

export async function desktopSessionStorage(
  server: ServerRecord,
): Promise<{ storage: KeyValueStorage; kept: Ref<boolean> }> {
  // May wait for the system's prompt to unlock the store.
  const stored = await withWaitingNote(
    invoke<{ value: string | null; available: boolean }>('secret_get'),
  ).catch(() => ({ value: null, available: false }));
  let token = stored.value;
  const kept = ref(stored.available);
  let deviceId = server.current()?.deviceId ?? null;
  // One after the other: a removal must not overtake a pending write.
  let queue: Promise<void> = Promise.resolve();
  const inOrder = (write: () => Promise<unknown>, failed: () => void) =>
    (queue = queue.then(write).then(() => undefined, failed));

  const writeDeviceId = () => {
    const record = server.current();
    if (!record || record.deviceId === deviceId) return Promise.resolve();
    return server.save({ ...record, deviceId });
  };

  const storage: KeyValueStorage = {
    get: (key) => (key === REFRESH_TOKEN ? token : key === DEVICE_ID ? deviceId : null),
    set: (key, value) => {
      if (key === REFRESH_TOKEN) {
        token = value;
        return inOrder(
          // The native side removes or marks the older entry if the store refuses.
          () => invoke('secret_set', { value }).then(() => (kept.value = true)),
          () => (kept.value = false),
        );
      }
      if (key !== DEVICE_ID) return;
      deviceId = value;
      return inOrder(writeDeviceId, () => undefined);
    },
    remove: (key) => {
      if (key === REFRESH_TOKEN) {
        token = null;
        return inOrder(
          () => invoke('secret_delete'),
          () => (kept.value = false),
        );
      }
      if (key !== DEVICE_ID) return;
      deviceId = null;
      return inOrder(writeDeviceId, () => undefined);
    },
  };
  return { storage, kept };
}
