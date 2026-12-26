/**
 * What the user sees and does with offline content (spec: offline): the action on albums and
 * playlists, the page "Offline" and the settings.
 */
import 'fake-indexeddb/auto';

import type { OfflineMarkRow } from '@anthology/api-types';
import { flushPromises } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';

import App from '@/App.vue';
import { useOfflineState } from '@/features/offline/state';
import { setAudioFactory } from '@/features/playback/audio';
import { usePlayerStore } from '@/features/playback/store';
import { useAuthStore } from '@/features/users/store';

import { FakeAudio } from './fakeAudio';
import { bridge } from './fakeApp';
import type { FakeNative } from './fakeNative';
import { markRow, offlineServer, trackRow } from './fakeOffline';
import { json, tokens } from './fakeServer';
import { type FakeSocket, welcome } from './fakeSocket';
import { fakeServices, mountWithApp } from './mount';
import {
  cleanUp,
  connect,
  HEALTH,
  ME,
  SERVER,
  server,
  signedIn,
  start,
  stored,
} from './offlineApp';

vi.mock('@tauri-apps/api/core', () => ({
  invoke: (command: string, args?: unknown, options?: unknown) =>
    bridge.native!.invoke(command, args, options),
}));
vi.mock('@tauri-apps/api/event', () => ({
  listen: (event: string, listener: (event: { payload: unknown }) => void) =>
    bridge.native!.listen(event, listener),
}));

afterEach(async () => {
  await flushPromises();
  await cleanUp();
  setAudioFactory(() => new Audio());
});

const TRACKS = ['a', 'b', 'c'];
const MARKS = `${SERVER}/api/v1/offline/marks`;

interface Options {
  native?: FakeNative;
  path?: string;
  /** The server does not answer. */
  down?: boolean;
  limit?: number | null;
  features?: string[];
  account?: string;
}

/** The app with a server that knows the albums and playlists of `marks`. */
async function world({
  native = signedIn(),
  path = '/settings',
  down = false,
  limit = null,
  features = ['offline'],
  account,
}: Options = {}) {
  const audio = new FakeAudio();
  setAudioFactory(() => audio);
  const content = offlineServer();
  content.mark('polarnacht', TRACKS);
  const changes: { method: string; path: string; body: unknown }[] = [];
  const settings = {
    audio_bitrate: 'original',
    offline_bitrate: null as string | null,
    offline_limit_bytes: limit,
  };
  const record = async (request: Request) => {
    const text = await request.text();
    changes.push({
      method: request.method,
      path: new URL(request.url).pathname,
      body: text ? JSON.parse(text) : null,
    });
    return new Response(null, { status: 204 });
  };
  const ids = ['polarnacht', 'abend', 'mueller', 'liste'];
  const net = server({
    [`GET ${SERVER}/api/v1/health`]: () => json({ ...HEALTH, features }),
    [`POST ${SERVER}/api/v1/favorites/changes`]: () => new Response(null, { status: 204 }),
    // Another server the user may change to.
    'GET https://new.example.org/api/v1/health': () => json(HEALTH),
    [`GET ${SERVER}/api/v1/me/device-settings`]: () => json(settings),
    [`PUT ${SERVER}/api/v1/me/device-settings`]: async (request) => {
      Object.assign(settings, await request.json());
      return json(settings);
    },
    ...Object.fromEntries(
      ids.flatMap((id) =>
        ['release', 'playlist'].flatMap((type) => [
          [`GET ${MARKS}/${type}/${id}/tracks`, (request: Request) => content.tracks(request)],
          [`PUT ${MARKS}/${type}/${id}`, record],
          [`DELETE ${MARKS}/${type}/${id}`, record],
        ]),
      ),
    ),
    [`POST ${SERVER}/api/v1/offline/files`]: (request) => content.files(request),
    ...(account
      ? {
          [`POST ${SERVER}/api/v1/auth/refresh`]: () =>
            json({
              ...tokens(),
              user: { id: account, username: account, display_name: account, role: 'user' },
            }),
        }
      : {}),
  });
  if (down) net.down.add(SERVER);
  const app = await start(native, path);
  const find = (testId: string) => app.wrapper.find(`[data-testid="${testId}"]`);
  /** In a dialog or menu, which Quasar puts next to the app. */
  const inBody = (testId: string) =>
    document.body.querySelector<HTMLElement>(`[data-testid="${testId}"]`);
  const click = async (testId: string) => {
    await vi.waitFor(() => expect(find(testId).exists() || !!inBody(testId)).toBe(true));
    if (find(testId).exists()) await find(testId).trigger('click');
    else inBody(testId)!.click();
    await flushPromises();
  };
  const shows = (testId: string, text: string) =>
    vi.waitFor(() => expect(find(testId).text()).toContain(text), { timeout: 3_000 });
  return { native, net, app, audio, content, changes, settings, find, inBody, click, shows };
}

/** The lists the page shows, answered as the server streams them. */
async function live(socket: FakeSocket) {
  const answered = new Map<string, { sub: string; seq: number; total: number }>();
  return {
    async serve(stream: string, rows: object[]) {
      const find = () =>
        socket.sent.find((m) => m.type === 'subscribe' && m.data.stream === stream);
      await vi.waitFor(() => expect(find()).toBeDefined());
      const { sub } = find() as unknown as { sub: string };
      answered.set(stream, { sub, seq: 1, total: rows.length });
      socket.receive({
        type: 'snapshot_meta',
        sub,
        seq: 1,
        data: { total: rows.length, counters: {} },
      });
      if (rows.length) {
        socket.receive({ type: 'chunk', sub, data: { chunk: 0, start: 0, rows: rows as never } });
      }
      await flushPromises();
    },
    async delta(stream: string, op: 'upsert' | 'remove', row: OfflineMarkRow, total: number) {
      const found = answered.get(stream)!;
      found.seq += 1;
      socket.receive({
        type: 'delta',
        sub: found.sub,
        seq: found.seq,
        data: {
          op,
          id: row.id,
          key: [],
          total,
          ...(op === 'upsert' ? { row: row as never } : {}),
        },
      });
      await flushPromises();
    },
  };
}

/** Connected, with the marks the server has. */
async function connected(options: Options & { marks?: OfflineMarkRow[] } = {}) {
  const found = await world(options);
  const socket = await connect(found.net);
  const lists = await live(socket);
  if (options.marks) await lists.serve('offline.marks', options.marks);
  return { ...found, socket, lists };
}

const album = markRow('polarnacht', {}, 3);
const release = {
  id: 'polarnacht',
  key: [],
  title: 'Polarnacht',
  album_artist: 'Nordlicht',
  album_artist_id: 'nordlicht',
  year: 2024,
  edition: null,
  disc_count: 1,
  track_count: 3,
};

async function lose(found: Awaited<ReturnType<typeof connected>>) {
  vi.useFakeTimers({
    toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date'],
  });
  found.net.down.add(SERVER);
  found.socket.serverClose(1006);
  await vi.advanceTimersByTimeAsync(12_000);
  await vi.waitFor(() => expect(useOfflineState().offline).toBe(true));
  await flushPromises();
}

describe('the action on an album or playlist', () => {
  // @scenario offline > Marking for offline use > Album marked
  it('marks an album, which is downloaded and then shown as available offline', async () => {
    const found = await connected({ path: '/local/releases/polarnacht', marks: [] });
    await found.lists.serve('library.release', [release]);
    expect(found.find('offline-status-polarnacht').exists()).toBe(false);

    await found.click('offline-toggle-polarnacht');
    await found.lists.delta('offline.marks', 'upsert', album, 1);
    await found.lists.serve('offline.marks', [album]);

    expect(found.changes).toEqual([
      { method: 'PUT', path: '/api/v1/offline/marks/release/polarnacht', body: null },
    ]);
    await vi.waitFor(() =>
      expect([...found.native.offline.complete.keys()].sort()).toEqual([
        'a-original',
        'b-original',
        'c-original',
      ]),
    );
    await found.shows('offline-status-polarnacht', 'Offline verfügbar');
    expect(found.find('offline-toggle-polarnacht').text()).toContain('Offline-Kopie entfernen');
  });

  it('marks a playlist', async () => {
    const found = await connected({ path: '/local/playlists/liste', marks: [] });
    await found.lists.serve('personal.playlists', [
      {
        id: 'liste',
        key: [],
        name: 'Abend',
        owner_name: 'Admin',
        visibility: 'private',
        mine: true,
        generation: 'g1',
        entry_count: 3,
        duration_ms: 1,
      },
    ]);

    await found.click('offline-toggle-liste');

    expect(found.changes.map((change) => change.path)).toEqual([
      '/api/v1/offline/marks/playlist/liste',
    ]);
  });

  // @scenario offline > Marking for offline use > Without a connection
  it('says without a connection that marking and removing need one', async () => {
    const native = signedIn();
    await stored(native);
    const found = await connected({ native, path: '/local/releases/polarnacht' });
    await found.lists.serve('offline.marks', [album]);
    await found.lists.serve('library.release', [release]);
    await lose(found);

    await found.click('offline-toggle-polarnacht');

    expect(found.find('offline-problem').text()).toContain('Verbindung zum Server');
    await found.app.router.push('/offline?mark=release:polarnacht');
    await found.click('offline-toggle-polarnacht');
    expect(found.find('offline-problem').text()).toContain('Verbindung zum Server');
    expect(found.changes).toEqual([]);
    expect(found.native.offline.removed).toEqual([]);
  });

  // @scenario offline > Installed apps only > Album in the browser
  it('is not offered in the web client', async () => {
    const services = fakeServices(
      { 'POST /api/v1/auth/refresh': () => json(tokens()) },
      { 'anthology.refreshToken': 'device-1.stored' },
    );
    const wrapper = await mountWithApp(App, { path: '/local/releases/polarnacht', guard: true });
    const socket = services.sockets.latest();
    socket.open();
    await vi.waitFor(() => expect(socket.last('hello')).toBeDefined());
    socket.receive(welcome());
    await flushPromises();
    await (await live(socket)).serve('library.release', [release]);
    // Even if the server says it knows offline content.
    useOfflineState().available = true;
    await flushPromises();

    expect(wrapper.find('[data-testid="release-title"]').text()).toBe('Polarnacht');
    expect(wrapper.find('[data-testid="play-release"]').exists()).toBe(true);
    expect(wrapper.find('[data-testid="offline-toggle-polarnacht"]').exists()).toBe(false);
    expect(wrapper.text()).not.toContain('Offline verfügbar');
  });

  // @scenario offline > Installed apps only > Server without offline support
  it('is not offered with a server that does not know offline content', async () => {
    const found = await connected({ path: '/local/releases/polarnacht', features: [] });
    await found.lists.serve('library.release', [release]);

    expect(found.find('play-release').exists()).toBe(true);
    expect(found.find('offline-toggle-polarnacht').exists()).toBe(false);
    await found.app.router.push('/settings');
    await flushPromises();
    expect(found.app.wrapper.text()).not.toContain('Offline-Inhalte');
  });
});

describe('the page "Offline"', () => {
  it('has a navigation entry only where there is offline content', async () => {
    const found = await connected({ marks: [] });
    const entry = () => found.app.wrapper.find('a.sidebar__link[href*="/offline"]');
    expect(entry().exists()).toBe(false);

    await found.lists.delta('offline.marks', 'upsert', album, 1);
    await found.lists.serve('offline.marks', [album]);

    await vi.waitFor(() => expect(entry().exists()).toBe(true));
  });

  // @scenario offline > Storage space > Limit reached
  it('says how much is missing, downloads what fits and keeps what is there', async () => {
    const native = signedIn();
    await stored(native);
    const list = markRow(
      'liste',
      { target_type: 'playlist', title: 'Liste', created_at: '2026-12-02T10:00:00+00:00' },
      3,
    );
    const found = await world({ native, path: '/offline', limit: 400 });
    found.content.mark('liste', ['d', 'e', 'f']);
    const socket = await connect(found.net);
    await (await live(socket)).serve('offline.marks', [album, list]);

    await found.shows('offline-mark-liste', '200 Byte fehlen');
    expect([...native.offline.complete.keys()].sort()).toEqual([
      'a-original',
      'b-original',
      'c-original',
      'd-original',
    ]);
    expect(native.offline.removed).toEqual([]);
  });

  // @scenario offline > Storage space > Disk almost full
  it('stops and names the reason when the disk would get too full', async () => {
    const found = await world({ path: '/offline' });
    // The native store checks the free space and stops the download.
    found.native.offline.failures.set('a-original', ['disk_full']);
    const socket = await connect(found.net);
    await (await live(socket)).serve('offline.marks', [album]);

    await found.shows('offline-disk', 'weniger als 5 GB');
    expect(found.native.offline.downloads).not.toContain('a-original');
  });

  // @scenario offline > Storage space > Renewal does not fit
  it('keeps the old copy playable and says that it is not current', async () => {
    const native = signedIn();
    await stored(native);
    const found = await world({ native, path: '/offline', limit: 300 });
    found.content.keys.set('a', 'a-flac-original');
    found.content.sizes.set('a', 500);
    const socket = await connect(found.net);
    await (await live(socket)).serve('offline.marks', [album]);

    await found.shows('offline-mark-polarnacht', 'Eine Kopie ist nicht aktuell');
    expect(native.offline.complete.has('a-original')).toBe(true);
    await found.click('offline-play-polarnacht');
    expect(native.offline.removed).toEqual([]);
  });

  // @scenario offline > Downloading in the background > Track cannot be delivered
  it('stores the other tracks and says that one is missing', async () => {
    const found = await world({ path: '/offline' });
    found.content.unavailable.add('b');
    const socket = await connect(found.net);
    await (await live(socket)).serve('offline.marks', [album]);

    await found.shows('offline-mark-polarnacht', 'Ein Titel kann nicht geliefert werden');
    expect([...found.native.offline.complete.keys()].sort()).toEqual(['a-original', 'c-original']);
  });

  // @scenario offline > Keeping copies current > Album title corrected
  it('shows a corrected title after the next sync without downloading again', async () => {
    const native = signedIn();
    await stored(native);
    const found = await connected({ native, path: '/offline', marks: [album] });
    await found.shows('offline-mark-polarnacht', 'Offline verfügbar');
    for (const id of TRACKS) found.content.rows.set(id, trackRow(id, { album: 'Polarlicht' }));

    const corrected = { ...album, title: 'Polarlicht' };
    await found.lists.delta('offline.marks', 'upsert', corrected, 1);

    await found.shows('offline-mark-polarnacht', 'Polarlicht');
    expect(native.offline.downloads).toEqual([]);
  });

  // @scenario offline > Marking for offline use > Playlist no longer shared
  it('drops a playlist that is private now and deletes its files', async () => {
    const list = markRow('liste', { target_type: 'playlist', title: 'Liste' }, 1);
    const found = await world({ path: '/offline' });
    found.content.mark('liste', ['x']);
    const socket = await connect(found.net);
    const lists = await live(socket);
    await lists.serve('offline.marks', [list]);
    await found.shows('offline-mark-liste', 'Offline verfügbar');

    // The server has ended the mark: the playlist was made private.
    found.content.marks.delete('liste');
    await lists.delta('offline.marks', 'remove', list, 0);

    await vi.waitFor(() => expect(found.native.offline.removed).toEqual(['x-original']));
    await vi.waitFor(() => expect(found.find('offline-mark-liste').exists()).toBe(false));
  });

  // @scenario offline > Search in offline content > Searching on a train
  it('finds an album of "Müller" and its tracks by "Mueller", and says where it looked', async () => {
    const native = signedIn();
    await stored(native, 'mueller', ['m1', 'm2']);
    await stored(native);
    const { OfflineIndex } = await import('@/features/offline/db');
    const index = new OfflineIndex(SERVER);
    await index.marks.where('[account+mark]').equals([ME, 'release:mueller']).modify({
      title: 'Blasmusik',
      artist: 'Kapelle Müller',
    });
    await index.tracks
      .where('[account+mark]')
      .equals([ME, 'release:mueller'])
      .modify((track) => {
        track.row.artist = 'Kapelle Müller';
      });
    index.close();
    const found = await world({ native, path: '/', down: true });
    await found.shows('offline-mark-mueller', 'Blasmusik');

    await found.find('offline-search').setValue('Mueller');
    await flushPromises();

    expect(found.find('offline-mark-mueller').exists()).toBe(true);
    expect(found.find('offline-track-m1').exists()).toBe(true);
    expect(found.find('offline-track-m2').exists()).toBe(true);
    expect(found.find('offline-mark-polarnacht').exists()).toBe(false);
    expect(found.find('offline-search-hint').text()).toContain('Offline-Inhalte durchsucht');
  });

  // @scenario offline > Playing without a connection > Album without a connection
  it('plays an album from its third track without a connection', async () => {
    const native = signedIn();
    await stored(native, 'polarnacht', ['a', 'b', 'c', 'd']);
    const found = await world({ native, path: '/', down: true });
    await found.click('offline-mark-polarnacht');
    await found.shows('offline-mark-polarnacht', 'Offline verfügbar');
    await found.app.router.push('/offline?mark=release:polarnacht');
    await flushPromises();

    await found.click('offline-play-track-c');

    await vi.waitFor(() => expect(found.audio.src).toContain('c-original'));
    expect(found.audio.paused).toBe(false);
    found.audio.currentTime = 240;
    found.audio.emit('ended');
    await vi.waitFor(() => expect(found.audio.src).toContain('d-original'));
    await flushPromises();
  });

  it('shows tracks that are not stored as not available and tells why nothing starts', async () => {
    const native = signedIn();
    await stored(native, 'polarnacht', ['a', 'b'], { missing: ['b'] });
    const found = await world({ native, path: '/', down: true });
    await found.app.router.push('/offline?mark=release:polarnacht');
    await flushPromises();

    await vi.waitFor(() => expect(found.find('offline-track-b').exists()).toBe(true));
    expect(found.find('offline-track-b').text()).toContain('Nicht offline gespeichert');
    expect(found.find('offline-play-track-b').attributes('disabled')).toBeDefined();
    expect(found.find('offline-play-track-a').attributes('disabled')).toBeUndefined();

    // From another page that is still open: an album that is not stored.
    await usePlayerStore().playList({ list: 'release_tracks', release_id: 'elsewhere' });
    await flushPromises();
    expect(found.find('player-message').text()).toContain('Nicht für die Offline-Nutzung');
  });
});

describe('the settings', () => {
  it('shows the used and free space and saves quality and limit', async () => {
    const native = signedIn();
    await stored(native);
    const found = await connected({ native, marks: [album] });

    await found.shows('offline-used', '300 B');
    expect(found.find('offline-used').text()).toMatch(/53,7\s?GB/);
    await vi.waitFor(() =>
      expect(found.find('offline-quality').attributes('disabled')).toBeUndefined(),
    );
    await found.find('offline-quality').setValue('256');
    await found.find('offline-limit').setValue('2.5');
    await found.find('offline-save').trigger('submit');
    await flushPromises();

    await found.shows('offline-settings-message', 'Gespeichert');
    expect(found.settings).toEqual({
      audio_bitrate: 'original',
      offline_bitrate: '256',
      offline_limit_bytes: 2_500_000_000,
    });
  });

  const other = async (native: FakeNative) => {
    await stored(native, 'abend', ['x'], { account: 'user-2' });
    await native.offline.setOutbox('user-2', {
      plays: [],
      favorites: {
        'release:abend': {
          target_type: 'release',
          target_id: 'abend',
          favorite: true,
          changed_at: '2026-12-02T10:00:00+00:00',
        },
      },
    });
  };

  // @scenario offline > Overview of offline content > Remove everything
  it('ends the own marks and deletes what nobody else needs', async () => {
    const native = signedIn();
    await stored(native);
    await other(native);
    const found = await connected({ native, marks: [album] });

    await found.click('offline-remove-all');
    expect(found.changes).toEqual([]);
    await found.click('offline-confirm-remove');

    await vi.waitFor(() =>
      expect(found.native.offline.removed.sort()).toEqual([
        'a-original',
        'b-original',
        'c-original',
      ]),
    );
    expect(found.changes).toEqual([
      { method: 'DELETE', path: '/api/v1/offline/marks/release/polarnacht', body: null },
    ]);
    expect(native.offline.complete.has('x-original')).toBe(true);
    expect(native.offline.outboxes.has('user-2')).toBe(true);
    expect(native.commands('offline_clear')).toEqual([]);
  });

  // @scenario offline > Overview of offline content > Content of an account nobody uses any more
  it('removes the content of other accounts, which download it again when they sign in', async () => {
    const native = signedIn();
    await stored(native);
    await other(native);
    const found = await connected({ native, marks: [album] });

    await found.click('offline-remove-others');
    expect(native.offline.complete.has('x-original')).toBe(true);
    await found.click('offline-confirm-remove');

    await vi.waitFor(() => expect(native.offline.removed).toEqual(['x-original']));
    expect(native.offline.outboxes.has('user-2')).toBe(true);
    await cleanUp({ keep: true });

    const later = await world({ native, account: 'user-2' });
    later.content.mark('abend', ['x']);
    const socket = await connect(later.net);
    await (await live(socket)).serve('offline.marks', [markRow('abend', {}, 1)]);
    await vi.waitFor(() => expect(native.offline.complete.has('x-original')).toBe(true));
  });
});

describe('signing out', () => {
  // @scenario offline > Using the app without a connection > Signing out without a connection
  it('warns without a connection and signs out only after a confirmation', async () => {
    const native = signedIn();
    await stored(native);
    const found = await connected({ native, marks: [album] });
    await lose(found);

    await found.click('user-menu');
    await found.click('logout');

    await vi.waitFor(() => expect(found.inBody('logout-confirm')).not.toBeNull());
    expect(found.inBody('logout-confirm')!.textContent).toContain('braucht es den Server');
    expect(native.storedToken()).not.toBeNull();
    expect(useAuthStore().account).not.toBeNull();
    await found.click('logout-confirm-yes');
    await vi.waitFor(() => expect(found.app.route()).toBe('login'));
    expect(native.storedToken()).toBeNull();
  });

  it('asks nothing with a connection', async () => {
    const native = signedIn();
    await stored(native);
    const found = await connected({ native, marks: [album] });

    await found.click('user-menu');
    await found.click('logout');

    await vi.waitFor(() => expect(found.app.route()).toBe('login'));
    expect(found.inBody('logout-confirm')).toBeNull();
  });
});

describe('changing the server', () => {
  const NEW = 'https://new.example.org';

  // @scenario client-apps > Changing the server > Offline content would be lost
  // @scenario client-apps > Changing the server > Unsent plays and favorites would be lost
  it('names what will be removed and changes only after the confirmation', async () => {
    const native = signedIn();
    await stored(native);
    await native.offline.setOutbox(ME, {
      plays: [{ id: 'p' }],
      favorites: { 'track:a': {}, 'track:b': {} },
    });
    native.checks.set('new.example.org', {
      outcome: 'ok',
      url: NEW,
      encrypted: true,
    } as never);
    // Down, so that the outbox is not sent before.
    const found = await world({ native, path: '/', down: true });
    await vi.waitFor(() => expect(useOfflineState().unsent).toEqual({ plays: 1, favorites: 2 }));
    await found.app.router.push('/server');
    await flushPromises();
    const input = found.app.wrapper.find('form.server-form input');
    await input.setValue('new.example.org');
    await found.app.wrapper.find('form.server-form').trigger('submit');

    await vi.waitFor(() => expect(found.find('offline-loss').exists()).toBe(true));
    expect(found.find('offline-loss').text()).toContain('300 B');
    expect(found.find('offline-loss').text()).toContain('Eine noch nicht übertragene Wiedergabe');
    expect(found.find('offline-loss').text()).toContain(
      '2 noch nicht übertragene Änderungen an Favoriten',
    );
    expect(native.server?.url).toBe(SERVER);
    expect(native.offline.complete.size).toBe(3);

    await found.click('server-confirm-loss');
    await vi.waitFor(() => expect(native.server?.url).toBe(NEW));
  });

  it('names it in the question of a link too', async () => {
    const native = signedIn();
    await stored(native);
    const found = await world({ native });

    native.open({ server: NEW, code: 'code' });

    await vi.waitFor(() => expect(found.inBody('offline-loss')).not.toBeNull());
    expect(found.inBody('offline-loss')!.textContent).toContain('300 B');
    expect(native.server?.url).toBe(SERVER);
  });
});
