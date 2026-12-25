import { defineStore } from 'pinia';
import { ref } from 'vue';

import { platform, type SaveProgress, type SaveResult } from '@/platform/platform';
import { getServices } from '@/services';

export type DownloadNotice = 'untagged' | 'failed' | 'saved' | 'savedUntagged' | 'saveFailed';

export interface Transfer extends SaveProgress {
  key: number;
}

/**
 * Downloads of a track (its original with the tags of the context it is shown in) or of a
 * whole album as zip. The server answers with a signed URL; without the tagger the files carry
 * no context tags, which the notice says.
 */
export const useDownloadStore = defineStore('libraryDownloads', () => {
  const notice = ref<DownloadNotice | null>(null);
  const busy = ref(false);
  /** Files that are being saved right now, as far as the client can follow them. */
  const transfers = ref<Transfer[]>([]);
  let transferKey = 0;

  /** Say how saving ended; nothing after a cancelled dialog. */
  function finished(result: SaveResult, tagged: boolean): void {
    if (result === 'failed') notice.value = 'saveFailed';
    if (result !== 'saved') return;
    if (platform().confirmsSaving) notice.value = tagged ? 'saved' : 'savedUntagged';
    else if (!tagged) notice.value = 'untagged';
  }

  async function saveFile(path: string, name: string): Promise<SaveResult> {
    const key = ++transferKey;
    try {
      return await platform().saveUrl(path, name, (progress) => {
        const transfer = { key, ...progress };
        const at = transfers.value.findIndex((known) => known.key === key);
        if (at < 0) transfers.value.push(transfer);
        else transfers.value.splice(at, 1, transfer);
      });
    } finally {
      transfers.value = transfers.value.filter((known) => known.key !== key);
    }
  }

  /** Save a file the client has made itself, e.g. a playlist. */
  async function saveBlob(blob: Blob, name: string): Promise<void> {
    notice.value = null;
    const result = await platform().saveBlob(blob, name);
    finished(result, true);
  }

  async function start(kind: 'tracks' | 'releases', id: string): Promise<void> {
    busy.value = true;
    notice.value = null;
    try {
      const api = getServices().api;
      const { data } =
        kind === 'tracks'
          ? await api.POST('/api/v1/library/tracks/{track_id}/download', {
              params: { path: { track_id: id } },
            })
          : await api.POST('/api/v1/library/releases/{release_id}/download', {
              params: { path: { release_id: id } },
            });
      if (!data) {
        notice.value = 'failed';
        return;
      }
      busy.value = false;
      // The path, not an address: the desktop app asks only its own server.
      finished(await saveFile(data.url, data.file_name), data.tagged);
    } catch {
      notice.value = 'failed';
    } finally {
      busy.value = false;
    }
  }

  return {
    notice,
    busy,
    transfers,
    saveBlob,
    downloadTrack: (id: string) => start('tracks', id),
    downloadRelease: (id: string) => start('releases', id),
    dismiss: () => {
      notice.value = null;
    },
  };
});
