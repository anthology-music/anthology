/** Saving through the system's dialog, done by the app's native side (SavePlugin.kt). */
import { registerPlugin, type PluginListenerHandle } from '@capacitor/core';

import type { Platform, SaveResult } from './platform';

interface Progress {
  id: number;
  name: string;
  received: number;
  total?: number;
}

interface SavePlugin {
  url(file: { id: number; path: string; name: string }): Promise<{ result: SaveResult }>;
  bytes(file: { name: string; data: string }): Promise<{ result: SaveResult }>;
  addListener(
    event: 'progress',
    changed: (progress: Progress) => void,
  ): Promise<PluginListenerHandle>;
}

let registered: SavePlugin | undefined;
const native = () => (registered ??= registerPlugin<SavePlugin>('Save'));
let downloads = 0;

/** The bridge carries text only. */
async function base64(blob: Blob): Promise<string> {
  const bytes = new Uint8Array(await blob.arrayBuffer());
  let text = '';
  for (let at = 0; at < bytes.length; at += 0x8000) {
    text += String.fromCharCode(...bytes.subarray(at, at + 0x8000));
  }
  return btoa(text);
}

export const androidSaving: Pick<Platform, 'saveUrl' | 'saveBlob'> = {
  saveUrl: async (path, name, onProgress) => {
    const id = ++downloads;
    const listener = await native().addListener('progress', (progress) => {
      if (progress.id !== id) return;
      const { name: chosen, received, total } = progress;
      onProgress?.({ name: chosen, received, total: total ?? null });
    });
    try {
      return (await native().url({ id, path, name })).result;
    } catch {
      return 'failed';
    } finally {
      await listener.remove();
    }
  },
  saveBlob: async (blob, name) => {
    try {
      return (await native().bytes({ name, data: await base64(blob) })).result;
    } catch {
      return 'failed';
    }
  },
};
