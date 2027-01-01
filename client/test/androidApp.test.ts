/**
 * The Android app from its start: the sign-in and the permission for the local network (spec:
 * client-apps). The native side is faked, everything else is the real client.
 */
import 'fake-indexeddb/auto';

import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

import { flushPromises } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { useVersionStore } from '@/features/client-apps/versionStore';

import { fakeAndroid } from './fakeAndroid';
import {
  bridge,
  click,
  endApp,
  enter,
  has,
  route,
  serving,
  show,
  signedInApp,
  start,
  stored,
  URL,
} from './fakeAndroidApp';
import { network } from './fakeApp';
import { json } from './fakeServer';
import { checked } from './fakeNative';
import { welcome } from './fakeSocket';

vi.mock('@capacitor/core', () => ({
  registerPlugin: (name: string) => bridge.android!.plugins[name],
}));

afterEach(endApp);

describe('the sign-in', () => {
  it('is renewed by the native part, which the interface only hears of', async () => {
    const net = network(serving());
    const android = signedInApp();

    const app = await start(android);

    expect(app.services.session.signedIn).toBe(true);
    expect(android.log).toEqual(['renew']);
    expect(net.requests.filter((r) => r.endsWith('/auth/refresh'))).toHaveLength(1);
    expect(android.token).toMatch(/^device-1\.refresh-/);
  });

  // @scenario client-apps > Android app > Start on a phone without a network
  it('is kept when the app starts without a network', async () => {
    const net = network(serving());
    net.down.add(URL);
    const android = signedInApp();
    android.checks.set(URL, { ...checked(URL), outcome: 'unreachable' });

    const app = await start(android);

    expect(route(app)).toBe('unreachable');
    expect(app.wrapper.text()).toContain('Server nicht erreichbar');
    expect(android.token).toBe('device-1.stored');
  });

  // The key itself and what is left of the token: SignInCoreTest.kt.
  // @scenario client-apps > Safe storage of the sign-in > Key of the store is gone
  it('is asked for anew at the same server when its key is gone', async () => {
    network(serving());
    // What the native part answers then: nothing, and a store that works.
    const app = await start(fakeAndroid({ server: stored() }));

    expect(route(app)).toBe('login');
    expect(app.wrapper.find('[data-testid="current-server"]').text()).toBe(URL);
  });

  it('is said to end with the app when the Keystore refuses to store it', async () => {
    network(serving());
    const android = signedInApp();
    android.available = false;

    const app = await start(android);

    expect(app.services.session.signedIn).toBe(true);
    expect(has(app, 'sign-in-not-kept')).toBe(true);
  });

  // @scenario client-apps > Android app > Backup of the device
  it('is excluded from every backup and transfer of the device', () => {
    const main = resolve(__dirname, '../src-capacitor/android/app/src/main');
    const read = (file: string) =>
      new DOMParser().parseFromString(readFileSync(resolve(main, file), 'utf8'), 'text/xml');
    const application = read('AndroidManifest.xml').querySelector('application')!;
    const domains = ['root', 'file', 'database', 'sharedpref', 'external'];
    const excluded = (rules: Element) =>
      [...rules.querySelectorAll('exclude')].map((rule) => rule.getAttribute('domain'));

    expect(application.getAttribute('android:allowBackup')).toBe('false');
    expect(application.getAttribute('android:fullBackupContent')).toBe('@xml/backup_rules');
    expect(application.getAttribute('android:dataExtractionRules')).toBe(
      '@xml/data_extraction_rules',
    );
    expect(excluded(read('res/xml/backup_rules.xml').documentElement)).toEqual(domains);
    const extraction = read('res/xml/data_extraction_rules.xml');
    for (const way of ['cloud-backup', 'device-transfer']) {
      expect(excluded(extraction.querySelector(way)!)).toEqual(domains);
    }
    expect(extraction.querySelectorAll('include')).toHaveLength(0);
  });
});

describe('access to the local network', () => {
  const HOME = 'music.example.org';

  async function first(missing: boolean) {
    network(serving());
    const android = fakeAndroid();
    android.checks.set(HOME, checked(URL));
    android.missing = missing;
    const app = await start(android);
    await enter(app, HOME);
    return { app, android };
  }

  // @scenario client-apps > Access to the local network > Server at home
  it('is explained, then asked for by the system, and then the app connects', async () => {
    const { app, android } = await first(true);
    expect(has(app, 'local-network')).toBe(true);
    // Said before the system asks.
    expect(android.log).toEqual([`check ${HOME}`]);
    expect(android.server).toBeNull();

    await click(app, 'local-network-allow');

    expect(android.log).toEqual([`check ${HOME}`, 'the system asks', `check ${HOME}`]);
    expect(android.server?.url).toBe(URL);
  });

  // @scenario client-apps > Access to the local network > Permission refused
  it('is named as the reason when it is refused, with the way to the settings', async () => {
    const { app, android } = await first(true);
    android.agrees = false;

    await click(app, 'local-network-allow');

    expect(has(app, 'local-network-refused')).toBe(true);
    expect(android.server).toBeNull();
    await click(app, 'local-network-settings');
    expect(android.log.at(-1)).toBe('settings');
  });

  it('goes on when it was given in the system settings', async () => {
    const { app, android } = await first(true);
    android.agrees = false;
    await click(app, 'local-network-allow');

    show('hidden');
    android.missing = false;
    show('visible');
    await flushPromises();

    expect(android.server?.url).toBe(URL);
  });

  it('still names the refusal after a look into the settings that changed nothing', async () => {
    const { app, android } = await first(true);
    android.agrees = false;
    await click(app, 'local-network-allow');

    show('hidden');
    show('visible');
    await flushPromises();

    expect(has(app, 'local-network-refused')).toBe(true);
    expect(has(app, 'local-network-settings')).toBe(true);
    expect(android.log).toEqual([`check ${HOME}`, 'the system asks']);
  });

  // Which addresses lie outside the local network: LocalNetworkTest.kt.
  // @scenario client-apps > Access to the local network > Server on the internet
  it('is not mentioned for a server that the app may reach', async () => {
    const { app, android } = await first(false);

    expect(has(app, 'local-network')).toBe(false);
    expect(android.log).toEqual([`check ${HOME}`]);
    expect(android.server?.url).toBe(URL);
  });

  // @scenario client-apps > Access to the local network > Permission refused
  it('is named when it was withdrawn and the app starts', async () => {
    const net = network(serving());
    net.down.add(URL);
    const android = signedInApp();
    android.checks.set(URL, checked(URL));
    android.missing = true;
    android.agrees = false;

    const app = await start(android);
    expect(route(app)).toBe('unreachable');
    await click(app, 'local-network-allow');

    expect(has(app, 'local-network-refused')).toBe(true);
    expect(has(app, 'local-network-settings')).toBe(true);
  });

  // @scenario client-apps > Access to the local network > Coming home
  it('is explained when the connection is lost because the server is now local', async () => {
    const net = network(serving());
    const android = signedInApp();
    const app = await start(android);
    const socket = net.sockets.at(-1)!;
    socket.open();
    await flushPromises();
    socket.receive(welcome());
    await flushPromises();
    expect(has(app, 'local-network')).toBe(false);

    // At home the name leads to a local address, which needs the permission.
    android.missing = true;
    socket.serverClose(1006);
    await flushPromises();

    expect(has(app, 'local-network')).toBe(true);
    await click(app, 'local-network-allow');
    expect(has(app, 'local-network')).toBe(false);
  });
});

describe('an album', () => {
  const album = {
    id: 'polarnacht',
    key: [],
    title: 'Polarnacht',
    album_artist: 'Nordlicht',
    album_artist_id: 'nordlicht',
    year: 2024,
    edition: null,
    disc_count: 1,
    track_count: 1,
  };
  const toggle = 'offline-toggle-polarnacht';

  /** The app on the page of the album, with a server that names these features. */
  async function onAlbum(features: string[]) {
    const net = network({
      ...serving(),
      [`GET ${URL}/api/v1/health`]: () =>
        json({ status: 'ok', version: '0.1.1', release: false, features }),
    });
    const app = await start(signedInApp());
    const socket = net.sockets.at(-1)!;
    socket.open();
    await flushPromises();
    socket.receive(welcome());
    await flushPromises();
    await app.router.push('/local/releases/polarnacht');
    const subscriptions = () =>
      socket.sent.filter((m) => m.type === 'subscribe' && m.data.stream === 'library.release');
    await vi.waitFor(() => expect(subscriptions().length).toBeGreaterThan(0));
    const { sub } = subscriptions().at(-1) as { sub: string };
    socket.receive({ type: 'snapshot_meta', sub, seq: 1, data: { total: 1, counters: {} } });
    socket.receive({ type: 'chunk', sub, data: { chunk: 0, start: 0, rows: [album] } });
    await vi.waitFor(() => expect(app.wrapper.text()).toContain('Polarnacht'));
    // What a boot file does in the app.
    await useVersionStore().check();
    await flushPromises();
    return app;
  }

  // @scenario offline > Installed apps only > Album in the Android app
  it('can be marked for offline use where the server supports the app', async () => {
    const app = await onAlbum(['offline', 'offline-player']);

    await vi.waitFor(() => expect(has(app, toggle)).toBe(true));
  });

  // @scenario offline > Installed apps only > Server without offline support
  it('offers no action with a server that does not know the app playing alone', async () => {
    const app = await onAlbum(['offline']);
    await flushPromises();

    expect(has(app, toggle)).toBe(false);
  });
});
