/**
 * The Android app updates itself from its server (spec: client-apps, Updating the app from the
 * server), over a fake of the plugin `Update`. The checks of a download are tested in Kotlin
 * (UpdateCheckTest.kt), the installation itself in the emulator (e2e/android).
 */
import 'fake-indexeddb/auto';

import { flushPromises } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { usePlayerStore } from '@/features/playback/store';

import { fakeAndroid } from './fakeAndroid';
import { bridge, endApp, serving, show, start, stored, URL } from './fakeAndroidApp';
import { network } from './fakeApp';
import { json } from './fakeServer';
import { welcome } from './fakeSocket';

vi.mock('@/version', () => ({ CLIENT_VERSION: '0.2.0' }));
vi.mock('@capacitor/core', () => ({
  registerPlugin: (name: string) => bridge.android!.plugins[name],
}));

afterEach(async () => {
  document.body.innerHTML = '';
  await endApp();
});

/** The plugin `Update` as the Kotlin side behaves. */
function fakeUpdate(log: string[]) {
  const fake = {
    /** The user has not yet allowed the app to install. */
    allowed: true,
    version: '0.3.0' as string | undefined,
    /** `download` or `install` rejects with this code. */
    downloadCode: null as string | null,
    installCode: null as string | null,
    plugin: {
      state: () =>
        Promise.resolve({ package: 'android-apk', blocked: fake.allowed ? null : 'permission' }),
      addListener: () => Promise.resolve({ remove: () => Promise.resolve() }),
      download: () => {
        log.push('download');
        if (fake.downloadCode) return Promise.reject({ code: fake.downloadCode });
        return Promise.resolve(fake.version ? { version: fake.version } : {});
      },
      install: () => {
        log.push('install');
        return fake.installCode
          ? Promise.reject({ code: fake.installCode })
          : new Promise<void>(() => undefined);
      },
      allowInstalls: () => {
        log.push('setting');
        return Promise.resolve();
      },
    },
  };
  return fake;
}

async function startApp({ server = URL } = {}) {
  const android = fakeAndroid({
    server: { ...stored(), url: server, insecureConfirmed: server.startsWith('http:') },
    token: 'device-1.stored',
  });
  const update = fakeUpdate(android.log);
  android.plugins.Update = update.plugin;
  const served = Object.fromEntries(
    Object.entries(serving()).map(([line, answer]) => [line.replace(URL, server), answer]),
  );
  const net = network({
    ...served,
    [`GET ${server}/api/v1/health`]: () => json({ status: 'ok', version: '0.3.0', release: true }),
    [`GET ${server}/api/v1/apps`]: () =>
      json({
        version: '0.3.0',
        reason: null,
        releases_url: '',
        packages: [
          {
            id: 'android-apk',
            purposes: ['install', 'update'],
            state: 'available',
            reason: null,
            job_id: null,
            name: 'anthology-android-0.3.0.apk',
            size: 1000,
            url: '/api/v1/media/apps/android-apk?signature=s',
            retry_at: null,
            can_fetch: false,
          },
        ],
      }),
  });
  const app = await start(android);
  await vi.waitFor(() => expect(net.sockets.length).toBeGreaterThan(0));
  net.sockets.at(-1)!.open();
  await vi.waitFor(() => expect(net.sockets.at(-1)!.last('hello')).toBeDefined());
  net.sockets.at(-1)!.receive(welcome());
  const find = (id: string) => app.wrapper.find(`[data-testid="${id}"]`);
  /** Dialogs are teleported to the body. */
  const shown = (id: string) => document.querySelector<HTMLElement>(`[data-testid="${id}"]`);
  const click = async (id: string) => {
    await vi.waitFor(() => expect(find(id).exists()).toBe(true));
    await find(id).trigger('click');
    await flushPromises();
  };
  return { ...app, android, update, net, find, shown, click };
}

describe('updating the Android app', () => {
  it('stores the position, keeps the music and lets the system ask', async () => {
    const app = await startApp();
    const player = usePlayerStore();
    const leave = vi.spyOn(player, 'leave');
    const calls = app.android.player;
    const hold = vi.spyOn(calls, 'hold');
    const release = vi.spyOn(calls, 'release');
    const pause = vi.spyOn(calls, 'pause');

    await app.click('update-install');
    await vi.waitFor(() => expect(app.android.log).toContain('install'));

    expect(hold).toHaveBeenCalledBefore(release);
    expect(release).toHaveBeenCalled();
    expect(pause).not.toHaveBeenCalled();
    expect(leave).not.toHaveBeenCalled();
    expect(app.find('update-progress').text()).toContain('Bestätige die Installation');
  });

  it('ends without a failure when the user declines the question, and plays on', async () => {
    const app = await startApp();
    app.update.installCode = 'cancelled';
    const resume = vi.spyOn(usePlayerStore(), 'start');
    const pause = vi.spyOn(app.android.player, 'pause');

    await app.click('update-install');
    await vi.waitFor(() => expect(app.android.log).toContain('install'));
    await flushPromises();

    await vi.waitFor(() => expect(app.find('update-progress').exists()).toBe(false));
    expect(app.find('update').text()).not.toContain('nicht geklappt');
    expect(app.find('update-install').text()).toBe('Aktualisieren');
    expect(resume).not.toHaveBeenCalled();
    expect(pause).not.toHaveBeenCalled();
  });

  // @scenario client-apps > Updating the app from the server > Not allowed to install apps
  it('explains the permission, opens the setting and stays usable', async () => {
    const app = await startApp();
    app.update.allowed = false;

    await app.click('update-install');

    await vi.waitFor(() => expect(app.shown('update-permission')).not.toBeNull());
    expect(app.shown('update-permission')!.textContent).toContain('Apps zu installieren');
    expect(app.android.log).not.toContain('setting');
    expect(app.shown('update-manual')!.getAttribute('href')).toContain(
      '/de/guide/android-app#update',
    );
    app.shown('update-allow')!.click();
    await flushPromises();

    expect(app.android.log).toContain('setting');
    expect(app.android.log).not.toContain('download');
    expect(app.wrapper.text()).toContain('Verbunden · live');
    expect(app.find('update-install').exists()).toBe(true);
  });

  it('asks for its state again on return, and installs once it is allowed', async () => {
    const app = await startApp();
    app.update.allowed = false;
    await vi.waitFor(() => expect(app.find('update-install').exists()).toBe(true));
    show('hidden');
    app.update.allowed = true;
    const state = vi.spyOn(app.update.plugin, 'state');

    show('visible');
    await flushPromises();
    expect(state).toHaveBeenCalled();

    await app.click('update-install');
    await vi.waitFor(() => expect(app.android.log).toContain('install'));
    expect(app.shown('update-permission')).toBeNull();
  });

  it('offers the update over plain HTTP too', async () => {
    const app = await startApp({ server: 'http://music.local' });

    await app.click('update-install');

    await vi.waitFor(() => expect(app.android.log).toContain('install'));
    expect(app.find('update-by-hand').exists()).toBe(false);
  });

  it('says that the check failed, and installs nothing, when a download is refused', async () => {
    const app = await startApp();
    app.update.downloadCode = 'update_refused';

    await app.click('update-install');

    await vi.waitFor(() => expect(app.find('update').text()).toContain('Prüfung nicht bestanden'));
    expect(app.android.log).not.toContain('install');
  });
});
