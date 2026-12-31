import { createApi, type Api } from '@/api/client';
import { playableFormats } from '@/features/playback/formats';
import { AuthSession } from '@/features/users/session';
import { webSocketUrl } from '@/platform/address';
import { platform } from '@/platform/platform';
import { SyncCache } from '@/sync/cache';
import { SyncClient } from '@/sync/client';
import { SyncConnection } from '@/sync/connection';

/** Application-wide service instances (one per app; tests create their own). */
export interface Services {
  session: AuthSession;
  api: Api;
  sync: SyncClient;
}

let services: Services | null = null;

/** One cache per server: a write on its way cannot reach another server's lists. */
export function cacheName(serverBase: string): string {
  return serverBase ? `anthology-sync|${serverBase}` : 'anthology-sync';
}

/** Start the sync connection while signed in, stop it when signed out. */
export function connectSyncToSession(session: AuthSession, sync: SyncClient): void {
  const update = () => (session.signedIn ? sync.connection.start() : sync.connection.stop());
  session.onChange(update);
  update();
}

let formats: string[] | null = null;

export function getServices(): Services {
  if (!services) {
    const baseUrl = platform().serverBase();
    const session = new AuthSession(platform().sessionStorage, {
      baseUrl,
      renew: platform().renewSignIn,
    });
    const connection = new SyncConnection({
      url: webSocketUrl('/api/v1/ws'),
      tokens: session,
      deviceId: () => session.state.deviceId,
      // An app with a player of its own names what that one decodes.
      formats: () =>
        platform().player?.formats ??
        (formats ??= typeof Audio === 'undefined' ? null : playableFormats()),
    });
    const cache = typeof indexedDB === 'undefined' ? null : new SyncCache(cacheName(baseUrl));
    const sync = new SyncClient(connection, cache, () => session.state.user?.id ?? 'anonymous');
    connectSyncToSession(session, sync);
    services = { session, api: createApi(session, { baseUrl }), sync };
  }
  return services;
}

export function setServices(value: Services | null): void {
  services = value;
}
