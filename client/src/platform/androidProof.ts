/**
 * Only in the build that tools/android-check drives (`ANTHOLOGY_PROOF`): what the proof of
 * decision 5 of change android-app needs to start playback through the app's own store, and to
 * see what the native player reported meanwhile. It decides nothing about the queue.
 */
import { createAudio } from '@/features/playback/audio';
import { usePlayerStore } from '@/features/playback/store';
import { getServices } from '@/services';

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

const EVENTS = [
  'play',
  'pause',
  'playing',
  'waiting',
  'ended',
  'error',
  'advanced',
  'command',
  'seekablechange',
];

export function startProof(): void {
  const audio = createAudio();
  const native = audio.native!;
  for (const type of EVENTS) {
    audio.addEventListener(type, () =>
      log(type, {
        position: audio.currentTime,
        ...(type === 'play' || type === 'pause' ? { reason: native.reason } : {}),
        ...(type === 'error' ? { failure: native.failure } : {}),
        ...(type === 'advanced' ? { changes: native.advances.length } : {}),
        ...(type === 'seekablechange' ? { seekable: native.seekable } : {}),
      }),
    );
  }
  log('interface');
  Object.assign(window, {
    anthologyProof: {
      services: getServices,
      player: () => usePlayerStore(),
      audio: () => audio,
      log: () => JSON.parse(localStorage.getItem(LOG) ?? '[]') as unknown,
      clearLog: () => localStorage.removeItem(LOG),
    },
  });
}
