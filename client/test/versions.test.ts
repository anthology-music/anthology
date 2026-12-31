/**
 * App and server of different versions, and the licenses the app shows (spec: client-apps,
 * Versions of app and server; Packages of the desktop app).
 */
import 'fake-indexeddb/auto';

import { readFileSync } from 'node:fs';

import { flushPromises } from '@vue/test-utils';
import Dexie from 'dexie';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { olderSide } from '@/features/client-apps/versions';
import { setServices } from '@/services';

import { appLicenses } from '../scripts/app-licenses';
import { bridge, network, startApp } from './fakeApp';
import { fakeNative } from './fakeNative';
import { json, tokens } from './fakeServer';
import { welcome } from './fakeSocket';

const version = vi.hoisted(() => ({ app: '0.2.0' }));
vi.mock('@/version', () => ({
  get CLIENT_VERSION() {
    return version.app;
  },
}));
vi.mock('@tauri-apps/api/core', () => ({
  invoke: (command: string, args?: unknown, options?: unknown) =>
    bridge.native!.invoke(command, args, options),
}));
vi.mock('@tauri-apps/api/event', () => ({
  listen: (event: string, listener: (event: { payload: unknown }) => void) =>
    bridge.native!.listen(event, listener),
}));

const SERVER = 'https://music.example.org';
const RELEASES = 'https://github.com/anthology-music/anthology/releases';

/** The signed-in app of one version against a server of another. */
async function start(app: string, server: string, path = '/local/albums') {
  version.app = app;
  const native = fakeNative({
    server: { url: SERVER, deviceId: 'device-1', insecureConfirmed: false },
    token: 'device-1.stored',
  });
  // An app that can replace itself.
  Object.assign(native.update, { package: 'windows-nsis', blocked: null });
  const answer = { version: server };
  const net = network({
    [`POST ${SERVER}/api/v1/auth/refresh`]: () => json(tokens({ role: 'listener' })),
    [`GET ${SERVER}/api/v1/health`]: () =>
      json({ status: 'ok', version: answer.version, release: true }),
    [`GET ${SERVER}/api/v1/about`]: () =>
      json({
        version: answer.version,
        build_version: null,
        build_commit: null,
        license: 'MIT',
        source: 'https://github.com/anthology-music/anthology',
        prerelease: false,
      }),
    [`GET ${SERVER}/api/v1/about/licenses`]: () =>
      new Response('# Third-Party Licenses\n\n| `fastapi` | MIT |'),
  });
  const started = await startApp(native, { path });
  await vi.waitFor(() => expect(net.sockets.length).toBeGreaterThan(0));
  const socket = () => net.sockets.at(-1)!;
  const open = async () => {
    socket().open();
    await vi.waitFor(() => expect(socket().last('hello')).toBeDefined());
  };
  const connect = async () => {
    await open();
    socket().receive(welcome());
    await flushPromises();
  };
  const find = (testid: string) => started.wrapper.find(`[data-testid="${testid}"]`);
  return { ...started, net, socket, open, connect, find, answer };
}

afterEach(async () => {
  setServices(null);
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  document.body.innerHTML = '';
  localStorage.clear();
  for (const name of await Dexie.getDatabaseNames()) await Dexie.delete(name);
});

describe('the versions that belong together', () => {
  it.each([
    ['0.2.0', '0.2.5', 'app'],
    ['0.2.5', '0.2.0', null],
    ['0.2.0', '0.2.0', null],
    ['0.2.0-rc.1', '0.2.0', 'app'],
    ['0.2.0', '0.2.0-rc.1', null],
    ['0.2.0-rc.2', '0.2.0-rc.10', 'app'],
    ['0.2.0-alpha', '0.2.0-rc.1', 'app'],
    ['0.2.0', '0.3.0', 'app'],
    ['0.3.0', '0.2.9', 'server'],
    ['0.10.0', '0.9.0', 'server'],
    ['1.2.0', '1.9.0', 'app'],
    ['1.9.0', '2.0.0', 'app'],
    ['0.9.0', '1.0.0', 'app'],
    ['1.0.0', '0.9.0', 'server'],
    ['0.2.0', 'unknown', null],
  ])('app %s and server %s: %s is older', (app, server, older) => {
    expect(olderSide(app, server)).toBe(older);
  });
});

describe('versions of app and server', () => {
  // @scenario client-apps > Versions of app and server > Server updated
  it('says that the app is older, offers the update and stays usable', async () => {
    const app = await start('0.2.0', '0.3.0');
    await app.connect();

    await vi.waitFor(() => expect(app.find('version-notice').exists()).toBe(true));
    expect(app.find('version-notice').text()).toContain(
      'Die App (0.2.0) ist älter als der Server (0.3.0).',
    );
    expect(app.wrapper.findAll('[data-testid="version-notice"]')).toHaveLength(1);
    expect(app.find('update-install').text()).toBe('Aktualisieren');
    // The protocol was accepted: the connection is live and the library is asked for.
    expect(app.wrapper.text()).toContain('Verbunden · live');
    expect(app.socket().sent.some((message) => message.type === 'subscribe')).toBe(true);
  });

  // @scenario client-apps > Versions of app and server > App newer than the server
  it.each([
    ['accepts', true],
    ['refuses', false],
  ])('says that the server is older, also if it %s the protocol', async (_, accepts) => {
    const app = await start('0.3.0', '0.2.0');
    if (accepts) await app.connect();
    else {
      await app.open();
      app.socket().serverClose(4426);
      await flushPromises();
    }

    await vi.waitFor(() => expect(app.find('version-notice').exists()).toBe(true));
    expect(app.find('version-notice').text()).toContain(
      'Der Server (0.2.0) ist älter als die App (0.3.0).',
    );
    if (!accepts) {
      expect(app.wrapper.text()).toContain('Server veraltet – bitte aktualisieren');
      expect(app.wrapper.text()).not.toContain('App veraltet');
    }
  });

  it('says that the app is outdated if it is older and refused', async () => {
    const app = await start('0.2.0', '0.3.0');
    await app.open();
    app.socket().serverClose(4426);
    await flushPromises();

    expect(app.wrapper.text()).toContain('App veraltet – bitte aktualisieren');
  });

  it('shows no notice for versions that belong together', async () => {
    const app = await start('0.2.1', '0.2.0', '/settings');
    await app.connect();

    await vi.waitFor(() => expect(app.net.requests).toContain(`GET ${SERVER}/api/v1/health`));
    await flushPromises();
    expect(app.find('version-notice').exists()).toBe(false);
    // Nor does "About" warn about a harmless difference.
    await vi.waitFor(() => expect(app.find('about-server').text()).toContain('0.2.0'));
    expect(app.find('about-client').text()).toBe('0.2.1');
  });

  it('warns in "About" if app and server do not belong together', async () => {
    const app = await start('0.3.0', '0.2.0', '/settings');

    await vi.waitFor(() =>
      expect(app.find('about-client').text()).toContain('den Server aktualisieren'),
    );
  });

  it('asks again each time the connection opens', async () => {
    const app = await start('0.2.0', '0.3.0');
    await app.connect();
    await vi.waitFor(() => expect(app.find('version-notice').exists()).toBe(true));

    app.answer.version = '0.4.0';
    app.socket().serverClose(1001);
    await vi.waitFor(() => expect(app.net.sockets).toHaveLength(2), { timeout: 3_000 });
    await app.connect();

    await vi.waitFor(() => expect(app.find('version-notice').text()).toContain('0.4.0'));
  });

  it('can close the notice about an older server', async () => {
    const app = await start('0.3.0', '0.2.0');
    await app.connect();
    await vi.waitFor(() => expect(app.find('version-notice').exists()).toBe(true));
    expect(app.find('version-releases').attributes('href')).toBe(RELEASES);

    await app.find('version-dismiss').trigger('click');

    expect(app.find('version-notice').exists()).toBe(false);
  });
});

describe('licenses', () => {
  const file = readFileSync('../THIRD_PARTY_LICENSES.md', 'utf8');

  // @scenario client-apps > Packages of the desktop app > Licenses in the app
  it('lists the components of the app next to those of the server', async () => {
    vi.stubEnv('ANTHOLOGY_APP_LICENSES', appLicenses(file));
    const app = await start('0.2.0', '0.2.0', '/settings');
    await app.find('about-licenses').trigger('click');

    const dialog = () => document.body.querySelector('[data-testid="about-licenses-dialog"]');
    await vi.waitFor(() => expect(dialog()?.textContent).toContain('fastapi'));
    const part = (testid: string) =>
      dialog()!.querySelector(`[data-testid="${testid}"]`)!.textContent;
    // The interface and the crates of the app.
    expect(part('about-licenses-app')).toContain('| `vue` |');
    expect(part('about-licenses-app')).toContain('| `tauri` |');
    expect(part('about-licenses-server')).toContain('| `fastapi` |');
  });

  it('takes exactly the sections of the client and the desktop app', () => {
    const own = appLicenses(file);
    expect(own).toMatch(/^## 2\. Client/);
    expect(own).toContain('## 3. Desktop client');
    expect(own).not.toContain('## 1. Server');
    expect(own).not.toContain('## 4.');
    expect(own).not.toContain('<!--');
  });

  // Spec: client-apps, Package of the Android app (the requirement; it has no scenario of its own).
  it('lists the components of the Android app, the Gradle modules included', async () => {
    vi.stubEnv('ANTHOLOGY_APP_LICENSES', appLicenses(file, 'android'));
    const app = await start('0.2.0', '0.2.0', '/settings');
    await app.find('about-licenses').trigger('click');

    const part = () =>
      document.body.querySelector('[data-testid="about-licenses-app"]')?.textContent ?? '';
    await vi.waitFor(() => expect(part()).toContain('| `vue` |'));
    expect(part()).toContain('| `@capacitor/android` |');
    expect(part()).toContain('| `androidx.media3:media3-exoplayer` |');
    expect(part()).not.toContain('| `tauri` |');
  });

  it('takes exactly the sections of the client and the Android app', () => {
    const own = appLicenses(file, 'android');
    expect(own).toMatch(/^## 2\. Client/);
    expect(own).toContain('## 4. Android app');
    expect(own).not.toContain('## 3.');
    expect(own).not.toContain('## 5.');
    expect(own).not.toContain('<!--');
  });
});
