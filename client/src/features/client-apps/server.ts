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
export async function chooseServer(
  next: ChosenServer,
  /** Store a sign-in that was obtained before, together with the new address. */
  signIn?: () => Promise<void>,
): Promise<'unchanged' | 'reloading'> {
  const app = platform();
  const control = app.server!;
  const previous = control.current();
  if (previous?.url === next.url) {
    await control.save({ ...previous, insecureConfirmed: next.insecureConfirmed });
    if (!signIn) return 'unchanged';
    // A renewal of the old sign-in that is still on its way must not overwrite the new one.
    await getServices().session.forget();
    await signIn();
    app.reload();
    return 'reloading';
  }
  if (previous) {
    const { session, sync } = getServices();
    await usePlayerStore().release();
    // Stops the sync of offline content and deletes its index; the files go with the server.
    if (app.offlineFiles) {
      const { useOffline } = await import('@/features/offline/controller');
      await useOffline().discard();
    }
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
  // Before the reload, and under the new address: the stored sign-in is named after it.
  await signIn?.();
  app.reload();
  return 'reloading';
}
