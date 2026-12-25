/** The server an app belongs to (spec: client-apps, Choosing and changing the server). */
import { usePlayerStore } from '@/features/playback/store';
import { storedLanguage, storeLanguage } from '@/i18n/language';
import { platform } from '@/platform/platform';
import { getServices } from '@/services';

export interface ChosenServer {
  url: string;
  insecureConfirmed: boolean;
}

/**
 * Connect the app to a checked and confirmed address. Coming from another server, the app
 * leaves that one completely, in this order, and then loads the interface afresh: lists,
 * signed URLs and timers of the old server live in many places.
 */
export async function chooseServer(next: ChosenServer): Promise<'unchanged' | 'reloading'> {
  const app = platform();
  const control = app.server!;
  const previous = control.current();
  if (previous?.url === next.url) {
    await control.save({ ...previous, insecureConfirmed: next.insecureConfirmed });
    return 'unchanged';
  }
  if (previous) {
    const { session, sync } = getServices();
    usePlayerStore().stop();
    sync.connection.dispose();
    await session.signOutAtServer();
    await sync.discardCache();
    // Before the new address is written: the stored sign-in is named after the server.
    await session.forget();
    // The web engine's own caches hold covers and audio; its storage also the language,
    // which belongs to the device. A failure does not stop the change.
    const language = storedLanguage();
    await control.clearWebData().catch(() => undefined);
    storeLanguage(language);
  }
  await control.save({ ...next, deviceId: null });
  app.reload();
  return 'reloading';
}
