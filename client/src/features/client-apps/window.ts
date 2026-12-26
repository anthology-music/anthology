/**
 * The window and the tray icon of an installed app (spec: client-apps, Playback with a closed
 * window): closing hides the window while this computer should be heard and ends the app
 * otherwise. Every way out is the same one.
 */
import { computed, watch } from 'vue';
import { useI18n } from 'vue-i18n';

import { usePlayerStore } from '@/features/playback/store';
import { type AppWindow, platform } from '@/platform/platform';
import { getServices } from '@/services';

/** How long the way out waits for the server to take the position: the app ends after two
 * seconds, and a renewed sign-in has to be stored before that. */
export const REPORT_TIMEOUT_MS = 1_000;

/** The way out without the end of the app: playback stops, position and token are stored.
 * Installing an update takes it too. */
export async function finishUp(): Promise<void> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  await Promise.race([
    usePlayerStore()
      .leave()
      .catch(() => undefined),
    new Promise<void>((resolve) => (timer = setTimeout(resolve, REPORT_TIMEOUT_MS))),
  ]);
  clearTimeout(timer);
  await getServices().session.settled();
}

async function leave(app: AppWindow): Promise<void> {
  await finishUp();
  await app.quit();
}

/** Called once by the root component. Does nothing where there is no window of an app. */
export function useAppWindow(): void {
  const app = platform().appWindow;
  if (!app) return;
  const { t } = useI18n();
  const player = usePlayerStore();
  let leaving: Promise<void> | null = null;
  const quit = () => void (leaving ??= leave(app));

  void app.listen({
    close: () => (player.wanted ? void app.hide() : quit()),
    quit,
    tray: (action) => void (action === 'next' ? player.next() : player.toggle()),
  });

  const canPlay = computed(() => player.current !== null);
  const tray = computed(() => ({
    canPlay: canPlay.value,
    playing: player.playing,
    labels: {
      show: t('tray.show'),
      play: t('tray.play'),
      pause: t('tray.pause'),
      next: t('tray.next'),
      quit: t('tray.quit'),
    },
  }));
  watch(tray, (state) => void app.setTray(state), { immediate: true });
}
