/** The Android app from its start, with the native side faked and everything else real. */
import 'fake-indexeddb/auto';

import { flushPromises, mount } from '@vue/test-utils';
import Dexie from 'dexie';
import { createPinia, setActivePinia } from 'pinia';
import { Quasar } from 'quasar';
import { vi } from 'vitest';
import { createMemoryHistory, createRouter } from 'vue-router';

import App from '@/App.vue';
import { restInBackground } from '@/features/client-apps/background';
import { useAuthStore } from '@/features/users/store';
import { createAppI18n } from '@/i18n/setup';
import { androidPlatform } from '@/platform/android';
import { setPlatform, webPlatform } from '@/platform/platform';
import { installAuthGuard } from '@/router/guards';
import routes from '@/router/routes';
import { getServices, setServices } from '@/services';
import { useSyncStore } from '@/sync/store';

import { type FakeAndroid, fakeAndroid } from './fakeAndroid';
import { json, tokens } from './fakeServer';

export const bridge = { android: null as FakeAndroid | null };

export const URL = 'https://music.example.org';
export const stored = () => ({ url: URL, deviceId: 'device-1', insecureConfirmed: false });
export const signedInApp = () => fakeAndroid({ server: stored(), token: 'device-1.stored' });

export const serving = () => ({
  [`POST ${URL}/api/v1/auth/refresh`]: () => json(tokens()),
  [`POST ${URL}/api/v1/auth/login`]: () => json(tokens()),
  [`GET ${URL}/api/v1/setup`]: () => json({ required: false }),
  [`GET ${URL}/api/v1/health`]: () => json({ status: 'ok' }),
  [`POST ${URL}/api/v1/playback/player-ticket`]: () => json({ ticket: 'ticket' }),
});

const stop: (() => void)[] = [];

export async function start(android: FakeAndroid) {
  bridge.android = android;
  setPlatform({ ...(await androidPlatform()), reload: () => undefined });
  setServices(null);
  const pinia = createPinia();
  setActivePinia(pinia);
  useAuthStore().bind();
  useSyncStore().bind();
  stop.push(restInBackground());
  const router = createRouter({ history: createMemoryHistory(), routes });
  installAuthGuard(router);
  await router.push('/');
  await router.isReady();
  const wrapper = mount(App, {
    attachTo: document.body,
    global: { plugins: [Quasar, createAppI18n('de'), router, pinia] },
  });
  await flushPromises();
  stop.push(() => wrapper.unmount());
  return { wrapper, router, services: getServices() };
}

export type Started = Awaited<ReturnType<typeof start>>;

export const route = (app: Started) => app.router.currentRoute.value.name;
export const has = (app: Started, id: string) => app.wrapper.find(`[data-testid="${id}"]`).exists();

export async function click(app: Started, id: string) {
  await app.wrapper.find(`[data-testid="${id}"]`).trigger('click');
  await flushPromises();
}

export async function enter(app: Started, address: string) {
  await app.wrapper.find('[data-testid="server-address"] input, input').setValue(address);
  await app.wrapper.find('form.server-form').trigger('submit');
  await flushPromises();
}

let visibility: DocumentVisibilityState = 'visible';

export function show(state: DocumentVisibilityState): void {
  visibility = state;
  vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visibility);
  document.dispatchEvent(new Event('visibilitychange'));
}

/** Ends what a test started. */
export async function endApp(): Promise<void> {
  for (const end of stop.splice(0)) end();
  getServices().sync.connection.dispose();
  setServices(null);
  setPlatform(webPlatform);
  visibility = 'visible';
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
  document.body.innerHTML = '';
  localStorage.clear();
  for (const name of await Dexie.getDatabaseNames()) await Dexie.delete(name);
}
