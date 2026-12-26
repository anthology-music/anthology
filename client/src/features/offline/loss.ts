/** What an installed app would lose by leaving its server (spec: client-apps). */
import { platform } from '@/platform/platform';

import { useOfflineState } from './state';

export interface Loss {
  bytes: number;
  /** Plays that were not sent yet, of all accounts. */
  plays: number;
  /** Changes of favorites that were not sent yet, of all accounts. */
  favorites: number;
}

/** Null if nothing would be lost, as in the web client. */
export async function offlineLoss(): Promise<Loss | null> {
  const files = platform().offlineFiles;
  if (!files) return null;
  const list = await files.list().catch(() => ({ complete: [], partial: [] }));
  const bytes = [...list.complete, ...list.partial].reduce((sum, file) => sum + file.size, 0);
  const { plays, favorites } = useOfflineState().unsent;
  return bytes || plays || favorites ? { bytes, plays, favorites } : null;
}
