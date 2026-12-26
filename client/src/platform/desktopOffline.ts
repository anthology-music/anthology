/** Offline content of the desktop app: the commands of the native file store (ADR 0027). */
import { invoke } from '@tauri-apps/api/core';
import { listen } from '@tauri-apps/api/event';

import type { OfflineFiles } from './platform';

interface Progress {
  name: string;
  received: number;
  total: number;
}

export const offlineFiles: OfflineFiles = {
  address: () => invoke('offline_address'),
  refresh: () => invoke('offline_refresh'),
  list: () => invoke('offline_list'),
  download: async (name, path, progress) => {
    // One event for all downloads, which run side by side.
    const unlisten = await listen<Progress>('offline-progress', ({ payload }) => {
      if (payload.name === name) progress?.(payload.received, payload.total);
    });
    try {
      await invoke('offline_download', { name, path });
    } finally {
      unlisten();
    }
  },
  cancel: (name) => invoke('offline_cancel', { name }),
  remove: (playing) => invoke('offline_remove', { playing }),
  freeSpace: () => invoke('offline_free_space'),
  clear: () => invoke('offline_clear'),
  accountList: (account) => invoke('offline_account_list_get', { account }),
  setAccountList: (account, list) => invoke('offline_account_list_set', { account, list }),
  removeOtherLists: (account) => invoke('offline_other_lists_remove', { account }),
  outbox: (account) => invoke('offline_outbox_get', { account }),
  setOutbox: (account, outbox) => invoke('offline_outbox_set', { account, outbox }),
};
