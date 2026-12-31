/**
 * The sign-in of an installed app: the refresh token in the hands of its native part, the
 * device ID next to the server's address. Never a file of the interface's own.
 */
import { ref, type Ref } from 'vue';

import { DEVICE_ID, REFRESH_TOKEN, type StoredServer } from './platform';
import type { KeyValueStorage } from './storage';
import { withWaitingNote } from './waitingNote';

export interface ServerRecord {
  current(): StoredServer | null;
  save(server: StoredServer | null): Promise<void>;
}

/** Where the native part keeps the refresh token. */
export interface SecretStore {
  /** `available`: the store keeps the token beyond the end of the app. */
  get(): Promise<{ value: string | null; available: boolean }>;
  /** Whether it is kept beyond the end of the app; rejects if the store refuses it. */
  set(value: string): Promise<boolean>;
  delete(): Promise<unknown>;
}

export async function nativeSessionStorage(
  server: ServerRecord,
  secrets: SecretStore,
): Promise<{ storage: KeyValueStorage; kept: Ref<boolean> }> {
  // May wait for the system's prompt to unlock the store.
  const stored = await withWaitingNote(secrets.get()).catch(() => ({
    value: null,
    available: false,
  }));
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
          () => secrets.set(value).then((lasting) => (kept.value = lasting)),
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
          () => secrets.delete(),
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
