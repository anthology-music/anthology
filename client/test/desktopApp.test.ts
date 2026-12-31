/**
 * The desktop app from its start: choosing and changing the server, and where the sign-in is
 * kept (spec: client-apps). The native side is faked, everything else is the real client.
 */
import 'fake-indexeddb/auto';

import { flushPromises } from '@vue/test-utils';
import Dexie from 'dexie';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { setServices } from '@/services';
import { SyncCache } from '@/sync/cache';

import { bridge, endApps, network, startApp } from './fakeApp';
import { checked, fakeNative, type FakeNative } from './fakeNative';
import { json, tokens } from './fakeServer';

vi.mock('@tauri-apps/api/core', () => ({
  invoke: (command: string, args?: unknown, options?: unknown) =>
    bridge.native!.invoke(command, args, options),
}));
vi.mock('@tauri-apps/api/event', () => ({
  listen: (event: string, listener: (event: { payload: unknown }) => void) =>
    bridge.native!.listen(event, listener),
}));

const OLD = 'https://old.example.org';
const NEW = 'https://new.example.org';
const signedInAt = (url: string) =>
  fakeNative({
    server: { url, deviceId: 'device-1', insecureConfirmed: false },
    token: 'device-1.stored',
  });

/** A server that signs anybody in. */
const serving = (url: string) => ({
  [`POST ${url}/api/v1/auth/refresh`]: () => json(tokens()),
  [`POST ${url}/api/v1/auth/login`]: () => json(tokens()),
  [`POST ${url}/api/v1/auth/logout`]: () => new Response(null, { status: 204 }),
  [`GET ${url}/api/v1/setup`]: () => json({ required: false }),
  [`GET ${url}/api/v1/health`]: () => json({ status: 'ok' }),
});

type App = Awaited<ReturnType<typeof startApp>>;

const route = (app: App) => app.router.currentRoute.value.name;

async function enter(app: App, address: string) {
  await app.wrapper.find('[data-testid="server-address"] input, input').setValue(address);
  await app.wrapper.find('form.server-form').trigger('submit');
  await flushPromises();
}

async function signIn(app: App) {
  const inputs = app.wrapper.findAll('input');
  await inputs[0]!.setValue('admin');
  await inputs[1]!.setValue('correct horse');
  await app.wrapper.find('form').trigger('submit');
  await flushPromises();
}

/** Nothing outside the credential store holds a token. */
function expectNoTokenWritten(native: FakeNative) {
  expect(JSON.stringify({ ...localStorage })).not.toContain('refresh');
  expect(JSON.stringify(native.commands('server_set'))).not.toContain('refresh');
}

afterEach(async () => {
  endApps();
  setServices(null);
  vi.unstubAllGlobals();
  vi.useRealTimers();
  document.body.innerHTML = '';
  localStorage.clear();
  for (const name of await Dexie.getDatabaseNames()) await Dexie.delete(name);
});

describe('choosing the server', () => {
  async function fresh(address: string, url: string, outcome = checked(url)) {
    const native = fakeNative();
    native.checks.set(address, outcome);
    const net = network(serving(url));
    const app = await startApp(native);
    expect(route(app)).toBe('server');
    await enter(app, address);
    return { native, net, app };
  }

  // @scenario client-apps > Choosing the server > Address without scheme
  it('uses the HTTPS address and shows the sign-in', async () => {
    const { native, net, app } = await fresh('music.example.org', 'https://music.example.org');

    expect(native.server).toEqual({
      url: 'https://music.example.org',
      deviceId: null,
      insecureConfirmed: false,
    });
    expect(app.reload).toHaveBeenCalledOnce();

    const next = await startApp(native);
    expect(route(next)).toBe('login');
    expect(net.requests).toContain('GET https://music.example.org/api/v1/setup');
  });

  // @scenario client-apps > Choosing the server > Server in the home network
  it('says that HTTP is not encrypted and uses it after the user confirms', async () => {
    const url = 'http://192.168.1.10:8400';
    const { native, app } = await fresh('192.168.1.10:8400', url);

    expect(app.wrapper.find('[data-testid="server-insecure"]').text()).toContain(
      'nicht verschlüsselt',
    );
    expect(native.server).toBeNull();

    await app.wrapper.find('[data-testid="server-confirm"]').trigger('click');
    await flushPromises();

    expect(native.server).toEqual({ url, deviceId: null, insecureConfirmed: true });
    expect(route(await startApp(native))).toBe('login');
  });

  async function refused(outcome: 'not_anthology' | 'too_old', text: string) {
    const url = 'https://music.example.org';
    const { native, app } = await fresh('music.example.org', url, checked(url, outcome));

    expect(app.wrapper.find('[data-testid="server-problem"]').text()).toContain(text);
    expect(native.commands('server_set')).toHaveLength(0);
    expect(native.server).toBeNull();
  }

  // @scenario client-apps > Choosing the server > Not an Anthology server
  it('says that no Anthology server was found, and stores nothing', async () => {
    await refused('not_anthology', 'kein Anthology-Server gefunden');
  });

  // @scenario client-apps > Choosing the server > Server too old for the app
  it('says that the server has to be updated', async () => {
    await refused('too_old', 'aktualisiert werden');
  });

  it('names a certificate the computer does not trust and asks nothing else', async () => {
    const url = 'https://music.example.org';
    const { native, net, app } = await fresh('music.example.org', url, checked(url, 'certificate'));

    expect(app.wrapper.find('[data-testid="server-problem"]').text()).toContain('Zertifikat');
    expect(app.wrapper.find('[data-testid="server-confirm"]').exists()).toBe(false);
    expect(native.server).toBeNull();
    expect(net.requests).toEqual([]);
  });

  it('says that the system blocks a server only the app itself reaches', async () => {
    const url = 'https://music.example.org';
    const native = fakeNative();
    native.checks.set('music.example.org', checked(url));
    network(serving(url)).down.add(url);
    const app = await startApp(native);

    await enter(app, 'music.example.org');

    expect(app.wrapper.find('[data-testid="server-problem"]').text()).toContain('blockiert');
    expect(native.server).toBeNull();
  });

  // @scenario client-apps > Choosing the server > Server settings over HTTP
  it('shows in the server settings that the connection is not encrypted', async () => {
    const url = 'http://192.168.1.10:8400';
    const native = signedInAt(url);
    network(serving(url));

    const app = await startApp(native, { path: '/settings' });

    expect(app.wrapper.find('[data-testid="server-url"]').text()).toBe(url);
    expect(app.wrapper.find('[data-testid="server-encryption"]').text()).toContain(
      'Die Verbindung ist nicht verschlüsselt (HTTP).',
    );
  });
});

describe('signed out', () => {
  // @scenario client-apps > Choosing the server > Signed out
  it.each([
    ['login', false],
    ['setup', true],
  ])('names the server on the %s page and offers to change it', async (page, required) => {
    const native = fakeNative({
      server: { url: OLD, deviceId: null, insecureConfirmed: false },
    });
    network({ ...serving(OLD), [`GET ${OLD}/api/v1/setup`]: () => json({ required }) });
    const app = await startApp(native);
    expect(route(app)).toBe(page);
    expect(app.wrapper.find('[data-testid="current-server"]').text()).toBe(OLD);

    await app.wrapper.find('[data-testid="current-server-change"]').trigger('click');
    await vi.waitFor(() => expect(route(app)).toBe('server'));
    await flushPromises();

    // And back, without changing anything.
    await app.wrapper.find('[data-testid="server-cancel"]').trigger('click');
    await vi.waitFor(() => expect(route(app)).toBe(page));
    expect(native.commands('server_set')).toHaveLength(0);
  });
});

describe('changing the server', () => {
  /** Signed in at the old server, with cached lists of it, asking for the new one. */
  async function changing({ newOutcome = 'ok' as const } = {}) {
    const native = signedInAt(OLD);
    native.checks.set('new.example.org', checked(NEW, newOutcome));
    const net = network({ ...serving(OLD), ...serving(NEW) });
    const app = await startApp(native, { path: '/settings' });
    const cache = new SyncCache(`anthology-sync|${OLD}`);
    await cache.putRows('list', 0, [{ id: '1', data: { title: 'Of the old server' } }]);
    cache.close();
    await app.wrapper.find('[data-testid="server-change"]').trigger('click');
    await flushPromises();
    return { native, net, app };
  }

  async function submitDialog(address: string) {
    const input = document.body.querySelector<HTMLInputElement>('.server-form input')!;
    input.value = address;
    input.dispatchEvent(new Event('input'));
    document.body.querySelector('form.server-form')!.dispatchEvent(new Event('submit'));
    await flushPromises();
  }

  const reloaded = (app: App) => vi.waitFor(() => expect(app.reload).toHaveBeenCalled());

  // @scenario client-apps > Changing the server > Moving to another server
  it('signs out, deletes the cached lists and shows the sign-in of the new server', async () => {
    const { native, net, app } = await changing();
    localStorage.setItem('anthology.language', 'en');
    const old = app.services;
    // What had happened when the web engine's data were cleared.
    let atClearing: { databases: string[]; url: string | undefined } | undefined;
    const invoke = native.invoke;
    native.invoke = async (command, args, options) => {
      if (command === 'web_data_clear') {
        atClearing = { databases: await Dexie.getDatabaseNames(), url: native.server?.url };
      }
      return invoke(command, args, options);
    };
    // A write of the old server's lists is on its way while the app leaves.
    const cache = (old.sync as unknown as { cache: SyncCache }).cache;
    const writing = cache.putRows('list', 1, [{ id: '2', data: {} }]);

    await submitDialog('new.example.org');
    await reloaded(app);
    await writing;
    // A late one must not bring the database back.
    await cache.putRows('list', 2, [{ id: '3', data: {} }]);

    expect(net.requests).toContain(`POST ${OLD}/api/v1/auth/logout`);
    expect(native.secrets.size).toBe(0);
    expect(native.server).toEqual({ url: NEW, deviceId: null, insecureConfirmed: false });
    expect(await Dexie.getDatabaseNames()).not.toContain(`anthology-sync|${OLD}`);
    const order = native.calls
      .map((call) => call.command)
      .filter((command) => /^(secret_delete|web_data_clear|server_set)$/.test(command));
    // The sign-in goes while the old server still names it, then the web engine's data, then
    // the new address is written.
    expect(order.slice(-2)).toEqual(['web_data_clear', 'server_set']);
    expect(order.indexOf('secret_delete')).toBeLessThan(order.indexOf('web_data_clear'));
    expect(atClearing!.url).toBe(OLD);
    expect(atClearing!.databases).not.toContain(`anthology-sync|${OLD}`);
    expect(localStorage.getItem('anthology.language')).toBe('en');

    const next = await startApp(native);
    expect(route(next)).toBe('login');
    expect(net.requests).toContain(`GET ${NEW}/api/v1/setup`);
    const newCache = (next.services.sync as unknown as { cache: SyncCache }).cache;
    expect(newCache.name).toBe(`anthology-sync|${NEW}`);
    expect(await newCache.rows.count()).toBe(0);
  });

  // @scenario client-apps > Changing the server > Previous server not reachable
  it('changes although the previous server is gone, and removes its sign-in', async () => {
    const { native, net, app } = await changing();
    net.down.add(OLD);

    await submitDialog('new.example.org');
    await reloaded(app);

    expect(native.server?.url).toBe(NEW);
    expect(native.secrets.size).toBe(0);
    expect(native.commands('secret_delete')).not.toHaveLength(0);
  });

  it('changes the server although the web engine cannot be cleared', async () => {
    const { native, app } = await changing();
    native.refuseClear = true;

    await submitDialog('new.example.org');
    await reloaded(app);

    expect(native.server?.url).toBe(NEW);
  });

  /** The change stopped halfway: it says so, and both ways on work. */
  async function expectUsableAfterFailure(app: App) {
    const problem = () => document.body.querySelector('[data-testid="server-problem"]');
    await vi.waitFor(() =>
      expect(problem()?.textContent).toContain('konnte nicht gewechselt werden'),
    );
    const connect = document.body.querySelector<HTMLButtonElement>(
      'form.server-form button[type="submit"]',
    )!;
    expect(connect.disabled).toBe(false);
    expect(connect.querySelector('.q-spinner')).toBeNull();
    expect(app.reload).not.toHaveBeenCalled();
  }

  function cancel() {
    document.body.querySelector<HTMLElement>('[data-testid="server-cancel"]')!.click();
  }

  it('says that the change failed if the cache cannot be deleted, and can try again', async () => {
    const { native, app } = await changing();
    const deletion = vi.spyOn(Dexie, 'delete').mockRejectedValueOnce(new Error('blocked'));

    await submitDialog('new.example.org');

    await expectUsableAfterFailure(app);
    expect(native.server?.url).toBe(OLD);
    await submitDialog('new.example.org');
    await reloaded(app);
    expect(native.server?.url).toBe(NEW);
    deletion.mockRestore();
  });

  it('says that the change failed if the address cannot be written, and reloads on cancel', async () => {
    const { native, app } = await changing();
    native.refuseServerSet = true;

    await submitDialog('new.example.org');

    await expectUsableAfterFailure(app);
    expect(native.server?.url).toBe(OLD);
    cancel();
    expect(app.reload).toHaveBeenCalledOnce();
  });

  it('keeps the first choice usable if the address cannot be written', async () => {
    const native = fakeNative();
    native.checks.set('new.example.org', checked(NEW));
    native.refuseServerSet = true;
    network(serving(NEW));
    const app = await startApp(native);

    await enter(app, 'new.example.org');

    expect(app.wrapper.find('[data-testid="server-problem"]').text()).toContain(
      'konnte nicht gespeichert werden',
    );
    const connect = app.wrapper.find('form.server-form button[type="submit"]');
    expect(connect.attributes('disabled')).toBeUndefined();
    expect(app.reload).not.toHaveBeenCalled();
  });

  // @scenario client-apps > Changing the server > New server does not answer
  it('stays connected and signed in if the new address cannot be used', async () => {
    const { native, app } = await changing();

    await submitDialog('nowhere.example.org');

    expect(document.body.querySelector('[data-testid="server-problem"]')!.textContent).toContain(
      'nicht erreichbar',
    );
    expect(native.server?.url).toBe(OLD);
    expect(native.storedToken()).not.toBeNull();
    expect(app.services.session.signedIn).toBe(true);
    expect(app.reload).not.toHaveBeenCalled();
    expect(await Dexie.getDatabaseNames()).toContain(`anthology-sync|${OLD}`);
  });

  it('changes nothing for the address the app already uses', async () => {
    const { native, app } = await changing();
    native.checks.set('old.example.org', checked(OLD));

    await submitDialog('old.example.org');

    expect(app.services.session.signedIn).toBe(true);
    expect(app.reload).not.toHaveBeenCalled();
    expect(native.storedToken()).not.toBeNull();
  });
});

describe('the app at its start', () => {
  // @scenario client-apps > Desktop app > Start without a network
  it('opens, says that the server is not reachable and keeps the sign-in', async () => {
    const native = signedInAt(OLD);
    network(serving(OLD)).down.add(OLD);

    const app = await startApp(native);

    expect(route(app)).toBe('unreachable');
    expect(app.wrapper.text()).toContain('Server nicht erreichbar');
    expect(app.wrapper.find('[data-testid="unreachable-retry"]').exists()).toBe(true);
    expect(app.wrapper.find('[data-testid="unreachable-change"]').exists()).toBe(true);
    expect(native.storedToken()).toBe('device-1.stored');
  });

  it('names an expired certificate instead of only "not reachable"', async () => {
    const native = signedInAt(OLD);
    native.checks.set(OLD, checked(OLD, 'certificate'));
    network(serving(OLD)).down.add(OLD);

    const app = await startApp(native);

    expect(app.wrapper.find('[data-testid="unreachable-reason"]').text()).toContain('Zertifikat');
  });
});

describe('safe storage of the sign-in', () => {
  async function started(native: FakeNative) {
    const net = network(serving(OLD));
    const app = await startApp(native);
    return { net, app };
  }
  const chosen = () =>
    fakeNative({ server: { url: OLD, deviceId: null, insecureConfirmed: false } });
  const notKept = (app: App) => app.wrapper.find('[data-testid="sign-in-not-kept"]');

  // @scenario client-apps > Safe storage of the sign-in > Restart
  it('is still signed in after quitting and starting again', async () => {
    const native = chosen();
    const { app } = await started(native);
    await signIn(app);
    expect(native.storedToken()).toMatch(/^device-1\.refresh-/);
    expect(native.server?.deviceId).toBe('device-1');
    expect(notKept(app).exists()).toBe(false);
    app.wrapper.unmount();

    const again = await startApp(native);

    expect(again.services.session.signedIn).toBe(true);
    expect(route(again)).not.toBe('login');
    expectNoTokenWritten(native);
  });

  // @scenario client-apps > Safe storage of the sign-in > No credential store
  it('says that the sign-in ends with the app, and writes it nowhere else', async () => {
    const native = chosen();
    native.available = false;
    const { app } = await started(native);
    expect(notKept(app).text()).toContain('endet, wenn du die App beendest');

    await signIn(app);

    expect(app.services.session.signedIn).toBe(true);
    expect(notKept(app).text()).toContain('endet, wenn du die App beendest');
    expect(native.secrets.size).toBe(0);
    expectNoTokenWritten(native);
  });

  // @scenario client-apps > Safe storage of the sign-in > Credential store fails later
  it.each([
    ['the old entry is deleted', false],
    ['the deletion fails too', true],
  ])('keeps the user signed in when a renewal is not stored and %s', async (_, refuseDelete) => {
    const native = chosen();
    const { app } = await started(native);
    await signIn(app);
    native.refuseWrite = true;
    native.refuseDelete = refuseDelete;
    let presented = '';
    const { session } = app.services;
    const net = network({
      ...serving(OLD),
      [`POST ${OLD}/api/v1/auth/refresh`]: async (request) => {
        presented = ((await request.json()) as { refresh_token: string }).refresh_token;
        return json(tokens());
      },
    });

    await session.refresh();
    await flushPromises();

    expect(session.signedIn).toBe(true);
    expect(notKept(app).text()).toContain('endet, wenn du die App beendest');
    const outdated = presented;
    await session.refresh();
    // The running app goes on with the new token, the next start finds none.
    expect(presented).not.toBe(outdated);
    expect(native.storedToken()).toBeNull();
    app.wrapper.unmount();
    setServices(null);
    net.requests.length = 0;
    native.quit();
    const again = await startApp(native);
    expect(route(again)).toBe('login');
    expect(net.requests).not.toContain(`POST ${OLD}/api/v1/auth/refresh`);
    await session.clear();
  });

  it('stays signed out after a restart if the entry cannot be deleted', async () => {
    const native = signedInAt(OLD);
    const { app } = await started(native);
    native.refuseDelete = true;

    await app.services.session.logout();

    expect(native.secrets.size).toBe(1);
    expect(route(await startApp(native))).toBe('login');
  });

  it('says what it waits for while the system asks to unlock the store', async () => {
    const native = chosen();
    network(serving(OLD));
    let unlock!: () => void;
    const original = native.invoke;
    native.invoke = (command, args, options) =>
      command === 'secret_get'
        ? new Promise<void>((resolve) => (unlock = resolve)).then(() =>
            original(command, args, options),
          )
        : original(command, args, options);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const note = () => document.body.querySelector('[data-testid="waiting-note"]');

    const starting = startApp(native);
    await vi.advanceTimersByTimeAsync(500);
    expect(note()).toBeNull();
    await vi.advanceTimersByTimeAsync(600);
    expect(note()!.textContent).toContain('Schlüsselbund');

    unlock();
    await starting;
    expect(note()).toBeNull();
  });

  it('stores one after the other, so that a removal does not overtake a write', async () => {
    const native = chosen();
    const { app } = await started(native);
    // Every write of the token waits until the store is opened.
    let open!: () => void;
    const gate = new Promise<void>((resolve) => (open = resolve));
    let waiting = false;
    const original = native.invoke;
    native.invoke = (command, args, options) => {
      if (command !== 'secret_set') return original(command, args, options);
      waiting = true;
      return gate.then(() => original(command, args, options));
    };

    const signingIn = app.services.session.login('admin', 'secret');
    await vi.waitFor(() => expect(waiting).toBe(true));
    const signingOut = app.services.session.logout();
    await flushPromises();
    expect(native.commands('secret_delete')).toHaveLength(0);
    open();
    await Promise.all([signingIn, signingOut]);

    expect(native.secrets.size).toBe(0);
  });
});
