/**
 * The native side of the Android app as the interface sees it: the plugins `Server`, `SignIn`
 * and `Player`. It behaves as the Kotlin side promises: the sign-in's renewal is its own request
 * and has stored the new token before it answers.
 */
import type { ServerCheck, StoredServer } from '@/platform/platform';

import type { OfflinePlugin } from '@/platform/androidOffline';
import type { OfflineOrder, OfflineOrderState } from '@/platform/platform';

import { fakeFiles } from './fakeOffline';
import { FakePlayer } from './fakePlayer';

export function fakeAndroid(initial: { server?: StoredServer | null; token?: string } = {}) {
  const player = new FakePlayer();
  const files = fakeFiles();
  const android = {
    /** The native store of offline content, and what the interface told it. */
    files,
    orders: [] as OfflineOrder[],
    order: null as OfflineOrderState | null,
    preferred: [] as [string, boolean][],
    /** How often the system was asked to allow notifications. */
    notifications: 0,
    server: initial.server ?? null,
    token: initial.token ?? null,
    /** The Keystore stores what it is given. */
    available: true,
    /** What `check` answers, by the address as typed, while the network may be reached. */
    checks: new Map<string, ServerCheck>(),
    /** The server lies in the local network and the permission is missing. */
    missing: false,
    /** What the user answers the system's question. */
    agrees: true,
    /** What the interface asked, in its order. */
    log: [] as string[],
    player,
    plugins: {} as Record<string, object>,
  };
  const listening = () => Promise.resolve({ remove: () => Promise.resolve() });
  const address = 'https://localhost/_offline/';
  const offline: Omit<OfflinePlugin, 'addListener'> = {
    address: () => Promise.resolve({ address }),
    list: () => files.list(),
    remove: ({ playing }) => files.remove(playing),
    freeSpace: async () => ({ bytes: await files.freeSpace() }),
    clear: () => files.clear(),
    accountList: async ({ account }) => {
      const list = await files.accountList(account);
      return list ? { list: JSON.stringify(list) } : {};
    },
    setAccountList: ({ account, list }) => files.setAccountList(account, JSON.parse(list) as never),
    removeOtherLists: ({ account }) => files.removeOtherLists(account),
    outbox: async ({ account }) => {
      const outbox = await files.outbox(account);
      return outbox ? { outbox: JSON.stringify(outbox) } : {};
    },
    setOutbox: ({ account, outbox }) =>
      files.setOutbox(account, outbox === undefined ? null : JSON.parse(outbox)),
    order: ({ order }) => {
      android.orders.push(order);
      return Promise.resolve();
    },
    orderState: () => Promise.resolve(android.order ? { state: android.order } : {}),
    setPreferStored: ({ account, prefer }) => {
      android.preferred.push([account, prefer]);
      return Promise.resolve();
    },
    askNotifications: () => {
      android.notifications += 1;
      return Promise.resolve({ granted: true });
    },
  };
  android.plugins = {
    Offline: { ...offline, addListener: listening },
    // Nothing presses Back and no link arrives.
    Back: { addListener: listening, leave: () => Promise.resolve() },
    Link: { addListener: listening, take: () => Promise.resolve({}) },
    Server: {
      get: () => Promise.resolve(android.server ? { server: android.server } : {}),
      set: ({ server }: { server: StoredServer | null }) => {
        android.server = server;
        return Promise.resolve();
      },
      deviceInfo: () => Promise.resolve({ name: 'Phone', platform: 'Android 17' }),
      clearWebData: () => Promise.resolve(),
      check: ({ address }: { address: string }) => {
        android.log.push(`check ${address}`);
        const found = android.checks.get(address)!;
        return Promise.resolve(
          android.missing ? { ...found, outcome: 'local_network', version: null } : found,
        );
      },
      // Without a stored server, none that lies in the local network.
      localNetworkMissing: () =>
        Promise.resolve({ missing: android.server !== null && android.missing }),
      localNetworkAllowed: () => Promise.resolve({ allowed: !android.missing }),
      allowLocalNetwork: () => {
        android.log.push('the system asks');
        if (android.agrees) android.missing = false;
        return Promise.resolve({ allowed: android.agrees });
      },
      openSettings: () => {
        android.log.push('settings');
        return Promise.resolve();
      },
    },
    SignIn: {
      get: () =>
        Promise.resolve({
          ...(android.token ? { value: android.token } : {}),
          available: android.available,
        }),
      set: ({ value }: { value: string }) => {
        android.token = value;
        return Promise.resolve({ kept: android.available });
      },
      delete: () => {
        android.token = null;
        return Promise.resolve();
      },
      renew: async () => {
        android.log.push('renew');
        try {
          const response = await fetch(`${android.server!.url}/api/v1/auth/refresh`, {
            method: 'POST',
            body: JSON.stringify({ refresh_token: android.token }),
          });
          const body = await response.text();
          if (response.ok) {
            android.token = (JSON.parse(body) as { refresh_token: string }).refresh_token;
          }
          return { status: response.status, body };
        } catch {
          return { status: 0, body: '' };
        }
      },
    },
    Player: {
      formats: () => Promise.resolve({ formats: ['flac'] }),
      start: (o: { server: string; account: string; ticket?: string }) =>
        player.start(o.server, o.account, o.ticket),
      startStored: (o: { tracks: never; start?: string }) => player.startStored(o.tracks, o.start),
      insertStored: (o: { mode: 'next'; tracks: never }) => player.insertStored(o.mode, o.tracks),
      playStored: ({ id }: { id: string }) => player.playStored(id),
      removeStored: ({ id }: { id: string }) => player.removeStored(id),
      storedQueue: () => player.storedQueue(),
      hold: () => player.hold(),
      release: () => player.release(),
      sync: (o: { play: boolean }) => player.sync(o.play),
      play: () => player.play(),
      pause: () => player.pause(),
      seek: (o: { positionMs: number }) => player.seek(o.positionMs),
      next: () => player.next(),
      previous: () => player.previous(),
      clear: () => player.clear(),
      snapshot: () => player.snapshot(),
      addListener: (_name: string, listener: Parameters<FakePlayer['listen']>[0]) =>
        player.listen(listener),
    },
  };
  return android;
}

export type FakeAndroid = ReturnType<typeof fakeAndroid>;
