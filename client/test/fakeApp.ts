/**
 * The whole desktop app as at its start: the desktop platform over the fake native side, the
 * real services, the whole interface with its guard, and a scripted server behind `fetch` and
 * the WebSocket.
 */
import { flushPromises, mount } from '@vue/test-utils';
import { createPinia, setActivePinia } from 'pinia';
import { Quasar } from 'quasar';
import { vi } from 'vitest';
import { createMemoryHistory, createRouter } from 'vue-router';

import App from '@/App.vue';
import { useAuthStore } from '@/features/users/store';
import { createAppI18n } from '@/i18n/setup';
import { desktopPlatform } from '@/platform/desktop';
import { setPlatform } from '@/platform/platform';
import { installAuthGuard } from '@/router/guards';
import routes from '@/router/routes';
import { getServices, setServices } from '@/services';
import { useSyncStore } from '@/sync/store';

import { type Handler, json } from './fakeServer';
import { type FakeSocket, fakeSockets } from './fakeSocket';
import type { FakeNative } from './fakeNative';

/** Tests mock `@tauri-apps/api` with what is put here. */
export const bridge: { native: FakeNative | null } = { native: null };

export interface Network {
  /** Scripted answers by "METHOD address"; anything else is not found. */
  routes: Record<string, Handler>;
  /** Origins that do not answer at all. */
  down: Set<string>;
  /** Origins that accept a request and never answer it. */
  silent: Set<string>;
  requests: string[];
  sockets: FakeSocket[];
}

export function network(routes: Record<string, Handler> = {}): Network {
  const net: Network = {
    routes,
    down: new Set(),
    silent: new Set(),
    requests: [],
    sockets: [],
  };
  vi.stubGlobal('fetch', async (input: Request | string, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(input, init);
    const url = new URL(request.url);
    net.requests.push(`${request.method} ${request.url}`);
    if (net.down.has(url.origin)) throw new TypeError('Failed to fetch');
    if (net.silent.has(url.origin)) {
      const signal = init?.signal ?? request.signal;
      return new Promise<Response>((_resolve, reject) =>
        signal.addEventListener('abort', () => reject(signal.reason)),
      );
    }
    const handler = net.routes[`${request.method} ${url.origin}${url.pathname}`];
    return handler ? handler(request) : json({ detail: 'not_found' }, 404);
  });
  const sockets = fakeSockets();
  net.sockets = sockets.sockets;
  vi.stubGlobal('WebSocket', function (url: string) {
    return sockets.factory(url);
  });
  return net;
}

const running: ReturnType<typeof getServices>[] = [];

/**
 * End every started app, as its process or page ends: a session left behind would go on renewing
 * by its timers, and `fetch` is looked up at each request, so that a later test would see them.
 */
export function endApps(): void {
  for (const { session, sync } of running.splice(0)) {
    session.suspend();
    sync.connection.dispose();
  }
}

/** Start the app, as after installing it or after a reload; an app started before has ended. */
export async function startApp(
  native: FakeNative,
  { path = '/', onReload }: { path?: string; onReload?: () => void } = {},
) {
  endApps();
  bridge.native = native;
  vi.stubEnv('DEV', false);
  const desktop = await desktopPlatform();
  vi.unstubAllEnvs();
  const reload = vi.fn(onReload ?? (() => undefined));
  setPlatform({ ...desktop, reload });
  setServices(null);
  const pinia = createPinia();
  setActivePinia(pinia);
  useAuthStore().bind();
  useSyncStore().bind();
  const router = createRouter({ history: createMemoryHistory(), routes });
  installAuthGuard(router);
  await router.push(path);
  await router.isReady();
  const wrapper = mount(App, { global: { plugins: [Quasar, createAppI18n('de'), router, pinia] } });
  await flushPromises();
  const services = getServices();
  running.push(services);
  return { wrapper, router, reload, services };
}
