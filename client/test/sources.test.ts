import type { ClientMessage } from '@anthology/api-types';
import { flushPromises } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';

import App from '@/App.vue';

import { json, tokens } from './fakeServer';
import type { FakeSocket } from './fakeSocket';
import { welcome } from './fakeSocket';
import { fakeServices, mountWithApp } from './mount';

type Subscribe = Extract<ClientMessage, { type: 'subscribe' }>;

const service = (id: string, overrides: Record<string, unknown> = {}) => ({
  id,
  key: [0, id],
  name: `Quelle ${id}`,
  source: id,
  short: id.slice(0, 2).toUpperCase(),
  version: '1.0.0',
  available: true,
  problem: null,
  message: null,
  video: false,
  search: true,
  qualities: ['best', 'flac_cd'],
  link_patterns: ['^https://fake\\.example/'],
  login_required: false,
  login_method: null,
  logged_in: null,
  rate_limited_until: null,
  checked_at: '2026-10-27T10:00:00+00:00',
  ...overrides,
});

const FLAC = {
  format: 'flac',
  lossless: true,
  bitrate_kbps: null,
  sample_rate_hz: 44_100,
  bit_depth: 16,
};

const RESOLVED = {
  service: 'fake',
  item: { ref: 'album:1', kind: 'album', title: 'Polarnacht', artist: 'Nordlicht' },
  tracks: [
    { ref: 'track:101', title: 'Eisfeld', track_number: 1, offered: FLAC, status: 'present' },
    { ref: 'track:102', title: 'Treibeis', track_number: 2, offered: FLAC, status: 'better' },
    { ref: 'track:103', title: 'Driftlinie', track_number: 3, offered: FLAC, status: 'new' },
  ],
};

type Routes = Parameters<typeof fakeServices>[0];

async function page(path: string, role = 'editor', loginStored = false, extra: Routes = {}) {
  const bodies: Record<string, unknown[]> = { search: [], resolve: [], login: [], order: [] };
  const services = fakeServices(
    {
      'POST /api/v1/auth/refresh': () => json(tokens({ role })),
      'POST /api/v1/sources/search': async (request) => {
        bodies.search!.push(await request.json());
        return json([
          {
            service: 'fake',
            results: [
              {
                ref: 'album:1',
                kind: 'album',
                title: 'Polarnacht',
                artist: 'Nordlicht',
                year: 2024,
                offered: FLAC,
              },
            ],
            next_page: null,
            error: null,
          },
          { service: 'slow', results: [], next_page: null, error: 'timeout' },
        ]);
      },
      'POST /api/v1/sources/resolve': async (request) => {
        const body = (await request.json()) as { url?: string };
        bodies.resolve!.push(body);
        if (body.url?.includes('elsewhere')) return json({ detail: 'no_source_for_link' }, 422);
        return json(RESOLVED);
      },
      'GET /api/v1/sources/services/tidal/login': () =>
        json({
          fields: [
            { name: 'username', label: 'Benutzername', secret: false },
            { name: 'password', label: 'Passwort', secret: true },
          ],
          stored: loginStored,
          stored_fields: loginStored ? ['password', 'username'] : [],
          logged_in: false,
          problem: 'login_missing',
        }),
      'POST /api/v1/sources/orders': async (request) => {
        bodies.order!.push(await request.json());
        return json({ order_id: 'o1', job_id: 'j1', items: 2, already_present: 0 }, 202);
      },
      'PUT /api/v1/sources/services/tidal/login': async (request) => {
        bodies.login!.push(await request.json());
        return json({
          fields: [
            { name: 'username', label: 'Benutzername', secret: false },
            { name: 'password', label: 'Passwort', secret: true },
          ],
          stored: true,
          stored_fields: ['password', 'username'],
          logged_in: true,
          problem: null,
        });
      },
      ...extra,
    },
    { 'anthology.refreshToken': 'device-1.stored' },
  );
  const wrapper = await mountWithApp(App, { path, guard: true });
  const socket = services.sockets.latest();
  socket.open();
  await vi.waitFor(() => expect(socket.last('hello')).toBeDefined());
  socket.receive(welcome());
  await flushPromises();
  return { wrapper, socket, bodies };
}

/** A changed service row on the subscribed stream. */
function receiveRow(socket: FakeSocket, row: ReturnType<typeof service>) {
  const { sub } = socket.sent.find(
    (message): message is Subscribe =>
      message.type === 'subscribe' && message.data.stream === 'sources.services',
  )!;
  socket.receive({
    type: 'delta',
    sub,
    seq: 2,
    data: { op: 'upsert', id: row.id, key: row.key, row, total: 1 },
  });
}

async function serveServices(
  socket: FakeSocket,
  rows: Record<string, unknown>[],
  stream = 'sources.services',
) {
  const sub = () =>
    socket.sent.find(
      (message): message is Subscribe =>
        message.type === 'subscribe' && message.data.stream === stream,
    );
  await vi.waitFor(() => expect(sub()).toBeDefined());
  const { sub: id } = sub()!;
  socket.receive({
    type: 'snapshot_meta',
    sub: id,
    seq: 1,
    data: { total: rows.length, counters: {} },
  });
  socket.receive({ type: 'chunk', sub: id, data: { chunk: 0, start: 0, rows } });
  await flushPromises();
}

const unavailable = service('tidal', {
  name: 'Tidal',
  available: false,
  problem: 'incompatible',
  login_required: true,
  login_method: 'fields',
  logged_in: false,
});

describe('sources', () => {
  // @scenario sources > Source adapters > Adding a new source
  // @scenario sources > Search and links > Pasting a link
  it('searches the available sources and shows the tracks with their duplicate status', async () => {
    const { wrapper, socket, bodies } = await page('/streaming');
    await serveServices(socket, [service('fake', { name: 'Fake' }), unavailable]);

    // Only the available source is offered, without a reason for the other.
    expect(wrapper.find('[data-testid="source-fake"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="source-tidal"]').exists()).toBe(false);
    expect(wrapper.text()).not.toContain('Inkompatible Version');

    await wrapper.find('[data-testid="source-query"]').setValue('polar');
    await wrapper.find('.source-search__form').trigger('submit');
    await vi.waitFor(() =>
      expect(wrapper.find('[data-testid="result-album:1"]').exists()).toBe(true),
    );
    expect(bodies.search![0]).toMatchObject({ query: 'polar', service: null });
    expect(wrapper.find('[data-testid="source-results"]').text()).toContain('keine Antwort');
    expect(wrapper.find('[data-testid="result-album:1"]').text()).toContain('FLAC 16/44.1');

    await wrapper.find('[data-testid="open-album:1"]').trigger('click');
    await vi.waitFor(() => expect(wrapper.find('[data-testid="resolved"]').exists()).toBe(true));
    expect(bodies.resolve![0]).toEqual({ service: 'fake', ref: 'album:1' });
    expect(wrapper.find('[data-testid="status-track:101"]').text()).toContain('Schon vorhanden');
    expect(wrapper.find('[data-testid="status-track:102"]').text()).toContain('Besseres Angebot');
    expect(wrapper.find('[data-testid="status-track:103"]').text()).toContain('Neu');
    // Present tracks start unselected.
    expect(wrapper.find('[data-testid="resolved-selected"]').text()).toContain('2 ausgewählt');
  });

  // @scenario sources > Search and links > Link of no available source
  it('opens links and reports links no source can open', async () => {
    const { wrapper, socket, bodies } = await page('/streaming');
    await serveServices(socket, [service('fake')]);

    await wrapper.find('[data-testid="source-query"]').setValue('https://elsewhere/album/1');
    expect(wrapper.find('[data-testid="source-submit"]').text()).toContain('Link öffnen');
    await wrapper.find('.source-search__form').trigger('submit');
    await vi.waitFor(() =>
      expect(wrapper.find('[data-testid="source-error"]').text()).toContain(
        'Keine verfügbare Quelle',
      ),
    );
    await wrapper.find('[data-testid="source-query"]').setValue('https://fake.example/album/1');
    await wrapper.find('.source-search__form').trigger('submit');
    await vi.waitFor(() => expect(wrapper.find('[data-testid="resolved"]').exists()).toBe(true));

    expect(bodies.resolve).toEqual([
      { url: 'https://elsewhere/album/1' },
      { url: 'https://fake.example/album/1' },
    ]);
  });

  // @scenario sources > Source status > Listener checks why Tidal is missing
  it('shows every user why a source is missing, only in the opened status', async () => {
    const { wrapper, socket } = await page('/streaming', 'listener');
    await serveServices(socket, [service('fake', { name: 'Fake' }), unavailable]);

    expect(wrapper.find('[data-testid="source-query"]').exists()).toBe(false);
    expect(document.body.textContent).not.toContain('Inkompatible Version');
    await wrapper.find('[data-testid="source-status-open"]').trigger('click');
    await vi.waitFor(() =>
      expect(document.body.querySelector('[data-testid="source-status-tidal"]')).not.toBeNull(),
    );

    expect(
      document.body.querySelector('[data-testid="source-status-tidal"]')!.textContent,
    ).toContain('Inkompatible Version');
    expect(
      document.body.querySelector('[data-testid="source-status-fake"]')!.textContent,
    ).toContain('Verfügbar');
  });

  // @scenario sources > Search and links > Searching all sources
  it('shows the results of all sources with their source', async () => {
    const found = (service: string, title: string) => ({
      service,
      results: [{ ref: `album:${service}`, kind: 'album', title, artist: 'Nordlicht' }],
      next_page: null,
      error: null,
    });
    const { wrapper, socket } = await page('/streaming', 'editor', false, {
      'POST /api/v1/sources/search': () =>
        json([found('eins', 'Polarnacht'), found('zwei', 'Polarnacht (Live)')]),
    });
    await serveServices(socket, [
      service('eins', { name: 'Erste Quelle' }),
      service('zwei', { name: 'Zweite Quelle' }),
    ]);
    await wrapper.find('[data-testid="source-query"]').setValue('Polarnacht');
    await wrapper.find('.source-search__form').trigger('submit');
    await vi.waitFor(() =>
      expect(wrapper.findAll('[data-testid="source-results"] section')).toHaveLength(2),
    );

    const groups = wrapper.findAll('[data-testid="source-results"] section');
    expect(groups.map((group) => group.find('h2').text())).toEqual([
      'Erste Quelle',
      'Zweite Quelle',
    ]);
    expect(groups[0]!.find('[data-testid="result-album:eins"]').text()).toContain('Polarnacht');
    expect(groups[1]!.find('[data-testid="result-album:zwei"]').text()).toContain('(Live)');
  });

  // @scenario sources > Source status > Reasons not shown unasked
  it('says nothing about an unreachable source until the status is opened', async () => {
    const { wrapper, socket } = await page('/streaming');
    await serveServices(socket, [
      service('fake', { name: 'Fake' }),
      service('tidal', { name: 'Tidal', available: false, problem: 'unreachable' }),
    ]);
    await wrapper.find('[data-testid="source-query"]').setValue('polar');
    await wrapper.find('.source-search__form').trigger('submit');
    await vi.waitFor(() =>
      expect(wrapper.find('[data-testid="result-album:1"]').exists()).toBe(true),
    );

    expect(wrapper.find('[data-testid="source-tidal"]').exists()).toBe(false);
    expect(document.body.textContent + wrapper.text()).not.toMatch(/Tidal|Nicht erreichbar/);
    await wrapper.find('[data-testid="source-status-open"]').trigger('click');
    await vi.waitFor(() =>
      expect(
        document.body.querySelector('[data-testid="source-status-tidal"]')?.textContent,
      ).toContain('Nicht erreichbar'),
    );
  });

  // @scenario sources > Optional source services > Incompatible interface version
  it('hides an incompatible source and tells the admin in the settings', async () => {
    const streaming = await page('/streaming', 'admin');
    await serveServices(streaming.socket, [service('fake', { name: 'Fake' }), unavailable]);
    expect(streaming.wrapper.find('[data-testid="source-fake"]').exists()).toBe(true);
    expect(streaming.wrapper.find('[data-testid="source-tidal"]').exists()).toBe(false);

    const settings = await page('/settings', 'admin');
    await serveServices(settings.socket, [unavailable]);
    expect(settings.wrapper.find('[data-testid="source-settings-tidal"]').text()).toContain(
      'Inkompatible Version',
    );
  });

  // @scenario sources > Source service login > Login entered
  // @scenario sources > Source service login > Stored fields masked
  it('shows stored login fields masked and changes only what is entered', async () => {
    const { wrapper, socket, bodies } = await page('/settings', 'admin', true);
    await serveServices(socket, [unavailable]);

    // Stored fields appear masked at once, never with their values.
    await vi.waitFor(() =>
      expect(wrapper.find('[data-testid="login-tidal-password"]').exists()).toBe(true),
    );
    for (const name of ['username', 'password']) {
      const input = wrapper.find(`[data-testid="login-tidal-${name}"]`);
      expect((input.element as HTMLInputElement).value).toBe('••••••••');
      expect(input.attributes('readonly')).toBeDefined();
      expect(input.attributes('type')).toBe('password');
    }
    expect(wrapper.find('[data-testid="source-settings-tidal"]').text()).toContain('Gespeichert');

    await wrapper.find('[data-testid="login-change-tidal"]').trigger('click');
    const password = wrapper.find('[data-testid="login-tidal-password"]');
    expect((password.element as HTMLInputElement).value).toBe('');
    expect(password.attributes('placeholder')).toContain('Leer lassen');
    await password.setValue('neu');
    await wrapper.find('.source-settings__login').trigger('submit');
    await vi.waitFor(() => expect(bodies.login).toHaveLength(1));

    // The empty user name keeps its stored value on the server.
    expect(bodies.login![0]).toEqual({ fields: { username: '', password: 'neu' } });
    await vi.waitFor(() =>
      expect(wrapper.find('[data-testid="login-message-tidal"]').text()).toContain('Angemeldet'),
    );
    expect(
      (wrapper.find('[data-testid="login-tidal-password"]').element as HTMLInputElement).value,
    ).toBe('••••••••');
  });

  describe('device login', () => {
    const PATH = '/api/v1/sources/services/tidal/login';
    const device = (overrides: Record<string, unknown> = {}) =>
      service('tidal', {
        name: 'Tidal',
        available: false,
        problem: 'login_missing',
        login_required: true,
        login_method: 'device',
        logged_in: false,
        ...overrides,
      });
    const pending = (overrides: Record<string, unknown> = {}) => ({
      state: 'pending',
      verification_url: 'https://link.example/ABCDE',
      user_code: null,
      expires_at: new Date(Date.now() + 300_000).toISOString(),
      interval: 2,
      message: null,
      ...overrides,
    });

    /** The settings with a device service; ``state`` is what the server answers next. */
    async function deviceSettings(row = device(), started = pending(), session = 'ended') {
      const server = {
        state: { state: 'none' } as Record<string, unknown>,
        asked: 0,
        /** Answers that replace the usual ones. */
        start: null as null | (() => Response),
        get: null as null | (() => Response),
        cancel: () => new Response(null, { status: 204 }),
        logout: () => json({ session }),
        logoutPending: false,
      };
      const shown = await page('/settings', 'admin', false, {
        [`GET ${PATH}`]: () =>
          json({
            login_method: 'device',
            fields: [],
            stored: false,
            stored_fields: [],
            logged_in: false,
            problem: 'login_missing',
            logout_pending: server.logoutPending,
          }),
        [`GET ${PATH}/device`]: () => {
          server.asked += 1;
          return server.get?.() ?? json(server.state);
        },
        [`POST ${PATH}/device`]: () => {
          if (server.start) return server.start();
          server.state = started;
          return json(started);
        },
        [`DELETE ${PATH}/device`]: () => server.cancel(),
        [`DELETE ${PATH}`]: () => server.logout(),
      });
      await serveServices(shown.socket, [row]);
      await vi.waitFor(() => expect(server.asked).toBe(1));
      await flushPromises();
      const find = (id: string) => shown.wrapper.find(`[data-testid="${id}-tidal"]`);
      return { ...shown, server, find };
    }

    afterEach(() => vi.useRealTimers());

    // @scenario sources > Device login > Login confirmed
    // @scenario sources > Device login > Link without a separate code
    it('shows the link without an empty code and reports the confirmation', async () => {
      const { find, server, wrapper } = await deviceSettings();
      expect(find('login').exists()).toBe(false);
      vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval'] });
      await find('device-start').trigger('click');
      await vi.waitFor(() => expect(find('device-link').exists()).toBe(true));
      expect(find('device-link').attributes()).toMatchObject({
        href: 'https://link.example/ABCDE',
        target: '_blank',
        rel: 'noopener noreferrer',
      });
      expect(find('device-code').exists()).toBe(false);
      expect(find('device-login').text()).toMatch(/[45]:\d\d/);

      server.state = { state: 'done' };
      await vi.advanceTimersByTimeAsync(2_000);
      await vi.waitFor(() => expect(find('device-outcome').text()).toContain('Angemeldet'));

      // Nobody is asked again once the login has ended.
      const asked = server.asked;
      await vi.advanceTimersByTimeAsync(20_000);
      expect(server.asked).toBe(asked);
      wrapper.unmount();
    });

    // @scenario sources > Device login > Login expired
    it.each([
      ['expired', 'abgelaufen'],
      ['denied', 'abgelehnt'],
      ['failed', 'fehlgeschlagen'],
    ])('offers to start again when the login is %s', async (state, text) => {
      const { find } = await deviceSettings(device(), { ...pending(), state });
      await find('device-start').trigger('click');
      await vi.waitFor(() => expect(find('device-outcome').text()).toContain(text));
      expect(find('device-start').text()).toContain('Erneut anmelden');
    });

    it('shows a code and stops asking when it is cancelled or closed', async () => {
      const { find, server, wrapper } = await deviceSettings(
        device(),
        pending({ user_code: 'FAKE-1' }),
      );
      vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval'] });
      await find('device-start').trigger('click');
      await vi.waitFor(() => expect(find('device-code').text()).toContain('FAKE-1'));
      await find('device-cancel').trigger('click');
      await vi.advanceTimersByTimeAsync(10_000);
      expect(server.asked).toBe(1);
      expect(find('device-start').exists()).toBe(true);

      await find('device-start').trigger('click');
      await vi.waitFor(() => expect(find('device-link').exists()).toBe(true));
      wrapper.unmount();
      await vi.advanceTimersByTimeAsync(10_000);
      expect(server.asked).toBe(1);
    });

    const loggedIn = () => device({ available: true, problem: null, logged_in: true });
    const fakeTimers = () =>
      vi.useFakeTimers({
        toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date'],
      });

    // @scenario sources > Source service logout > Service unreachable
    // @scenario sources > Source service logout > Service without logout
    it.each([
      ['ended', 'Abgemeldet.'],
      ['pending', 'noch nicht bestätigt; es wird wiederholt, sobald er antwortet, bis es gelingt'],
      ['may_exist', 'möglicherweise noch'],
    ])('logs out (session: %s)', async (session, text) => {
      const { find } = await deviceSettings(loggedIn(), pending(), session);
      expect(find('device-start').exists()).toBe(false);
      await find('logout').trigger('click');
      await vi.waitFor(() => expect(find('login-message').text()).toContain(text));
    });

    it('says that a logout failed', async () => {
      const { find, server } = await deviceSettings(loggedIn());
      server.logout = () => json({ detail: 'error' }, 500);
      await find('logout').trigger('click');
      await vi.waitFor(() => expect(find('login-message').text()).toContain('fehlgeschlagen'));
    });

    // @scenario sources > Source service logout > Old session cannot be ended
    it('keeps saying that a logout is outstanding until it got through', async () => {
      const shown = await deviceSettings(device({ logged_in: null }), pending(), 'pending');
      const { find, server, socket } = shown;
      server.logoutPending = true;
      await find('logout').trigger('click');
      await vi.waitFor(() => expect(find('login-message').text()).toContain('sobald er antwortet'));

      // While the old session cannot be ended, a new login says so.
      server.start = () => json({ detail: 'upstream_failed' }, 502);
      await find('device-start').trigger('click');
      await vi.waitFor(() => expect(find('device-refused').text()).toContain('alte Sitzung'));
      expect(find('login-message').text()).toContain('sobald er antwortet');

      server.logoutPending = false;
      receiveRow(socket, device({ checked_at: '2026-10-27T10:05:00+00:00' }));
      await vi.waitFor(() => expect(find('login-message').exists()).toBe(false));
      expect(find('source-settings').exists()).toBe(true);
    });

    it.each(['a login starts', 'the service is logged in'])(
      'clears the logout message when %s',
      async (case_) => {
        const { find, socket } = await deviceSettings(device({ logged_in: null }));
        await find('logout').trigger('click');
        await vi.waitFor(() => expect(find('login-message').exists()).toBe(true));
        if (case_ === 'a login starts') await find('device-start').trigger('click');
        else receiveRow(socket, loggedIn());
        await vi.waitFor(() => expect(find('login-message').exists()).toBe(false));
        expect(find('source-settings').exists()).toBe(true);
      },
    );

    // @scenario sources > Device login > Cancelling fails
    it('shows a failed cancel and the login that is still pending', async () => {
      const { find, server } = await deviceSettings();
      server.cancel = () => json({ detail: 'unreachable' }, 502);
      await find('device-start').trigger('click');
      await vi.waitFor(() => expect(find('device-link').exists()).toBe(true));
      await find('device-cancel').trigger('click');
      await vi.waitFor(() => expect(find('device-cancel-failed').exists()).toBe(true));
      expect(find('device-link').exists()).toBe(true);
    });

    it('treats a login as expired when its time is over and nothing answers', async () => {
      const { find, server } = await deviceSettings();
      fakeTimers();
      await find('device-start').trigger('click');
      await vi.waitFor(() => expect(find('device-link').exists()).toBe(true));
      server.get = () => json({ detail: 'unreachable' }, 502);
      await vi.advanceTimersByTimeAsync(10_000);
      expect(find('device-link').exists()).toBe(true);
      await vi.advanceTimersByTimeAsync(300_000);
      await vi.waitFor(() => expect(find('device-outcome').text()).toContain('abgelaufen'));
      const asked = server.asked;
      await vi.advanceTimersByTimeAsync(20_000);
      expect(server.asked).toBe(asked);
    });

    it('offers to start again when a confirmation has no effect', async () => {
      const { find, server } = await deviceSettings();
      fakeTimers();
      await find('device-start').trigger('click');
      await vi.waitFor(() => expect(find('device-link').exists()).toBe(true));
      server.state = { state: 'done' };
      await vi.advanceTimersByTimeAsync(2_000);
      await vi.waitFor(() => expect(find('device-outcome').text()).toContain('Angemeldet'));
      expect(find('device-start').exists()).toBe(false);
      await vi.advanceTimersByTimeAsync(10_000);
      expect(find('device-start').exists()).toBe(true);
      expect(find('device-outcome').text()).toContain('noch keine Anmeldung');
    });

    // @scenario sources > Device login > Unknown login method
    it.each([
      ['an unknown login method', { login_method: 'carrier-pigeon' }],
      ['an incompatible service', { problem: 'incompatible' }],
    ])('offers no login for %s', async (_case, overrides) => {
      const { wrapper, socket } = await page('/settings', 'admin', false, {
        [`GET ${PATH}`]: () =>
          json({
            login_method: 'x',
            fields: [{ name: 'token', label: 'Token', secret: true }],
            stored: false,
            stored_fields: [],
            logged_in: false,
            problem: 'login_missing',
            logout_pending: false,
          }),
      });
      await serveServices(socket, [device(overrides)]);
      expect(wrapper.find('[data-testid="device-start-tidal"]').exists()).toBe(false);
      expect(wrapper.find('[data-testid="login-tidal-token"]').exists()).toBe(false);
    });
  });

  it('sends the selected tracks as an order', async () => {
    const { wrapper, socket, bodies } = await page('/streaming');
    await serveServices(socket, [service('fake')]);
    await wrapper.find('[data-testid="source-query"]').setValue('https://fake.example/album/1');
    await wrapper.find('.source-search__form').trigger('submit');
    await vi.waitFor(() => expect(wrapper.find('[data-testid="resolved"]').exists()).toBe(true));

    await wrapper.find('[data-testid="source-order"]').trigger('click');
    await vi.waitFor(() => expect(bodies.order).toHaveLength(1));

    // Present tracks are left out (they start unselected).
    expect(bodies.order![0]).toEqual({
      service: 'fake',
      ref: 'album:1',
      tracks: ['track:102', 'track:103'],
      quality: 'best',
    });
    await vi.waitFor(() =>
      expect(wrapper.find('[data-testid="source-ordered"]').text()).toContain('2 Titel'),
    );
  });

  it('shows a cancelled order and its items as cancelled, not as failed', async () => {
    const { wrapper, socket } = await page('/streaming');
    await serveServices(socket, [service('fake')]);
    const order = (id: string, status: string) => ({
      id,
      key: ['2026-10-28T10:00:00+00:00', id],
      title: `Album ${id}`,
      service_name: 'Fake',
      short: 'FK',
      status,
      message: 'cancelled',
      created_at: '2026-10-28T10:00:00+00:00',
      finished_at: null,
      total: 1,
      done: 0,
      running: 0,
      waiting: 0,
      failed: 1,
    });
    await serveServices(socket, [order('a', 'failed'), order('b', 'done')], 'sources.orders');
    const text = (id: string) => wrapper.find(`[data-testid="order-${id}"]`).text();

    expect(text('a')).toContain('Abgebrochen');
    expect(text('a')).not.toContain('Fehler');
    expect(text('a')).not.toContain('importiert');
    expect(text('b')).toContain('Abgebrochen, geladene Titel importiert');

    await wrapper.find('[data-testid="order-a"]').trigger('click');
    await serveServices(
      socket,
      [
        {
          id: 'i1',
          key: [0, 'i1'],
          position: 0,
          title: 'Eisfeld',
          artist: null,
          album: null,
          offered: null,
          duplicate: 'new',
          state: 'failed',
          waiting_reason: null,
          progress: 0,
          outcome: null,
          message: 'cancelled',
        },
      ],
      'sources.order.items',
    );

    const item = wrapper.find('[data-testid="order-item-0"]').text();
    expect(item).toContain('Abgebrochen');
    expect(item).not.toContain('Fehler');
  });

  it('lists the orders with their counts and items', async () => {
    const { wrapper, socket } = await page('/streaming');
    await serveServices(socket, [service('fake')]);
    const order = (id: string, counts: Record<string, number>) => ({
      id,
      key: ['2026-10-28T10:00:00+00:00', id],
      title: `Album ${id}`,
      service_name: 'Fake',
      short: 'FK',
      status: 'downloading',
      message: null,
      created_at: '2026-10-28T10:00:00+00:00',
      finished_at: null,
      total: 0,
      done: 0,
      running: 0,
      waiting: 0,
      failed: 0,
      ...counts,
    });
    await serveServices(
      socket,
      [
        order('a', { total: 3, done: 1, running: 1, waiting: 1 }),
        order('b', { total: 2, failed: 1, done: 1 }),
      ],
      'sources.orders',
    );

    expect(wrapper.find('[data-testid="orders-total"]').text()).toBe('5');
    expect(wrapper.find('[data-testid="orders-done"]').text()).toBe('2');
    expect(wrapper.find('[data-testid="orders-failed"]').text()).toBe('1');
    await wrapper.find('[data-testid="order-a"]').trigger('click');
    await serveServices(
      socket,
      [
        {
          id: 'i1',
          key: [0, 'i1'],
          position: 0,
          title: 'Eisfeld',
          artist: 'Nordlicht',
          album: 'Polarnacht',
          offered: null,
          duplicate: 'new',
          state: 'done',
          progress: 1,
          outcome: 'new',
          waiting_reason: null,
          message: null,
        },
        {
          id: 'i2',
          key: [1, 'i2'],
          position: 1,
          title: 'Treibeis',
          artist: 'Nordlicht',
          album: 'Polarnacht',
          offered: null,
          duplicate: 'new',
          state: 'waiting',
          waiting_reason: 'rate_limited',
          progress: 0.4,
          outcome: null,
          message: null,
        },
        ...[
          ['i3', 2, 'login_missing'],
          ['i4', 3, null],
        ].map(([id, position, reason]) => ({
          id,
          key: [position, id],
          position,
          title: `Titel ${position}`,
          artist: null,
          album: null,
          offered: null,
          duplicate: 'new',
          state: 'waiting',
          waiting_reason: reason,
          progress: 0,
          outcome: null,
          message: null,
        })),
      ],
      'sources.order.items',
    );

    expect(wrapper.find('[data-testid="order-item-0"]').text()).toContain('Neu');
    expect(wrapper.find('[data-testid="order-item-1"]').text()).toContain('Ratenbegrenzung');
    expect(wrapper.find('[data-testid="order-item-2"]').text()).toContain(
      'Wartet (Anmeldung fehlt)',
    );
    expect(wrapper.find('[data-testid="order-item-3"]').text()).toMatch(/Wartet$/);
  });
});
