/**
 * The app updates itself from its server (spec: client-apps, Updating the app from the
 * server), over the fake native side: what installing really does is proven on the real
 * systems (workflow `desktop`).
 */
import 'fake-indexeddb/auto';

import type { Schemas } from '@anthology/api-types';
import { flushPromises } from '@vue/test-utils';
import Dexie from 'dexie';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ANNOUNCE_MS, POLL_MS } from '@/features/client-apps/updateStore';
import { CHECK_INTERVAL_MS } from '@/features/client-apps/versionStore';
import { usePlayerStore } from '@/features/playback/store';
import { setServices } from '@/services';

import { bridge, network, startApp } from './fakeApp';
import { fakeNative } from './fakeNative';
import { json, tokens } from './fakeServer';
import { welcome } from './fakeSocket';

vi.mock('@/version', () => ({ CLIENT_VERSION: '0.2.0' }));
vi.mock('@tauri-apps/api/core', () => ({
  invoke: (command: string, args?: unknown, options?: unknown) =>
    bridge.native!.invoke(command, args, options),
}));
vi.mock('@tauri-apps/api/event', () => ({
  listen: (event: string, listener: (event: { payload: unknown }) => void) =>
    bridge.native!.listen(event, listener),
}));

const SERVER = 'https://music.example.org';
const PLAIN = 'http://music.local';
const RELEASES = 'https://github.com/anthology-music/anthology/releases';

type Package = Schemas['PackageOut'];

const PACKAGES: Record<string, { purposes: string[]; name: string }> = {
  'linux-deb': { purposes: ['install', 'update'], name: 'anthology.deb' },
  'linux-rpm': { purposes: ['install', 'update'], name: 'anthology.rpm' },
  'windows-nsis': { purposes: ['install', 'update'], name: 'anthology-setup.exe' },
  'macos-dmg': { purposes: ['install'], name: 'anthology.dmg' },
  'macos-update': { purposes: ['update'], name: 'anthology.app.tar.gz' },
};

function entry(id: string, values: Partial<Package> = {}): Package {
  const { purposes, name } = PACKAGES[id]!;
  return {
    id,
    purposes,
    state: 'available',
    reason: null,
    job_id: null,
    name,
    size: 1000,
    url: `/api/v1/media/apps/${id}?signature=s`,
    retry_at: null,
    can_fetch: false,
    ...values,
  };
}

const missing = (id: string, values: Partial<Package> = {}) =>
  entry(id, { state: 'not_fetched', name: null, url: null, can_fetch: true, ...values });

type System = 'windows' | 'macos' | 'linux' | 'insecure' | 'not_installed';

interface Options {
  system?: System;
  server?: string;
  release?: boolean;
  path?: string;
}

/** The signed-in app 0.2.0 of one system against a server of version 0.3.0. */
async function start({
  system = 'windows',
  server = '0.3.0',
  release = true,
  path = '/local/albums',
}: Options = {}) {
  const url = system === 'insecure' ? PLAIN : SERVER;
  const native = fakeNative({
    server: { url, deviceId: 'device-1', insecureConfirmed: system === 'insecure' },
    token: 'device-1.stored',
  });
  native.system = { macos: 'macOS', linux: 'Linux x86_64' }[system as string] ?? 'Windows';
  native.update.package =
    system === 'linux'
      ? null
      : system === 'macos' || system === 'not_installed'
        ? 'macos-update'
        : 'windows-nsis';
  native.update.blocked =
    system === 'linux' || system === 'insecure' || system === 'not_installed' ? system : null;
  native.update.version = server;

  const state = {
    version: server,
    release,
    /** The answers of `GET /apps` in turn; the last one stays. */
    answers: [Object.keys(PACKAGES).map((id) => entry(id))] as Package[][],
    fetched: (id: string) => entry(id, { state: 'fetching', job_id: 'job-1', url: null }),
    token: '',
  };
  const net = network({
    [`POST ${url}/api/v1/auth/refresh`]: () => {
      const answer = tokens({ role: 'listener' });
      state.token = answer.access_token;
      return json(answer);
    },
    [`GET ${url}/api/v1/health`]: () =>
      json({ status: 'ok', version: state.version, release: state.release }),
    [`GET ${url}/api/v1/apps`]: () =>
      json({
        version: state.version,
        reason: null,
        releases_url: RELEASES,
        packages: state.answers.length > 1 ? state.answers.shift() : state.answers[0],
      }),
    ...Object.fromEntries(
      Object.keys(PACKAGES).map((id) => [
        `POST ${url}/api/v1/apps/${id}/fetch`,
        () => json(state.fetched(id)),
      ]),
    ),
  });

  vi.useFakeTimers({
    toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval'],
    shouldAdvanceTime: true,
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
  const shown = (testid: string) => vi.waitFor(() => expect(find(testid).exists()).toBe(true));
  const click = async (testid: string) => {
    await shown(testid);
    await find(testid).trigger('click');
    await flushPromises();
  };
  const commands = (name: string) => native.commands(name);
  const installed = async () => {
    await vi.advanceTimersByTimeAsync(ANNOUNCE_MS);
    await vi.waitFor(() => expect(commands('update_install')).toHaveLength(1));
  };
  const requests = (line: string) => net.requests.filter((request) => request === line).length;
  return {
    ...started,
    native,
    net,
    state,
    socket,
    open,
    connect,
    find,
    shown,
    click,
    commands,
    installed,
    requests,
    url,
  };
}

afterEach(async () => {
  vi.useRealTimers();
  setServices(null);
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
  document.body.innerHTML = '';
  localStorage.clear();
  for (const name of await Dexie.getDatabaseNames()) await Dexie.delete(name);
});

describe('updating the app', () => {
  it('fetches, downloads with a fresh token, says that the music stops and installs', async () => {
    const app = await start();
    app.state.answers = [
      [missing('windows-nsis')],
      [entry('windows-nsis', { state: 'fetching', job_id: 'job-1', url: null })],
      [entry('windows-nsis')],
    ];
    app.native.update.progress = [{ received: 500, total: 1000 }];
    await app.connect();
    const events: string[] = [];
    const player = usePlayerStore();
    const leave = player.leave;
    vi.spyOn(player, 'leave').mockImplementation(async () => {
      events.push(`leave after ${app.commands('update_download').length} download`);
      await leave();
      events.push(`left before ${app.commands('update_install').length} install`);
    });
    await app.shown('update-install');
    expect(app.commands('update_download')).toHaveLength(0);
    expect(app.find('update-keychain').exists()).toBe(false);
    const renewed = app.state.token;

    await app.click('update-install');
    expect(app.find('update-progress').text()).toContain('Dein Server holt die neue Version');
    await vi.advanceTimersByTimeAsync(2 * POLL_MS);

    await vi.waitFor(() => expect(app.find('update-progress').text()).toContain('startet neu'));
    expect(app.find('update-progress').text()).toContain('Die Musik auf diesem Computer');
    expect(events).toEqual([]);
    expect(app.requests(`POST ${SERVER}/api/v1/apps/windows-nsis/fetch`)).toBe(1);
    expect(app.state.token).not.toBe(renewed);
    expect(app.commands('update_download')[0]!.args).toEqual({ token: app.state.token });

    await app.installed();
    expect(events).toEqual(['leave after 1 download', 'left before 0 install']);
    // The way out of quitting, without the end.
    expect(app.commands('app_quit')).toHaveLength(0);
  });

  it('says on macOS before the update that the system will ask for the password', async () => {
    const app = await start({ system: 'macos' });
    await app.connect();

    await app.shown('update-keychain');
    const text = app.find('update-keychain').text();
    expect(text).toContain('Passwort deines Macs');
    expect(text).toContain('Immer erlauben');
    expect(text).toContain('meldest du dich neu an');
    expect(app.commands('update_download')).toHaveLength(0);
  });

  // @scenario client-apps > Updating the app from the server > App too old for the server's protocol
  it('offers and installs the update also if the server refuses the protocol', async () => {
    const app = await start();
    await app.open();
    app.socket().serverClose(4426);
    await flushPromises();

    await app.click('update-install');
    await vi.waitFor(() => expect(app.commands('update_download')).toHaveLength(1));
    await app.installed();
  });

  // @scenario client-apps > Updating the app from the server > Update postponed
  it('installs nothing and stays usable after "Later", until the next start', async () => {
    const app = await start();
    await app.connect();

    await app.click('update-later');

    expect(app.find('version-notice').exists()).toBe(false);
    // Also a newer version of the server does not bring the notice back.
    app.state.version = '0.4.0';
    app.socket().serverClose(1001);
    await vi.waitFor(() => expect(app.net.sockets).toHaveLength(2), { timeout: 3_000 });
    await app.connect();
    await vi.waitFor(() => expect(app.requests(`GET ${SERVER}/api/v1/health`)).toBe(2));
    await flushPromises();
    expect(app.find('version-notice').exists()).toBe(false);
    expect(app.commands('update_download')).toHaveLength(0);
    expect(app.commands('update_install')).toHaveLength(0);
    expect(app.wrapper.text()).toContain('Verbunden · live');
  });

  // @scenario client-apps > Updating the app from the server > Linux or unencrypted connection
  it.each([
    ['linux', 'linux-rpm', 'anthology.rpm'],
    ['insecure', 'windows-nsis', 'anthology-setup.exe'],
  ] as const)(
    'offers the package for download and installs nothing itself (%s)',
    async (system, id, name) => {
      const app = await start({ system });
      await app.connect();

      await app.shown('update-by-hand');
      expect(app.find('update-install').exists()).toBe(false);
      expect(app.find('update-manual').attributes('href')).toContain(
        '/de/guide/desktop-app#update',
      );
      await app.click(`update-save-${id}`);

      await app.shown('update-saved');
      expect(app.commands('save_url').map((call) => call.args)).toEqual([
        expect.objectContaining({ path: `/api/v1/media/apps/${id}?signature=s`, name }),
      ]);
      expect(app.commands('update_download')).toHaveLength(0);
      expect(app.commands('update_install')).toHaveLength(0);
    },
  );

  // @scenario client-apps > Updating the app from the server > App outside the applications folder
  it('asks to move an app into the applications folder first', async () => {
    const app = await start({ system: 'not_installed' });
    await app.connect();

    await app.shown('update-move');
    expect(app.find('update-move').text()).toContain('Programme');
    expect(app.find('update-install').exists()).toBe(false);
    expect(app.commands('update_install')).toHaveLength(0);
    expect(app.find('update-keychain').exists()).toBe(false);
    expect(app.find('update-later').exists()).toBe(true);
  });

  // @scenario client-apps > Updating the app from the server > Package not available
  it.each([
    ['failed', 'unreachable', 'Dein Server erreicht die Versionsseite nicht'],
    ['unavailable', 'switched_off', 'ist das Holen von Paketen ausgeschaltet'],
  ])('names the reason and stays usable (%s)', async (status, reason, text) => {
    const app = await start();
    app.state.answers = [[missing('windows-nsis')]];
    app.state.fetched = (id) => missing(id, { state: status, reason, can_fetch: false });
    if (status === 'unavailable') app.state.answers = [[app.state.fetched('windows-nsis')]];
    await app.connect();

    await app.click('update-install');

    await vi.waitFor(() => expect(app.find('update').text()).toContain(text));
    expect(app.find('version-releases').attributes('href')).toBe(RELEASES);
    expect(app.commands('update_download')).toHaveLength(0);
    expect(app.commands('update_install')).toHaveLength(0);
    expect(app.wrapper.text()).toContain('Verbunden · live');
    expect(app.find('update-install').text()).toBe('Erneut versuchen');
  });

  it('asks the server again and tries once more after a failed download', async () => {
    const app = await start();
    await app.connect();
    app.native.update.downloadCode = 'update_failed';

    await app.click('update-install');

    await vi.waitFor(() =>
      expect(app.find('update').text()).toContain('nicht geladen oder installiert'),
    );
    expect(app.commands('update_download')).toHaveLength(2);
    expect(app.requests(`GET ${SERVER}/api/v1/apps`)).toBe(2);
  });

  it('does not try a refused update again', async () => {
    const app = await start();
    await app.connect();
    app.native.update.downloadCode = 'update_refused';

    await app.click('update-install');

    await vi.waitFor(() => expect(app.find('update').text()).toContain('Prüfung nicht bestanden'));
    expect(app.commands('update_download')).toHaveLength(1);
    expect(app.commands('update_install')).toHaveLength(0);
  });

  it('stays usable if installing fails', async () => {
    const app = await start();
    await app.connect();
    app.native.update.installCode = 'update_failed';
    const resume = vi.spyOn(usePlayerStore(), 'start');

    await app.click('update-install');
    await app.installed();

    await vi.waitFor(() => expect(app.find('update-install').text()).toBe('Erneut versuchen'));
    expect(resume).toHaveBeenCalled();
    expect(app.commands('app_quit')).toHaveLength(0);
  });

  it('links the releases for a server that runs no release', async () => {
    const app = await start({ release: false });
    await app.connect();

    await app.shown('version-notice');
    expect(app.find('version-releases').attributes('href')).toBe(RELEASES);
    expect(app.find('update-install').exists()).toBe(false);
    expect(app.commands('update_state')).toHaveLength(0);
  });

  it('offers the update also for a patch version', async () => {
    const app = await start({ server: '0.2.1' });
    await app.connect();

    await app.shown('update-install');
  });

  it('compares once a day too', async () => {
    const app = await start({ server: '0.2.0' });
    await app.connect();
    await vi.waitFor(() => expect(app.requests(`GET ${SERVER}/api/v1/health`)).toBe(1));
    expect(app.find('version-notice').exists()).toBe(false);

    app.state.version = '0.3.0';
    await vi.advanceTimersByTimeAsync(CHECK_INTERVAL_MS);

    await app.shown('update-install');
  });
});

describe('the section "Apps" in the app', () => {
  it('shows that the app is current, without packages', async () => {
    const app = await start({ server: '0.2.0', path: '/settings' });
    await app.connect();

    await vi.waitFor(() =>
      expect(app.find('update-state').text()).toContain('passt zu deinem Server'),
    );
    expect(app.find('update-install').exists()).toBe(false);
    expect(app.requests(`GET ${SERVER}/api/v1/apps`)).toBe(0);
  });

  it('still offers a postponed update and shows what is happening', async () => {
    const app = await start({ path: '/settings' });
    await app.connect();
    await app.click('update-later');

    expect(app.find('update-state').text()).toContain('neuere Version: 0.3.0');
    await app.click('update-install');
    await vi.waitFor(() => expect(app.commands('update_download')).toHaveLength(1));
    expect(app.find('update-progress').exists()).toBe(true);
    await app.installed();
  });
});

describe('the stored sign-in after an update', () => {
  // @scenario client-apps > Updating the app from the server > Access to the sign-in refused after an update
  it('asks for a new sign-in to the same server and stays usable', async () => {
    // As after the restart: the entry is there, but the user refused the system's question.
    const native = fakeNative({
      server: { url: SERVER, deviceId: 'device-1', insecureConfirmed: false },
      token: 'device-1.stored',
    });
    native.available = false;
    const net = network({
      [`GET ${SERVER}/api/v1/setup`]: () => json({ required: false }),
      [`GET ${SERVER}/api/v1/health`]: () =>
        json({ status: 'ok', version: '0.2.0', release: true }),
      [`POST ${SERVER}/api/v1/auth/login`]: () => json(tokens({ role: 'listener' })),
    });
    const app = await startApp(native, { path: '/local/albums' });

    expect(app.router.currentRoute.value.name).toBe('login');
    expect(app.wrapper.find('[data-testid="current-server"]').text()).toBe(SERVER);
    await app.wrapper.find('input[autocomplete="username"]').setValue('anna');
    await app.wrapper.find('input[autocomplete="current-password"]').setValue('secret secret');
    await app.wrapper.find('form').trigger('submit');

    await vi.waitFor(() => expect(app.router.currentRoute.value.name).toBe('library-albums'));
    await vi.waitFor(() => expect(net.sockets.length).toBeGreaterThan(0));
    expect(native.server?.url).toBe(SERVER);
    expect(net.requests).not.toContain(`POST ${SERVER}/api/v1/auth/refresh`);
  });
});
