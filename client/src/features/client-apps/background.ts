/**
 * An app in the background without music lets its connection rest (change android-app, decision
 * 6): after a minute the live connection is closed and the sign-in no longer renewed by the
 * clock. On return the sign-in is renewed first, then the connection opens and the lists catch
 * up by their deltas.
 */
import { watch } from 'vue';

import { usePlayerStore } from '@/features/playback/store';
import { platform } from '@/platform/platform';
import { getServices } from '@/services';

export const BACKGROUND_AFTER_MS = 60_000;

/** Returns a function that stops watching. */
export function restInBackground(): () => void {
  if (!platform().suspendsInBackground) return () => undefined;
  const player = usePlayerStore();
  const { session, sync } = getServices();
  let timer: ReturnType<typeof setTimeout> | null = null;
  let resting = false;
  /** One wake-up at a time; a later rest cancels it. */
  let turn = 0;

  function rest(): void {
    timer = null;
    resting = true;
    turn += 1;
    sync.connection.hold();
    session.suspend();
  }

  async function wake(): Promise<void> {
    resting = false;
    const own = ++turn;
    await session.resume();
    if (own !== turn) return;
    sync.connection.release();
    if (session.signedIn) sync.connection.start();
  }

  function update(): void {
    // A call or a lost network does not end the wish for sound.
    const away = document.visibilityState === 'hidden' && !player.wanted;
    if (away) {
      if (!resting) timer ??= setTimeout(rest, BACKGROUND_AFTER_MS);
      return;
    }
    if (timer) clearTimeout(timer);
    timer = null;
    if (resting) void wake();
  }

  document.addEventListener('visibilitychange', update);
  const unwatch = watch(() => player.wanted, update);
  update();
  return () => {
    document.removeEventListener('visibilitychange', update);
    unwatch();
    if (timer) clearTimeout(timer);
  };
}
