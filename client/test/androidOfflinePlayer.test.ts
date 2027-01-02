/**
 * The Android app with offline content (change android-offline, decision 5): the interface as
 * remote control of a player that also plays without the server. The native side is faked to
 * the bridge of the design; what it does by itself is tested in Kotlin and in the emulator.
 */
import 'fake-indexeddb/auto';

import { flushPromises } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { useVersionStore } from '@/features/client-apps/versionStore';
import { LINK_DOWN_MS, SLOW_MS, useOffline } from '@/features/offline/controller';
import { offlineLoss } from '@/features/offline/loss';
import { CONFIRM_PAUSE_MS } from '@/features/offline/reachability';
import { useOfflineState } from '@/features/offline/state';
import { usePlayerStore } from '@/features/playback/store';
import type { OfflineOrderState } from '@/platform/platform';

import { endApp, serving, signedInApp, start, URL } from './fakeAndroidApp';
import { bridge } from './fakeAndroidApp';
import { network } from './fakeApp';
import { markRow, offlineServer } from './fakeOffline';
import { entry, held, holding } from './fakePlayer';
import { json } from './fakeServer';
import { connect, live, ME, stored } from './offlineApp';
import { row, stateRow, subscription } from './offlinePlayback';

vi.mock('@capacitor/core', () => ({
  registerPlugin: (name: string) => bridge.android!.plugins[name],
}));

afterEach(async () => {
  // Nothing of this app may go on into the next test.
  useOffline().dispose();
  await endApp();
});

const album = markRow('polarnacht', {}, 3);

const orderState = (change: Partial<OfflineOrderState> = {}): OfflineOrderState => ({
  id: 1,
  account: ME,
  total: 3,
  done: 0,
  received: 0,
  expected: 300,
  active: false,
  waiting: false,
  stopped: false,
  failed: [],
  ended: null,
  ...change,
});

/** The app with the album a, b, c stored, and a server that may be gone. */
async function world({ down = false, path = '/local/albums', missing = [] as string[] } = {}) {
  const android = signedInApp();
  await stored({ offline: android.files } as never, 'polarnacht', ['a', 'b', 'c'], { missing });
  const content = offlineServer();
  content.mark('polarnacht', ['a', 'b', 'c']);
  const calls: { method: string; path: string; body: unknown }[] = [];
  const settings = {
    audio_bitrate: 'original',
    offline_bitrate: null,
    offline_limit_bytes: null,
    prefer_offline: true,
    wifi_only_sync: true,
  };
  const record = async (request: Request) => {
    const text = await request.text();
    calls.push({
      method: request.method,
      path: request.url.slice(URL.length),
      body: text ? JSON.parse(text) : null,
    });
    return new Response(null, { status: 204 });
  };
  const MARKS = `${URL}/api/v1/offline/marks`;
  const net = network({
    ...serving(),
    [`GET ${URL}/api/v1/health`]: () =>
      json({
        status: 'ok',
        version: '0.1.1',
        release: false,
        features: ['offline', 'offline-player'],
      }),
    [`GET ${URL}/api/v1/me/device-settings`]: () => json(settings),
    [`PUT ${URL}/api/v1/me/device-settings`]: async (request) => {
      Object.assign(settings, await request.json());
      return json(settings);
    },
    [`GET ${MARKS}/release/polarnacht/tracks`]: (request) => content.tracks(request),
    [`PUT ${MARKS}/release/polarnacht`]: record,
    [`PUT ${MARKS}/release/abend`]: record,
    [`POST ${URL}/api/v1/offline/ticket`]: () => json({ ticket: 'downloads' }),
    [`POST ${URL}/api/v1/playback/queue`]: async (request) => {
      await record(request);
      return json({ shortened: false });
    },
    [`PUT ${URL}/api/v1/playback/state`]: record,
  });
  if (down) net.down.add(URL);
  const app = await start(android);
  await app.router.push(path);
  await flushPromises();
  const player = usePlayerStore();
  const find = (id: string) => app.wrapper.find(`[data-testid="${id}"]`);
  const click = async (id: string) => {
    await vi.waitFor(() => expect(find(id).exists()).toBe(true));
    await find(id).trigger('click');
    await flushPromises();
  };
  const shows = (id: string, text: string) =>
    vi.waitFor(() => expect(find(id).text()).toContain(text), { timeout: 3_000 });
  const socket = () => net.sockets.at(-1)!;
  return { android, app, net, content, calls, settings, player, find, click, shows, socket };
}

type World = Awaited<ReturnType<typeof world>>;

/** The server's row of the queue, as the stream sends it. */
async function serveState(found: World, current: ReturnType<typeof stateRow>) {
  const { sub } = await subscription(found.socket, 'playback.state');
  found.socket().receive({
    type: 'snapshot_meta',
    sub,
    seq: 1,
    data: { total: 1, counters: {} },
  });
  found.socket().receive({
    type: 'chunk',
    sub,
    data: { chunk: 0, start: 0, rows: [current] as never },
  });
  await flushPromises();
}

/** Connected, with the marks read and the player holding the server's first entry. */
async function connected(options: { path?: string; zone?: string; missing?: string[] } = {}) {
  const found = await world(options);
  await connect(found.net);
  await useVersionStore().check();
  await flushPromises();
  const lists = await live(found.socket());
  await lists.serve('offline.marks', [album]);
  await vi.waitFor(() => expect(found.android.orders).not.toHaveLength(0), { timeout: 5_000 });
  if (!options.zone) {
    found.android.player.change(
      holding({ server: URL, account: ME, entry: entry('1'), nextId: '2' }),
    );
  }
  await serveState(found, stateRow('1', { zone: options.zone ?? null }));
  found.android.player.log.length = 0;
  return { ...found, lists };
}

/** The player's copy of the queue: "2" has no file. */
const copy = (revision: number, ids = ['1', '2', '3']) => ({
  revision,
  currentId: ids[0]!,
  entries: ids.map((id) => held(id, id !== '2')),
});

/** The connection goes: the interface notices, and the player too. */
async function lose(found: World, { alone = true } = {}) {
  vi.useFakeTimers({
    toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date'],
  });
  found.android.player.unanswered = true;
  found.net.down.add(URL);
  if (alone) {
    found.android.player.copy = copy(1);
    found.android.player.change({ alone: true, queueRevision: 1 });
  }
  found.socket().serverClose(1006);
  await vi.advanceTimersByTimeAsync(LINK_DOWN_MS);
  await vi.advanceTimersByTimeAsync(CONFIRM_PAUSE_MS);
  // On a busy machine the pause between the two probes may only begin now.
  await vi.waitFor(() => expect(useOfflineState().offline).toBe(true), { timeout: 5_000 });
  await flushPromises();
}

describe('a start without a connection', () => {
  it('gives the player the account of the stored profile, without a ticket', async () => {
    const found = await world({ down: true });

    await vi.waitFor(() => expect(found.android.player.starts).toEqual([[URL, ME, undefined]]));
    expect(useOfflineState().offline).toBe(true);
    // It loads the track of before, paused; the rest is the player's.
    await vi.waitFor(() => expect(found.android.player.log).toEqual(['sync false']));
  });

  it('brings the ticket when the player asks for one', async () => {
    const found = await connected();
    const before = found.android.player.starts.length;

    found.android.player.change({ needsTicket: true });

    await vi.waitFor(() => expect(found.android.player.starts).toHaveLength(before + 1));
    expect(found.android.player.starts.at(-1)).toEqual([URL, ME, 'ticket']);
  });
});

describe('while the player is alone', () => {
  it('shows what the player holds and ignores the rows of the server, also a zone', async () => {
    const found = await connected();
    found.android.player.copy = copy(1);
    found.android.player.change({ alone: true, queueRevision: 1 });
    await flushPromises();

    await serveState(found, stateRow('3', { zone: 'z1' }));

    expect(found.find('player-title').text()).toBe('Stored 1');
    expect(found.player.outputZone).toBeNull();
    expect(found.find('player-remote').exists()).toBe(false);
    expect(found.find('player-output').exists()).toBe(false);
    expect(found.android.player.log).toEqual([]);

    // Back at the server, its rows count again: this one names a zone.
    found.android.player.change({ alone: false });
    await vi.waitFor(() => expect(found.player.outputZone).toBe('z1'));
    expect(found.android.player.log).toEqual(['sync false']);
  });

  it('lists its own queue and passes choosing and removing on to the player', async () => {
    const found = await connected();
    await lose(found);

    await found.click('player-queue');
    await vi.waitFor(() => expect(found.find('queue-entry-2').exists()).toBe(true));
    expect(found.find('queue-entry-2').text()).toContain('Nicht offline gespeichert');
    await found.player.playEntry('3');
    await found.player.removeEntry('2');

    expect(found.android.player.log).toEqual(['playStored 3', 'removeStored 2']);
  });

  it('gives the player the chosen album from the offline content', async () => {
    const found = await connected();
    await lose(found);

    await found.player.playList({ list: 'release_tracks', release_id: 'polarnacht' }, 'c');
    await found.player.enqueue('append', ['a']);

    const [started, added] = found.android.player.given;
    expect(started!.start).toBe('c');
    expect(started!.tracks.map((track) => track.trackId)).toEqual(['a', 'b', 'c']);
    expect(started!.tracks[0]).toEqual({
      trackId: 'a',
      recordingId: row('a').recording_id,
      title: 'Titel a',
      artist: row('a').artist,
      album: row('a').album,
      durationMs: row('a').duration_ms,
      imageId: null,
    });
    expect(added).toMatchObject({ mode: 'append', tracks: [{ trackId: 'a' }] });
    expect(found.android.player.log).toEqual(['startStored', 'insertStored append']);
    expect(found.calls).toEqual([]);
  });

  it('hands back first when the server is there again, and names the new entry', async () => {
    const found = await connected();
    found.android.player.copy = { ...copy(1), entries: [held('1'), held('local-7')] };
    found.android.player.change({ alone: true, queueRevision: 1 });
    await flushPromises();
    // The return gives the entry made without the server an ID, at the same place.
    found.android.player.hold = () => {
      found.android.player.log.push('hold');
      found.android.player.copy = {
        ...copy(2),
        entries: [held('1'), { ...held('12'), trackId: 'track-local-7' }],
      };
      return Promise.resolve();
    };

    await found.player.playEntry('local-7');

    expect(found.android.player.log).toEqual(['hold', 'sync true']);
    expect(found.calls.at(-1)).toMatchObject({
      path: '/api/v1/playback/state',
      body: { current_entry_id: '12' },
    });
  });
});

describe('a choice made before the loss was noticed', () => {
  it('is carried out from the stored content', async () => {
    const found = await connected();
    // The server is gone; nothing has said so yet. The player learns it from `hold`.
    found.net.down.add(URL);
    found.android.player.hold = () => {
      found.android.player.log.push('hold');
      found.android.player.change({ alone: true });
      return Promise.reject(new Error('unavailable'));
    };

    await found.player.playList({ list: 'release_tracks', release_id: 'polarnacht' }, 'b');

    expect(found.android.player.log).toEqual(['hold', 'startStored']);
    expect(found.android.player.given[0]!.start).toBe('b');
    expect(useOfflineState().offline).toBe(true);
    expect(found.player.message).toBeNull();
  });

  it('is carried out also if only the request of the interface got no answer', async () => {
    const found = await connected();
    found.net.down.add(URL);
    // The player had nothing to send, so it learns of the loss only when it asks.
    found.android.player.sync = (play: boolean) => {
      found.android.player.log.push(`sync ${play}`);
      found.android.player.change({ alone: true });
      return Promise.resolve();
    };

    await found.player.playList({ list: 'release_tracks', release_id: 'polarnacht' });

    expect(found.android.player.log).toEqual([
      'hold',
      'release',
      'startStored',
      'sync false',
      'startStored',
    ]);
    expect(found.android.player.given).toHaveLength(1);
  });

  it('says so when the server is there but has answered the request with an error', async () => {
    const found = await connected();
    found.net.routes[`POST ${URL}/api/v1/playback/queue`] = () => json({}, 500);

    await found.player.playList({ list: 'release_tracks', release_id: 'polarnacht' });

    expect(useOfflineState().offline).toBe(false);
    expect(found.android.player.log).toEqual(['hold', 'release']);
    expect(found.player.message).toBe('unanswered');
  });

  /** A start whose answer does not come within the time that the app waits for it. */
  async function startedInAGap(found: World) {
    vi.useFakeTimers({
      toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date'],
    });
    let answer!: (response: Response) => void;
    found.net.routes[`POST ${URL}/api/v1/playback/queue`] = () =>
      new Promise<Response>((resolve) => (answer = resolve));
    const started = found.player.playList({ list: 'release_tracks', release_id: 'polarnacht' });
    await vi.waitFor(() => expect(answer).toBeDefined());
    await vi.advanceTimersByTimeAsync(SLOW_MS);
    await started;
    expect(found.player.message).toBe('unanswered');
    return answer;
  }

  it('plays when the server answers later than the app has waited', async () => {
    const found = await connected();
    const answer = await startedInAGap(found);
    expect(found.android.player.log).toEqual(['hold', 'release']);

    answer(json({ shortened: false }));

    await vi.waitFor(() => expect(found.android.player.log).toContain('sync true'));
    expect(found.player.message).toBeNull();
  });

  it('does not start any more when the user has paused meanwhile', async () => {
    const found = await connected();
    const answer = await startedInAGap(found);
    await found.player.pause();

    answer(json({ shortened: false }));
    await vi.advanceTimersByTimeAsync(0);
    await flushPromises();

    expect(found.android.player.log).toEqual(['hold', 'release', 'pause']);
  });

  it('does not claim that nothing was changed if the start was on its way', async () => {
    const found = await connected();
    found.net.down.add(URL);
    // The player has its connection again and does not play alone.
    await found.player.playList({ list: 'release_tracks', release_id: 'polarnacht' });

    expect(useOfflineState().offline).toBe(true);
    expect(found.player.message).toBe('unanswered');
  });

  it('goes to the player alone if a zone was controlled before', async () => {
    const found = await connected({ zone: 'z1' });
    await lose(found);

    expect(found.player.outputZone).toBeNull();
    await found.player.playList({ list: 'release_tracks', release_id: 'polarnacht' });

    expect(found.android.player.given).toHaveLength(1);
    expect(found.calls).toEqual([]);
  });

  it('leaves "play" to the player, which finds out itself', async () => {
    const found = await connected();
    found.net.down.add(URL);

    await found.player.play();

    expect(found.android.player.log).toEqual(['play']);
  });
});

describe('plays counted by the player without a connection', () => {
  it('are named with what changing the server would lose', async () => {
    const found = await connected();
    await lose(found);

    found.android.player.change({ unsentPlays: 4 });

    await vi.waitFor(() => expect(useOfflineState().unsent.plays).toBe(4));
    expect((await offlineLoss())?.plays).toBe(4);
  });
});

describe('the downloads as the interface shows them', () => {
  it('says that a marked album waits for Wi-Fi, and that it was stopped', async () => {
    const found = await connected({ path: '/local/releases/polarnacht', missing: ['b', 'c'] });
    await found.lists.serve('library.release', [
      {
        id: 'polarnacht',
        key: [],
        title: 'Polarnacht',
        album_artist: 'Nordlicht',
        album_artist_id: 'nordlicht',
        year: 2024,
        edition: null,
        disc_count: 1,
        track_count: 3,
      },
    ]);
    // The app is seen again: it reads the state of the order.
    const seen = async (state: OfflineOrderState) => {
      found.android.order = state;
      document.dispatchEvent(new Event('visibilitychange'));
      await flushPromises();
    };

    await seen(orderState({ waiting: true }));
    await found.shows('offline-status-polarnacht', 'WLAN');

    await seen(orderState({ stopped: true }));
    await found.shows('offline-status-polarnacht', 'ngehalten');
  });

  it('asks for notifications when something is marked', async () => {
    const found = await connected({ path: '/local/releases/abend' });
    await found.lists.serve('library.release', [
      {
        id: 'abend',
        key: [],
        title: 'Abend',
        album_artist: 'Nordlicht',
        album_artist_id: 'nordlicht',
        year: 2024,
        edition: null,
        disc_count: 1,
        track_count: 1,
      },
    ]);
    expect(found.android.notifications).toBe(0);

    await found.click('offline-toggle-abend');

    expect(found.calls.at(-1)).toMatchObject({ method: 'PUT' });
    expect(found.android.notifications).toBe(1);
  });

  it('tells the player whether stored music goes first, and saves "Only over Wi-Fi"', async () => {
    const found = await connected({ path: '/settings' });
    expect(found.android.preferred.at(-1)).toEqual([ME, true]);
    expect(found.android.orders.at(-1)!.unmeteredOnly).toBe(true);
    await vi.waitFor(() =>
      expect(found.find('offline-wifi-only').attributes('disabled')).toBeUndefined(),
    );

    await found.find('offline-prefer').setValue(false);
    await found.find('offline-wifi-only').setValue(false);
    await found.find('offline-save').trigger('submit');

    await vi.waitFor(() => expect(found.android.orders.at(-1)!.unmeteredOnly).toBe(false));
    expect(found.android.preferred.at(-1)).toEqual([ME, false]);
    expect(found.settings).toMatchObject({ prefer_offline: false, wifi_only_sync: false });
  });
});
