/**
 * Connecting the installed app by a link with a code, and the web client's button for it
 * (spec: client-apps, Connecting the app from the browser).
 */
import 'fake-indexeddb/auto';

import { flushPromises } from '@vue/test-utils';
import Dexie from 'dexie';
import { QDialog } from 'quasar';
import { afterEach, describe, expect, it, vi } from 'vitest';

import ConnectApp from '@/features/client-apps/components/ConnectApp.vue';
import ConnectDialog from '@/features/client-apps/components/ConnectDialog.vue';
import { connectLink, CONNECTED_MARKER } from '@/features/client-apps/connect';
import { setServices } from '@/services';

import capacitorConfig from '../src-capacitor/capacitor.config.json';
import { bridge, network, startApp } from './fakeApp';
import { checked, fakeNative, type FakeNative } from './fakeNative';
import { type Handler, json, tokens } from './fakeServer';
import { fakeServices, mountWithApp } from './mount';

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
const OTHER = 'https://other.example.org';
const CODE = 'the-code';

afterEach(async () => {
  setServices(null);
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  document.body.innerHTML = '';
  localStorage.clear();
  sessionStorage.clear();
  for (const name of await Dexie.getDatabaseNames()) await Dexie.delete(name);
});

const signedInAt = (url: string) =>
  fakeNative({
    server: { url, deviceId: 'device-1', insecureConfirmed: false },
    token: 'device-1.stored',
  });

const signedIn = () => ({ ...tokens(), user: { ...tokens().user, display_name: 'Kid' } });

/** A server that takes the code and the sign-ins it gives out. */
const serving = (url: string, redeem = () => json(signedIn())) => ({
  [`POST ${url}/api/v1/auth/codes/redeem`]: redeem,
  [`POST ${url}/api/v1/auth/refresh`]: () => json(signedIn()),
  [`POST ${url}/api/v1/auth/logout`]: () => new Response(null, { status: 204 }),
  [`GET ${url}/api/v1/setup`]: () => json({ required: false }),
  [`GET ${url}/api/v1/health`]: () => json({ status: 'ok' }),
});

const inBody = (testId: string) =>
  document.body.querySelector<HTMLElement>(`[data-testid="${testId}"]`);

async function click(testId: string): Promise<void> {
  inBody(testId)!.click();
  await flushPromises();
}

type App = Awaited<ReturnType<typeof startApp>>;

async function open(native: FakeNative, server: string): Promise<void> {
  native.open({ server, code: CODE });
  await flushPromises();
}

/** Connecting is done when the interface is loaded afresh. */
const connected = (app: App) => vi.waitFor(() => expect(app.reload).toHaveBeenCalledOnce());

const redemptions = (requests: string[]) =>
  requests.filter((request) => request.includes('/auth/codes/redeem'));

/** Whether the question and the result are open. */
const openDialogs = (app: App) =>
  app.wrapper
    .findComponent(ConnectDialog)
    .findAllComponents(QDialog)
    .map((dialog) => dialog.props('modelValue'));

/** The app's next start, as the reload does it. */
async function reloaded(native: FakeNative): Promise<App> {
  document.body.innerHTML = '';
  return startApp(native);
}

/** The connection and the sign-in are those the app had. */
function expectUntouched(native: FakeNative, app: App, url: string) {
  expect(native.server).toEqual({ url, deviceId: 'device-1', insecureConfirmed: false });
  expect(native.storedToken()).toMatch(/^device-1\./);
  expect(app.services.session.signedIn).toBe(true);
  expect(
    native.commands('server_set').filter((call) => JSON.stringify(call).includes(NEW)),
  ).toEqual([]);
  expect(app.reload).not.toHaveBeenCalled();
}

describe('a new app', () => {
  // @scenario client-apps > Connecting the app from the browser > New app
  it('is connected and signed in after the confirmation', async () => {
    const native = fakeNative();
    native.link = { server: NEW, code: CODE };
    native.checks.set(NEW, checked(NEW));
    const bodies: unknown[] = [];
    const net = network({
      ...serving(NEW),
      [`POST ${NEW}/api/v1/auth/codes/redeem`]: async (request) => {
        bodies.push(await request.json());
        expect(request.redirect).toBe('error');
        return json(signedIn());
      },
    });
    const app = await startApp(native);

    expect(inBody('connect-server')!.textContent).toContain(NEW);
    expect(net.requests).toEqual([]);
    expect(native.commands('check_server')).toEqual([]);

    await click('connect-confirm');
    await connected(app);

    expect(bodies).toEqual([
      {
        code: CODE,
        device: { name: 'studio-pc', type: 'desktop', platform: 'Linux x86_64', id: null },
      },
    ]);
    expect(native.server).toEqual({ url: NEW, deviceId: 'device-1', insecureConfirmed: false });
    expect(native.storedToken()).toMatch(/^device-1\.refresh-/);
    expect(JSON.stringify({ ...localStorage, ...sessionStorage })).not.toContain(CODE);
    expect(JSON.stringify({ ...localStorage, ...sessionStorage })).not.toContain('refresh');

    const next = await reloaded(native);
    expect(next.services.session.signedIn).toBe(true);
    expect(inBody('connect-done')!.textContent).toContain('Angemeldet als Kid');
    expect(inBody('connect-dialog')).toBeNull();
    // Said once: the next reload says nothing.
    expect(sessionStorage.getItem(CONNECTED_MARKER)).toBeNull();
  });

  it('keeps the question and the result open while the app goes to its first page', async () => {
    const native = fakeNative();
    native.link = { server: NEW, code: CODE };
    native.checks.set(NEW, checked(NEW));
    network(serving(NEW));
    const app = await startApp(native);

    await app.wrapper.vm.$router.push({ path: '/server', query: { later: '1' } });
    await flushPromises();
    expect(openDialogs(app)).toEqual([true, false]);

    await click('connect-confirm');
    await connected(app);
    const next = await reloaded(native);
    await next.wrapper.vm.$router.push('/settings');
    await flushPromises();
    expect(openDialogs(next)).toEqual([false, true]);
  });

  it('takes a link that arrives while it runs, and offers cancelling first', async () => {
    const native = fakeNative();
    const net = network(serving(NEW));
    await startApp(native);
    expect(inBody('connect-dialog')).toBeNull();

    await open(native, NEW);

    expect(inBody('connect-server')!.textContent).toContain(NEW);
    expect(inBody('connect-cancel')!.hasAttribute('data-autofocus')).toBe(true);
    expect(inBody('connect-insecure')).toBeNull();
    expect(inBody('connect-leaving')).toBeNull();
    expect(net.requests).toEqual([]);
  });

  it('warns that an address without encryption can be read along', async () => {
    const url = 'http://192.168.1.10:8400';
    const native = fakeNative();
    native.link = { server: url, code: CODE };
    native.checks.set(url, checked(url));
    network(serving(url));
    const app = await startApp(native);

    expect(inBody('connect-server')!.textContent).toContain(url);
    expect(inBody('connect-insecure')!.textContent).toContain('nicht verschlüsselt');

    await click('connect-confirm');
    await connected(app);
    expect(native.server).toEqual({ url, deviceId: 'device-1', insecureConfirmed: true });
  });
});

describe('a connected app', () => {
  async function started(native = signedInAt(OLD), routes = {}) {
    native.checks.set(NEW, checked(NEW));
    const net = network({ ...serving(OLD), ...serving(NEW), ...routes });
    const app = await startApp(native);
    net.requests.length = 0;
    return { native, net, app };
  }

  // @scenario client-apps > Connecting the app from the browser > Link of a foreign website
  it('contacts nothing and keeps everything when the user declines', async () => {
    const { native, net, app } = await started();

    await open(native, NEW);
    await click('connect-cancel');

    expect(net.requests).toEqual([]);
    expect(native.commands('check_server')).toEqual([]);
    expectUntouched(native, app, OLD);
  });

  // @scenario client-apps > Connecting the app from the browser > App connected to another server
  it('names both servers and changes to the new one after the confirmation', async () => {
    const { native, net, app } = await started();

    await open(native, NEW);
    expect(inBody('connect-server')!.textContent).toContain(NEW);
    expect(inBody('connect-leaving')!.textContent).toContain(OLD);
    expect(net.requests).toEqual([]);

    await click('connect-confirm');
    await connected(app);

    expect(net.requests).toContain(`POST ${OLD}/api/v1/auth/logout`);
    expect(native.server).toEqual({ url: NEW, deviceId: 'device-1', insecureConfirmed: false });
    expect(native.secrets.has(OLD)).toBe(false);
    expect(native.secrets.get(NEW)).toMatch(/^device-1\.refresh-/);
  });

  // @scenario client-apps > Connecting the app from the browser > Code expired
  it('says so and keeps the previous connection and sign-in', async () => {
    const { native, app } = await started(signedInAt(OLD), {
      [`POST ${NEW}/api/v1/auth/codes/redeem`]: () => json({ detail: 'invalid_code' }, 401),
    });

    await open(native, NEW);
    await click('connect-confirm');

    expect(inBody('connect-problem')!.textContent).toContain('nicht mehr gültig');
    expect(inBody('connect-confirm')).toBeNull();
    expectUntouched(native, app, OLD);
    await click('connect-cancel');
    expect(app.reload).not.toHaveBeenCalled();
  });

  it.each([
    ['the server fails', () => new Response('', { status: 500 })],
    ['the server redirects the code', () => Promise.reject(new TypeError('redirect'))],
  ])('keeps everything when %s', async (_, answer) => {
    const { native, app } = await started(signedInAt(OLD), {
      [`POST ${NEW}/api/v1/auth/codes/redeem`]: answer,
    });

    await open(native, NEW);
    await click('connect-confirm');

    expect(inBody('connect-problem')!.textContent).toContain('nicht geklappt');
    expectUntouched(native, app, OLD);
  });

  it('keeps everything when the confirmed server is not reachable', async () => {
    const { native, net, app } = await started();
    native.checks.set(NEW, checked(NEW, 'unreachable'));

    await open(native, NEW);
    await click('connect-confirm');

    expect(inBody('connect-problem')!.textContent).toContain('nicht erreichbar');
    expect(redemptions(net.requests)).toEqual([]);
    expectUntouched(native, app, OLD);
  });

  it('keeps everything when the new address cannot be written', async () => {
    const { native, app } = await started();
    native.refuseServerSet = true;

    await open(native, NEW);
    await click('connect-confirm');

    expect(inBody('connect-problem')!.textContent).toContain('nicht gespeichert');
    expectUntouched(native, app, OLD);
  });

  // @scenario client-apps > Connecting the app from the browser > Server redirects elsewhere
  it('asks again with the new address before it sends the code', async () => {
    const { native, net, app } = await started();
    native.checks.set(NEW, checked(OTHER));
    native.checks.set(OTHER, checked(OTHER));
    Object.assign(net.routes, serving(OTHER));

    await open(native, NEW);
    await click('connect-confirm');

    expect(inBody('connect-redirected')).not.toBeNull();
    expect(inBody('connect-server')!.textContent).toContain(OTHER);
    expect(redemptions(net.requests)).toEqual([]);
    expectUntouched(native, app, OLD);

    await click('connect-confirm');
    await connected(app);

    expect(redemptions(net.requests)).toEqual([`POST ${OTHER}/api/v1/auth/codes/redeem`]);
    expect(native.server?.url).toBe(OTHER);
  });

  it('shows a second link only after the first one was answered', async () => {
    const { native } = await started();

    await open(native, NEW);
    await open(native, OTHER);
    expect(inBody('connect-server')!.textContent).toContain(NEW);

    await click('connect-cancel');
    expect(inBody('connect-server')!.textContent).toContain(OTHER);
  });
});

describe('a link to the server of the app', () => {
  it('drops the code of an app that is signed in there', async () => {
    const native = signedInAt(OLD);
    const net = network(serving(OLD));
    const app = await startApp(native);

    await open(native, OLD);

    expect(inBody('connect-already')!.textContent).toContain('schon angemeldet');
    expect(inBody('connect-confirm')).toBeNull();
    await click('connect-cancel');
    expect(redemptions(net.requests)).toEqual([]);
    expect(app.services.session.signedIn).toBe(true);
    expect(native.link).toBeNull();
  });

  it('signs a signed-out app in as the same device', async () => {
    const native = fakeNative({
      server: { url: OLD, deviceId: 'device-7', insecureConfirmed: false },
    });
    native.checks.set(OLD, checked(OLD));
    const ids: unknown[] = [];
    network({
      ...serving(OLD),
      [`POST ${OLD}/api/v1/auth/codes/redeem`]: async (request) => {
        ids.push(((await request.json()) as { device: { id: string } }).device.id);
        return json(signedIn());
      },
    });
    const app = await startApp(native);

    await open(native, OLD);
    expect(inBody('connect-leaving')).toBeNull();
    await click('connect-confirm');
    await connected(app);

    expect(ids).toEqual(['device-7']);
    expect(native.storedToken()).toMatch(/^device-1\.refresh-/);
    const next = await reloaded(native);
    expect(next.services.session.signedIn).toBe(true);
    expect(inBody('connect-done')).not.toBeNull();
  });
});

describe('a computer without a credential store', () => {
  it('is signed in after the reload and says that this ends with the app', async () => {
    const native = fakeNative();
    native.available = false;
    native.link = { server: NEW, code: CODE };
    native.checks.set(NEW, checked(NEW));
    network(serving(NEW));
    const app = await startApp(native);

    await click('connect-confirm');
    await connected(app);
    expect(native.secrets.size).toBe(0);

    const next = await reloaded(native);
    expect(next.services.session.signedIn).toBe(true);
    expect(next.wrapper.find('[data-testid="sign-in-not-kept"]').exists()).toBe(true);
    expect(inBody('connect-done')).not.toBeNull();
  });
});

describe('"Connect app" in the web client', () => {
  async function page(routes: Record<string, Handler>) {
    fakeServices(routes);
    return mountWithApp(ConnectApp, { path: '/settings' });
  }

  const newCode = () => ({
    'POST /api/v1/auth/codes': () =>
      json({ code: CODE, expires_at: new Date().toISOString() }, 201),
  });

  it('hands a new code and its own address to the app, and says what else to do', async () => {
    const opened: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      opened.push(this.href);
    });
    const wrapper = await page(newCode());

    await wrapper.find('[data-testid="connect-app"]').trigger('click');
    await flushPromises();

    const link = new URL(opened[0]!);
    expect(`${link.protocol}//${link.host}`).toBe('anthology://connect');
    expect(Object.fromEntries(link.searchParams)).toEqual({ server: location.origin, code: CODE });
    expect(wrapper.find('[data-testid="connect-address"]').text()).toBe(location.origin);
    expect(wrapper.text()).toContain('Öffnet sich nichts?');
    expect(wrapper.html()).not.toContain(CODE);
  });

  // The scenario "App on the same phone" is checked by hand (docs/acceptance/checklist.md):
  // that only our app receives the link is up to the browser and Android.
  it('addresses the link to our app alone in a browser on Android', async () => {
    vi.stubGlobal('navigator', {
      userAgent: 'Mozilla/5.0 (Linux; Android 10; K) Chrome/140.0 Mobile Safari/537.36',
      language: 'de',
    });
    const opened: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      opened.push(this.href);
    });
    const wrapper = await page(newCode());

    await wrapper.find('[data-testid="connect-app"]').trigger('click');
    await flushPromises();

    const [address, intent] = opened[0]!.split('#');
    expect(intent).toBe(`Intent;scheme=anthology;package=${capacitorConfig.appId};end`);
    // What the browser hands to the app is the link the app reads.
    expect(address!.replace(/^intent:/, 'anthology:')).toBe(connectLink(location.origin, CODE));
    expect(wrapper.text()).toContain('landest du im Play Store?');
  });

  it('copies the address also over plain HTTP', async () => {
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    vi.stubGlobal('isSecureContext', false);
    let copied = '';
    document.execCommand = vi.fn(() => {
      copied = document.querySelector('textarea')!.value;
      return true;
    });
    const wrapper = await page(newCode());
    await wrapper.find('[data-testid="connect-app"]').trigger('click');
    await flushPromises();

    await wrapper.find('[data-testid="connect-copy"]').trigger('click');
    await flushPromises();

    expect(copied).toBe(location.origin);
    expect(wrapper.text()).toContain('Kopiert');
  });

  it('says that it did not work if there is no code', async () => {
    const wrapper = await page({});

    await wrapper.find('[data-testid="connect-app"]').trigger('click');
    await flushPromises();

    expect(wrapper.find('[data-testid="connect-failed"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="connect-opened"]').exists()).toBe(false);
  });
});
