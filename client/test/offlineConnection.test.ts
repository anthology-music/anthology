/**
 * Whether the server can be reached, and what the app shows without it (spec: offline, Using
 * the app without a connection).
 */
import 'fake-indexeddb/auto';

import { flushPromises } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { CONFIRM_PAUSE_MS, Reachability } from '@/features/offline/reachability';
import { LINK_DOWN_MS, RENEWAL_MS, RETURN_MS } from '@/features/offline/controller';
import { useOfflineState } from '@/features/offline/state';
import { useAuthStore } from '@/features/users/store';

import { bridge } from './fakeApp';
import { cleanUp, connect, HEALTH, SERVER, server, signedIn, start, stored } from './offlineApp';
import { markRow, trackRow as trackRowFor } from './fakeOffline';
import { json, tokens } from './fakeServer';
import type { FakeSocket } from './fakeSocket';

vi.mock('@tauri-apps/api/core', () => ({
  invoke: (command: string, args?: unknown, options?: unknown) =>
    bridge.native!.invoke(command, args, options),
}));
vi.mock('@tauri-apps/api/event', () => ({
  listen: (event: string, listener: (event: { payload: unknown }) => void) =>
    bridge.native!.listen(event, listener),
}));

afterEach(cleanUp);

type App = Awaited<ReturnType<typeof start>>;

const notice = (app: App) => app.wrapper.find('[data-testid="offline-notice"]');
const fakeTimers = () =>
  vi.useFakeTimers({
    toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date'],
  });

/** Signed in and connected, with offline content. */
async function online(path = '/settings') {
  const native = signedIn();
  await stored(native);
  const net = server();
  const app = await start(native, path);
  const socket = await connect(net);
  return { native, net, app, socket };
}

/** The connection breaks: the socket closes and nothing answers any more. */
async function lose(world: Awaited<ReturnType<typeof online>>) {
  fakeTimers();
  world.net.down.add(SERVER);
  world.socket.serverClose(1006);
  await vi.advanceTimersByTimeAsync(LINK_DOWN_MS);
  await vi.advanceTimersByTimeAsync(CONFIRM_PAUSE_MS);
  await vi.waitFor(() => expect(notice(world.app).exists()).toBe(true));
}

/** The stream `offline.marks` with these albums. */
async function serveMarks(socket: FakeSocket, albums: string[]) {
  const subscribed = () =>
    socket.sent.find((m) => m.type === 'subscribe' && m.data.stream === 'offline.marks');
  await vi.waitFor(() => expect(subscribed()).toBeDefined());
  const { sub } = subscribed() as { sub: string };
  socket.receive({
    type: 'snapshot_meta',
    sub,
    seq: 1,
    data: { total: albums.length, counters: {} },
  });
  const rows = albums.map((id) => markRow(id));
  socket.receive({ type: 'chunk', sub, data: { chunk: 0, start: 0, rows: rows as never } });
  await flushPromises();
}

describe('start without a connection', () => {
  // @scenario offline > Using the app without a connection > Start without a connection
  it('shows the marked albums and the notice', async () => {
    const native = signedIn();
    await stored(native);
    const net = server();
    net.down.add(SERVER);

    const app = await start(native);

    expect(app.route()).toBe('offline');
    expect(notice(app).text()).toContain('Der Server ist nicht erreichbar');
    await vi.waitFor(() =>
      expect(app.wrapper.find('[data-testid="offline-mark-polarnacht"]').text()).toContain(
        'Album polarnacht',
      ),
    );
    // The token was not sent to a server that does not answer.
    expect(net.requests.filter((request) => request.includes('/auth/refresh'))).toEqual([]);
    expect(native.storedToken()).toBe('device-1.stored');
    // The engine's proxy was set right before the server was asked.
    expect(native.offline.refreshes).toBeGreaterThan(0);
    // No fake session.
    expect(useAuthStore().user).toBeNull();
    expect(useAuthStore().account).toMatchObject({ id: 'user-1', display_name: 'Admin' });
  });

  // @scenario offline > Using the app without a connection > Address without an answer at the start
  it('shows the offline content within three seconds if nothing answers', async () => {
    const native = signedIn();
    await stored(native);
    const net = server();
    net.silent.add(SERVER);
    const started = performance.now();

    const app = await start(native);
    await vi.waitFor(() => expect(app.route()).toBe('offline'), { timeout: 4_000 });

    expect(performance.now() - started).toBeLessThan(3_000);
    expect(notice(app).exists()).toBe(true);
  }, 10_000);

  // @scenario offline > Using the app without a connection > Foreign answer
  it('takes a sign-in page of a public network as no connection and keeps the sign-in', async () => {
    const native = signedIn();
    await stored(native);
    const login = () =>
      new Response('<html>Please sign in to the Wi-Fi</html>', {
        status: 200,
        headers: { 'Content-Type': 'text/html' },
      });
    const net = server({
      [`GET ${SERVER}/api/v1/health`]: login,
      [`POST ${SERVER}/api/v1/auth/refresh`]: () => json({ detail: 'foreign' }, 401),
    });

    const app = await start(native);

    expect(app.route()).toBe('offline');
    expect(net.requests.filter((request) => request.includes('/auth/refresh'))).toEqual([]);
    expect(native.storedToken()).toBe('device-1.stored');
  });

  // @scenario offline > Using the app without a connection > Server refuses
  it('shows the sign-in and no offline content if the server has signed the device out', async () => {
    const native = signedIn();
    await stored(native);
    server({ [`POST ${SERVER}/api/v1/auth/refresh`]: () => json({ detail: 'invalid' }, 401) });

    const app = await start(native);

    expect(app.route()).toBe('login');
    expect(useOfflineState().offline).toBe(false);
    expect(useAuthStore().account).toBeNull();
    expect(app.wrapper.text()).not.toContain('Album polarnacht');
  });

  it('counts a renewal that the server answers with an error as no connection', async () => {
    const native = signedIn();
    await stored(native);
    server({ [`POST ${SERVER}/api/v1/auth/refresh`]: () => json({ detail: 'db' }, 500) });

    const app = await start(native);

    expect(app.route()).toBe('offline');
  });

  it('does not wait for a slow renewal, and stores a token that arrives late', async () => {
    const native = signedIn();
    await stored(native);
    let answer!: (response: Response) => void;
    const net = server({
      [`POST ${SERVER}/api/v1/auth/refresh`]: () =>
        new Promise<Response>((resolve) => (answer = resolve)),
    });
    fakeTimers();

    const starting = start(native);
    await vi.waitFor(() =>
      expect(net.requests.some((request) => request.includes('/auth/refresh'))).toBe(true),
    );
    await vi.advanceTimersByTimeAsync(RENEWAL_MS);
    const app = await starting;
    expect(app.route()).toBe('offline');

    const late = tokens();
    answer(json(late));

    await vi.waitFor(() => expect(native.storedToken()).toBe(late.refresh_token));
    await vi.waitFor(() => expect(notice(app).exists()).toBe(false));
  });

  it('shows the unreachable page without offline content, as before', async () => {
    const native = signedIn();
    const net = server();
    net.down.add(SERVER);

    const app = await start(native);

    expect(app.route()).toBe('unreachable');
    expect(notice(app).exists()).toBe(false);
  });

  // @scenario offline > Using the app without a connection > No credential store
  it('shows nothing without a stored sign-in, and needs no second download afterwards', async () => {
    const native = signedIn();
    native.available = false;
    await stored(native);
    const net = server({
      [`GET ${SERVER}/api/v1/offline/marks/release/polarnacht/tracks`]: () =>
        json({
          revision: 'r1',
          version: 'v1',
          next_after: null,
          tracks: ['a', 'b', 'c'].map((id) => ({
            ...trackRowFor(id),
            file_key: `${id}-original`,
            size_bytes: 100,
          })),
        }),
    });
    net.down.add(SERVER);

    const app = await start(native);
    expect(app.route()).toBe('unreachable');
    expect(app.wrapper.text()).not.toContain('Album polarnacht');

    net.down.delete(SERVER);
    await useAuthStore().login('admin', 'secret');
    await app.router.push('/local');
    const socket = await connect(net);
    await serveMarks(socket, ['polarnacht']);

    await vi.waitFor(() => expect(useOfflineState().revision).toBe(1));
    expect(native.offline.downloads).toEqual([]);
    await lose({ native, net, app, socket });
    await app.router.push('/local/tracks');
    expect(app.route()).toBe('offline');
  });
});

describe('losing the connection', () => {
  // @scenario offline > Using the app without a connection > Connection lost
  it('shows the notice, stays on the page and leads to the offline content afterwards', async () => {
    const world = await online('/settings');

    await lose(world);

    expect(world.app.route()).toBe('settings');
    await world.app.router.push('/local/albums');
    await flushPromises();
    expect(world.app.route()).toBe('offline');
    await vi.waitFor(() => expect(world.app.wrapper.text()).toContain('Album polarnacht'));
    await world.app.router.push('/settings');
    expect(world.app.route()).toBe('settings');
    expect(world.net.requests.filter((request) => request.includes('/auth/login'))).toEqual([]);
  });

  it('asks only after the live connection has been down for ten seconds', async () => {
    const world = await online();
    fakeTimers();
    world.net.down.add(SERVER);
    const before = world.net.requests.length;

    world.socket.serverClose(1006);
    await vi.advanceTimersByTimeAsync(LINK_DOWN_MS - 1);

    expect(world.net.requests.slice(before).filter((r) => r.includes('/health'))).toEqual([]);
    expect(notice(world.app).exists()).toBe(false);
  });

  it('needs two failed probes in a row', async () => {
    const world = await online();
    fakeTimers();
    let answers = 0;
    world.net.routes[`GET ${SERVER}/api/v1/health`] = () =>
      (answers += 1) === 1 ? json({}, 502) : json(HEALTH);

    world.socket.serverClose(1006);
    await vi.advanceTimersByTimeAsync(LINK_DOWN_MS);
    await vi.advanceTimersByTimeAsync(CONFIRM_PAUSE_MS);
    await flushPromises();

    expect(answers).toBeGreaterThanOrEqual(2);
    expect(notice(world.app).exists()).toBe(false);
  });

  // @scenario offline > Using the app without a connection > Connection returns
  it('takes the notice away and offers the library again', async () => {
    const world = await online('/local/albums');
    await lose(world);

    world.net.down.delete(SERVER);
    await vi.advanceTimersByTimeAsync(RETURN_MS);
    await vi.waitFor(() => expect(notice(world.app).exists()).toBe(false));

    await world.app.router.push('/local/artists');
    expect(world.app.route()).toBe('library-artists');
    expect(useAuthStore().offlineAccount).toBeNull();
  });

  it('shows the sign-in if the server refuses on the return', async () => {
    const world = await online();
    await lose(world);

    world.net.routes[`POST ${SERVER}/api/v1/auth/refresh`] = () => json({ detail: 'x' }, 401);
    world.net.down.delete(SERVER);
    await vi.advanceTimersByTimeAsync(RETURN_MS);

    await vi.waitFor(() => expect(world.app.route()).toBe('login'));
    expect(notice(world.app).exists()).toBe(false);
    expect(useAuthStore().account).toBeNull();
  });

  // @scenario offline > Several accounts on one device > Signed out
  it('shows no offline content once nobody is signed in', async () => {
    const world = await online();
    await lose(world);

    await useAuthStore().logout();
    await flushPromises();
    await world.app.router.push('/offline');

    expect(world.app.route()).not.toBe('offline');
    expect(world.app.wrapper.text()).not.toContain('Album polarnacht');
    expect(useOfflineState().offline).toBe(false);
  });
});

describe('asking the server', () => {
  const options = (overrides: Partial<ConstructorParameters<typeof Reachability>[0]> = {}) => ({
    base: SERVER,
    refresh: () => Promise.resolve(),
    health: vi.fn(),
    lost: vi.fn(),
    ...overrides,
  });

  it.each([502, 503, 504, 404])('takes an answer %i as no connection', async (status) => {
    server({ [`GET ${SERVER}/api/v1/health`]: () => json({}, status) });

    await expect(new Reachability(options()).probe()).resolves.toBe(false);
  });

  it('refreshes the proxy first, whose time does not count', async () => {
    const order: string[] = [];
    server({
      [`GET ${SERVER}/api/v1/health`]: () => {
        order.push('asked');
        return json(HEALTH);
      },
    });
    const reach = new Reachability(
      options({
        refresh: async () => {
          await new Promise((resolve) => setTimeout(resolve, 2_100));
          order.push('refreshed');
        },
      }),
    );

    await expect(reach.probe()).resolves.toBe(true);

    expect(order).toEqual(['refreshed', 'asked']);
  }, 10_000);
});
