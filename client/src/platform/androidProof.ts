/**
 * Only in the build that tools/android-check drives (`ANTHOLOGY_PROOF`): what the proof of
 * decision 5 of change android-app needs to start playback through the app's own store, and to
 * see what the native player reported meanwhile. It decides nothing about the queue.
 */
import { usePlayerStore } from '@/features/playback/store';
import { getServices } from '@/services';

import type { AppPlayer, PlayerSnapshot } from './platform';

const LOG = 'anthology.proofLog';

/** Kept in the web engine's storage: the interface may be ended and loaded anew. */
function log(event: string, data: Record<string, unknown> = {}): void {
  const entries = JSON.parse(localStorage.getItem(LOG) ?? '[]') as unknown[];
  entries.push({
    at: Date.now(),
    event,
    hidden: document.visibilityState === 'hidden',
    ...data,
  });
  localStorage.setItem(LOG, JSON.stringify(entries));
}

const logged = (snapshot: PlayerSnapshot) => ({
  position: snapshot.positionMs / 1000,
  entry: snapshot.entry?.id ?? null,
  wanted: snapshot.wanted,
  waiting: snapshot.waiting,
  seekable: snapshot.seekable,
});

export function startProof(player: AppPlayer): void {
  void player.listen((snapshot) => log('change', logged(snapshot)));
  log('interface');
  Object.assign(window, {
    anthologyProof: {
      services: getServices,
      player: () => usePlayerStore(),
      snapshot: () => player.snapshot(),
      log: () => JSON.parse(localStorage.getItem(LOG) ?? '[]') as unknown,
      clearLog: () => localStorage.removeItem(LOG),
    },
  });
}
