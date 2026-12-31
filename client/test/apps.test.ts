import type { ServerMessage } from '@anthology/api-types';
import { flushPromises } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';

import App from '@/App.vue';
import type { AppPackage, Apps } from '@/features/client-apps/apps';
import AppsSettings from '@/features/client-apps/components/AppsSettings.vue';
import { setPlatform, webPlatform } from '@/platform/platform';

import { json, tokens, type Handler } from './fakeServer';
import { welcome } from './fakeSocket';
import { fakeServices, mountWithApp } from './mount';

const RELEASES = 'https://github.com/anthology-music/anthology/releases';
const FILES: Record<string, string> = {
  'linux-deb': 'anthology-desktop-0.2.0-linux-x86_64.deb',
  'linux-rpm': 'anthology-desktop-0.2.0-linux-x86_64.rpm',
  'windows-nsis': 'anthology-desktop-0.2.0-windows-x86_64-setup.exe',
  'macos-dmg': 'anthology-desktop-0.2.0-macos-universal.dmg',
  'macos-update': 'anthology-desktop-0.2.0-macos-universal.app.tar.gz',
  'android-apk': 'anthology-android-0.2.0.apk',
};
const WINDOWS = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/140.0 Safari/537.36';
const MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Version/18.0 Safari/605.1.15';
const LINUX = 'Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0';
const ANDROID = 'Mozilla/5.0 (Linux; Android 15; Pixel 9) Chrome/140.0 Mobile Safari/537.36';
const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Mobile/15E148';
const IPAD = 'Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X) Mobile/15E148';
const UNKNOWN = 'Mozilla/5.0 (X11; CrOS x86_64 16000.0.0) Chrome/140.0 Safari/537.36';

function entry(id: string, values: Partial<AppPackage> = {}): AppPackage {
  const available = (values.state ?? 'available') === 'available';
  return {
    id,
    purposes:
      id === 'macos-update'
        ? ['update']
        : id === 'android-apk'
          ? ['install', 'update']
          : ['install'],
    state: 'available',
    reason: null,
    job_id: null,
    name: available ? FILES[id]! : null,
    size: available ? 5_000_000 : null,
    url: available ? `/api/v1/media/apps/${id}?signature=first` : null,
    retry_at: null,
    can_fetch: false,
    ...values,
  };
}

function apps(values: Record<string, Partial<AppPackage>> = {}, rest: Partial<Apps> = {}): Apps {
  return {
    version: '0.2.0',
    reason: null,
    releases_url: RELEASES,
    packages: Object.keys(FILES).map((id) => entry(id, values[id])),
    ...rest,
  };
}

function browser(userAgent: string, extra: Record<string, unknown> = {}): void {
  vi.stubGlobal('navigator', { userAgent, maxTouchPoints: 0, language: 'de', ...extra });
}

function saving() {
  const saveUrl = vi.fn(() => Promise.resolve('saved' as const));
  setPlatform({ ...webPlatform, saveUrl });
  return saveUrl;
}

async function open(routes: Record<string, Handler>) {
  const services = fakeServices(routes);
  const wrapper = await mountWithApp(AppsSettings, { path: '/settings' });
  await flushPromises();
  return { wrapper, services };
}

const serving = (body: () => Apps) => ({ 'GET /api/v1/apps': () => json(body()) });

const rows = (wrapper: Awaited<ReturnType<typeof open>>['wrapper']) =>
  wrapper
    .findAll('[data-testid^="app-package-"]:not([data-testid="app-package-releases"])')
    .map((row) => row.attributes('data-testid')!.replace('app-package-', ''));

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe('the page "Apps"', () => {
  // @scenario client-apps > Getting the apps from the server > Windows computer
  it('offers the Windows installer of the version first on Windows', async () => {
    browser(WINDOWS);
    const saveUrl = saving();
    const { wrapper } = await open(serving(() => apps()));

    expect(rows(wrapper)).toEqual([
      'windows-nsis',
      'linux-deb',
      'linux-rpm',
      'macos-dmg',
      'android-apk',
    ]);
    const preferred = wrapper.find('[data-testid="apps-preferred"]');
    expect(preferred.text()).toContain('anthology-desktop-0.2.0-windows-x86_64-setup.exe');
    await preferred.find('[data-testid="app-download"]').trigger('click');
    await flushPromises();
    expect(saveUrl).toHaveBeenCalledWith(
      '/api/v1/media/apps/windows-nsis?signature=first',
      'anthology-desktop-0.2.0-windows-x86_64-setup.exe',
    );
  });

  it('offers the disk image first on a Mac', async () => {
    browser(MAC);
    const { wrapper } = await open(serving(() => apps()));
    expect(rows(wrapper)[0]).toBe('macos-dmg');
    expect(wrapper.find('[data-testid="apps-preferred"]').exists()).toBe(true);
  });

  // @scenario client-apps > Getting the apps from the server > Unknown system
  it('prefers no package on an unknown system', async () => {
    browser(UNKNOWN);
    const { wrapper } = await open(serving(() => apps()));

    expect(wrapper.find('[data-testid="apps-preferred"]').exists()).toBe(false);
    expect(wrapper.find('[data-testid="apps-others"]').text()).toContain('Alle Pakete');
    expect(rows(wrapper)).toEqual([
      'linux-deb',
      'linux-rpm',
      'windows-nsis',
      'macos-dmg',
      'android-apk',
    ]);
  });

  it('asks for the package type on Linux and puts the chosen one first', async () => {
    browser(LINUX);
    const { wrapper } = await open(serving(() => apps()));
    expect(wrapper.find('[data-testid="apps-preferred"]').exists()).toBe(false);
    expect(wrapper.find('[data-testid="apps-linux"]').exists()).toBe(true);

    const choice = wrapper.findAll('[role="radio"]');
    expect(choice).toHaveLength(2);
    await choice[1]!.trigger('click');

    expect(rows(wrapper)).toEqual([
      'linux-rpm',
      'linux-deb',
      'windows-nsis',
      'macos-dmg',
      'android-apk',
    ]);
    expect(wrapper.find('[data-testid="apps-preferred"]').text()).toContain('.rpm');
  });

  // @scenario client-apps > Getting the apps from the server > Android phone
  it('offers the Android package of the version first on Android and names the next step', async () => {
    browser(ANDROID, { maxTouchPoints: 5 });
    const saveUrl = saving();
    const { wrapper } = await open(serving(() => apps()));

    expect(rows(wrapper)[0]).toBe('android-apk');
    const preferred = wrapper.find('[data-testid="apps-preferred"]');
    expect(preferred.text()).toContain('Für dieses Gerät');
    expect(preferred.text()).toContain('anthology-android-0.2.0.apk');
    expect(wrapper.find('[data-testid="connect-app"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="apps-next-step"]').exists()).toBe(false);

    // Another system's package says nothing about installing on this phone.
    await wrapper
      .find('[data-testid="app-package-windows-nsis"] [data-testid="app-download"]')
      .trigger('click');
    await flushPromises();
    expect(wrapper.find('[data-testid="apps-next-step"]').exists()).toBe(false);

    await preferred.find('[data-testid="app-download"]').trigger('click');
    await flushPromises();
    expect(saveUrl).toHaveBeenCalledWith(
      '/api/v1/media/apps/android-apk?signature=first',
      'anthology-android-0.2.0.apk',
    );
    expect(wrapper.find('[data-testid="apps-next-step"]').text()).toContain(
      'erlaube deinem Browser, Apps zu installieren',
    );
  });

  it('lists the Android package by its name on a computer', async () => {
    browser(WINDOWS);
    saving();
    const { wrapper } = await open(serving(() => apps()));

    const row = wrapper.find('[data-testid="app-package-android-apk"]');
    expect(row.text()).toContain('Android');
    await row.find('[data-testid="app-download"]').trigger('click');
    await flushPromises();
    // The step is meant for the phone that the file is on.
    expect(wrapper.find('[data-testid="apps-next-step"]').exists()).toBe(false);
  });

  // @scenario client-apps > Getting the apps from the server > iPhone or iPad
  it.each([
    ['an iPhone', IPHONE, 5],
    ['an iPad', IPAD, 5],
    ['an iPad that calls itself a Mac', MAC, 5],
  ])('says on %s that there is no app for it', async (_case, agent, maxTouchPoints) => {
    browser(agent, { maxTouchPoints });
    const { wrapper } = await open(serving(() => apps()));

    expect(wrapper.find('[data-testid="apps-ios"]').text()).toContain(
      'Für iPhone und iPad gibt es keine App. Anthology läuft hier im Browser',
    );
    expect(wrapper.find('[data-testid="connect-app"]').exists()).toBe(false);
    expect(wrapper.find('[data-testid="apps-preferred"]').exists()).toBe(false);
  });

  // @scenario client-apps > Getting the apps from the server > Build without packages
  it('says that a build that is no release has no packages and links to the releases', async () => {
    browser(WINDOWS);
    const { wrapper } = await open(
      serving(() => apps({}, { version: null, reason: 'no_release', packages: [] })),
    );

    expect(wrapper.find('[data-testid="apps-none"]').text()).toContain(
      'keine veröffentlichte Version. Deshalb gibt es hier keine Pakete',
    );
    expect(wrapper.find('[data-testid="apps-releases"]').attributes('href')).toBe(RELEASES);
    expect(rows(wrapper)).toEqual([]);
  });

  it('says that a release without the key has no packages', async () => {
    const { wrapper } = await open(
      serving(() => apps({}, { reason: 'no_release_key', packages: [] })),
    );
    expect(wrapper.find('[data-testid="apps-none"]').text()).toContain('Schlüssel');
  });

  it('fetches a package on request and shows its progress until it can be downloaded', async () => {
    browser(WINDOWS);
    let current = apps({ 'windows-nsis': { state: 'not_fetched', can_fetch: true } });
    const fetching = entry('windows-nsis', { state: 'fetching', job_id: 'job-1' });
    const services = fakeServices(
      {
        'POST /api/v1/auth/refresh': () => json(tokens({ role: 'listener' })),
        ...serving(() => current),
        'POST /api/v1/apps/windows-nsis/fetch': () => json(fetching),
      },
      { 'anthology.refreshToken': 'device-1.stored' },
    );
    const wrapper = await mountWithApp(App, { path: '/settings', guard: true });
    const socket = services.sockets.latest();
    socket.open();
    await vi.waitFor(() => expect(socket.last('hello')).toBeDefined());
    socket.receive(welcome());
    await flushPromises();
    const row = () => wrapper.find('[data-testid="app-package-windows-nsis"]');

    await row().find('[data-testid="app-fetch"]').trigger('click');
    await flushPromises();
    const subscribe = () =>
      socket.sent.find(
        (message) => message.type === 'subscribe' && message.data.stream === 'job.items',
      );
    await vi.waitFor(() => expect(subscribe()).toBeDefined());
    const sub = (subscribe() as { sub: string }).sub;
    const item = (status: string, progress: number) => {
      socket.receive({
        type: 'snapshot_meta',
        sub,
        seq: 1,
        data: { total: 1, counters: {} },
      } as ServerMessage);
      socket.receive({
        type: 'chunk',
        sub,
        data: { chunk: 0, start: 0, rows: [{ position: 0, title: 'x', status, progress }] },
      } as ServerMessage);
    };
    item('running', 0.4);
    await flushPromises();
    expect(row().find('[role="progressbar"]').attributes('aria-valuenow')).toBe('40');

    current = apps();
    item('done', 1);
    await flushPromises();
    expect(row().find('[data-testid="app-download"]').exists()).toBe(true);
    expect(row().find('[role="progressbar"]').exists()).toBe(false);
  });

  // @scenario client-apps > Source of the packages > Source not reachable
  it('names why a package could not be fetched and links to the releases', async () => {
    browser(WINDOWS);
    const { wrapper } = await open(
      serving(() =>
        apps({
          'windows-nsis': { state: 'failed', reason: 'unreachable', can_fetch: true },
        }),
      ),
    );

    const row = wrapper.find('[data-testid="app-package-windows-nsis"]');
    expect(row.text()).toContain('Dein Server erreicht die Versionsseite nicht');
    expect(row.find('[data-testid="app-package-releases"]').attributes('href')).toBe(RELEASES);
    expect(row.find('[data-testid="app-fetch"]').text()).toContain('Erneut versuchen');
  });

  it('waits as long as the server does and then asks again', async () => {
    browser(WINDOWS);
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date'] });
    let current = apps({
      'windows-nsis': {
        state: 'failed',
        reason: 'not_available_yet',
        retry_at: new Date(Date.now() + 60_000).toISOString(),
      },
    });
    const { wrapper } = await open(serving(() => current));
    const row = () => wrapper.find('[data-testid="app-package-windows-nsis"]');
    expect(row().text()).toContain('Ein neuer Versuch ist ab');
    expect(row().find('[data-testid="app-fetch"]').exists()).toBe(false);

    current = apps({
      'windows-nsis': { state: 'failed', reason: 'not_available_yet', can_fetch: true },
    });
    await vi.advanceTimersByTimeAsync(62_000);
    await flushPromises();
    expect(row().find('[data-testid="app-fetch"]').exists()).toBe(true);
  });

  it('says why a package is not available, without a button to fetch it', async () => {
    const { wrapper } = await open(
      serving(() => apps({ 'linux-deb': { state: 'unavailable', reason: 'switched_off' } })),
    );
    const row = wrapper.find('[data-testid="app-package-linux-deb"]');
    expect(row.text()).toContain('Holen von Paketen ausgeschaltet');
    expect(row.find('button').exists()).toBe(false);
  });

  it('reports a refused request and shows the current state', async () => {
    let current = apps({ 'linux-deb': { state: 'not_fetched', can_fetch: true } });
    const { wrapper } = await open({
      ...serving(() => current),
      'POST /api/v1/apps/linux-deb/fetch': () => {
        current = apps({ 'linux-deb': { state: 'unavailable', reason: 'switched_off' } });
        return json({ detail: 'switched_off' }, 409);
      },
    });
    await wrapper.find('[data-testid="app-fetch"]').trigger('click');
    await flushPromises();

    expect(wrapper.text()).toContain('Das hat nicht geklappt');
    expect(wrapper.find('[data-testid="app-package-linux-deb"]').text()).toContain('ausgeschaltet');
  });

  it('asks for a fresh address if the page has been open for long', async () => {
    browser(WINDOWS);
    const saveUrl = saving();
    vi.useFakeTimers({ toFake: ['Date'] });
    let current = apps();
    const { wrapper } = await open(serving(() => current));

    current = apps({ 'windows-nsis': { url: '/api/v1/media/apps/windows-nsis?signature=new' } });
    vi.setSystemTime(Date.now() + 45 * 60_000);
    await wrapper
      .find('[data-testid="apps-preferred"] [data-testid="app-download"]')
      .trigger('click');
    await flushPromises();

    expect(saveUrl).toHaveBeenCalledWith(
      '/api/v1/media/apps/windows-nsis?signature=new',
      expect.any(String),
    );
  });

  it('offers no packages in the installed app', async () => {
    setPlatform({ ...webPlatform, choosesServer: true });
    const { wrapper, services } = await open(serving(() => apps()));
    expect(wrapper.find('[data-testid="apps-preferred"]').exists()).toBe(false);
    expect(wrapper.find('[data-testid="app-download"]').exists()).toBe(false);
    // Only its own state of updating (appUpdate.test.ts).
    expect(wrapper.find('[data-testid="update-state"]').exists()).toBe(true);
    expect(services.server.calls).toEqual([]);
  });
});

describe('the certificate of the operator', () => {
  const authority = {
    name: 'CN=Home Authority',
    fingerprint_sha256: 'AB:CD:EF:01',
    not_valid_after: '2030-01-01T00:00:00Z',
    expired: false,
    url: '/api/v1/media/authority?signature=s',
  };
  const routes = (values = {}) => ({
    ...serving(() => apps()),
    'GET /api/v1/apps/authority': () => json({ ...authority, ...values }),
  });

  // @scenario client-apps > Certificate of the operator > Own authority
  it('offers the download and shows the fingerprint with the advice to compare it', async () => {
    const saveUrl = saving();
    const { wrapper } = await open(routes());

    expect(wrapper.find('[data-testid="app-authority-fingerprint"]').text()).toBe('AB:CD:EF:01');
    expect(wrapper.find('[data-testid="app-authority-advice"]').text()).toContain(
      'Vergleiche den Fingerabdruck auf einem anderen Weg',
    );
    await wrapper.find('[data-testid="app-authority-download"]').trigger('click');
    await flushPromises();
    expect(saveUrl).toHaveBeenCalledWith(authority.url, 'anthology-authority.crt');
  });

  it('copies the fingerprint also where the browser offers no clipboard (plain HTTP)', async () => {
    browser(WINDOWS);
    let copied = '';
    document.execCommand = vi.fn(() => {
      copied = (document.body.lastElementChild as HTMLTextAreaElement).value;
      return true;
    });
    const { wrapper } = await open(routes());

    await wrapper.find('[data-testid="app-authority-copy"]').trigger('click');
    await flushPromises();

    expect(copied).toBe('AB:CD:EF:01');
    expect(wrapper.find('[data-testid="app-authority-copied"]').text()).toContain('Kopiert');
  });

  it('warns about an expired certificate', async () => {
    const { wrapper } = await open(routes({ expired: true }));
    expect(wrapper.find('[data-testid="app-authority"]').text()).toContain('abgelaufen');
  });

  it('shows nothing without a configured authority', async () => {
    const { wrapper } = await open(serving(() => apps()));
    expect(wrapper.find('[data-testid="app-authority"]').exists()).toBe(false);
  });
});
