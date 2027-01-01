/**
 * The desktop app with offline content while it plays: the fake audio, the server's queue over
 * the fake socket, and losing and regaining the connection.
 */
import type { ClientMessage, LibraryTrackRow } from '@anthology/api-types';
import { flushPromises } from '@vue/test-utils';
import { expect, vi } from 'vitest';

import { LINK_DOWN_MS, RETURN_MS } from '@/features/offline/controller';
import { CONFIRM_PAUSE_MS } from '@/features/offline/reachability';
import { useOfflineState } from '@/features/offline/state';
import { setAudioFactory } from '@/features/playback/audio';
import { usePlayerStore } from '@/features/playback/store';

import { FakeAudio } from './fakeAudio';
import type { FakeNative } from './fakeNative';
import { ADDRESS, trackRow } from './fakeOffline';
import { json, tokens } from './fakeServer';
import type { FakeSocket } from './fakeSocket';
import { connect, SERVER, server, signedIn, start, stored } from './offlineApp';

export const own = (track: string) => `${ADDRESS}${track}-original`;
export const streamed = (track: string) => `${SERVER}/api/v1/media/originals/${track}?sig=x`;

/** Queue entries of the server: entry "1" is track "a", and so on. */
export const TRACKS: Record<string, string> = { '1': 'a', '2': 'b', '3': 'c' };

export const row = (track: string): LibraryTrackRow => trackRow(track, { title: `Titel ${track}` });

export function stateRow(
  current: string | null,
  { generation = 'g1', position = 0, playing = false, zone = null as string | null } = {},
) {
  return {
    id: 'queue-1',
    key: ['queue-1'],
    output_zone_id: zone,
    generation,
    current_entry_id: current,
    current: current ? row(TRACKS[current] ?? current) : null,
    next_entry_id:
      current && TRACKS[String(Number(current) + 1)] ? String(Number(current) + 1) : null,
    position_ms: position,
    playing,
    entries: 3,
    shortened: false,
    updated_at: '2026-12-01T10:00:00+00:00',
  };
}

type Subscribe = Extract<ClientMessage, { type: 'subscribe' }>;

export async function subscription(socket: () => FakeSocket, stream: string): Promise<Subscribe> {
  const find = () =>
    socket()
      .sent.filter((m): m is Subscribe => m.type === 'subscribe' && m.data.stream === stream)
      .at(-1);
  await vi.waitFor(() => expect(find()).toBeDefined());
  return find()!;
}

export interface Calls {
  method: string;
  path: string;
  body: Record<string, unknown>;
}

export interface Options {
  /** Tracks of the album that are stored. */
  there?: string[];
  /** The key the server names for a track (default: that of the stored file). */
  keys?: Record<string, string>;
  /** Tracks stored before the app starts, or none at all. */
  native?: FakeNative;
  path?: string;
  /** The server does not answer when the app starts. */
  down?: boolean;
  /** Who the server says is signed in. */
  account?: string;
  /** The setting "Prefer stored music" of this device. */
  prefer?: boolean;
}

/** The app, connected, with the album a, b, c stored (or the part of it in `there`). */
export async function playingWorld({
  there = ['a', 'b', 'c'],
  keys = {},
  native,
  path = '/local/albums',
  down = false,
  account,
  prefer = true,
}: Options = {}) {
  const audio = new FakeAudio();
  setAudioFactory(() => audio);
  if (!native) {
    native = signedIn();
    await stored(native, 'polarnacht', ['a', 'b', 'c'], {
      missing: ['a', 'b', 'c'].filter((id) => !there.includes(id)),
    });
  }
  const calls: Calls[] = [];
  /** Answers of routes that the test sets or holds back. */
  const answers = {
    takeover: null as null | (() => Response | Promise<Response>),
    current: '1' as string | null,
    generation: 'g2',
  };
  const record = async (request: Request) => {
    const text = await request.text();
    const body = (text ? JSON.parse(text) : {}) as Record<string, unknown>;
    calls.push({ method: request.method, path: new URL(request.url).pathname, body });
    return body;
  };
  const net = server({
    [`GET ${SERVER}/api/v1/me/device-settings`]: () =>
      json({ offline_limit_bytes: null, prefer_offline: prefer }),
    ...(account
      ? {
          [`POST ${SERVER}/api/v1/auth/refresh`]: () =>
            json({
              ...tokens(),
              user: { id: account, username: account, display_name: account, role: 'user' },
            }),
        }
      : {}),
    [`POST ${SERVER}/api/v1/playback/urls`]: async (request) => {
      const { entry_ids } = (await record(request)) as { entry_ids: string[] };
      return json(
        entry_ids.map((id) => {
          const track = TRACKS[id] ?? id;
          return {
            entry_id: id,
            url: `/api/v1/media/originals/${track}?sig=x`,
            expires_at: new Date(Date.now() + 3_600_000).toISOString(),
            format: 'flac',
            file_key: keys[track] ?? `${track}-original`,
          };
        }),
      );
    },
    [`POST ${SERVER}/api/v1/playback/skip`]: async (request) => {
      await record(request);
      return json({ current_entry_id: '2' });
    },
    [`PUT ${SERVER}/api/v1/playback/state`]: async (request) => {
      await record(request);
      return new Response(null, { status: 204 });
    },
    [`POST ${SERVER}/api/v1/playback/queue/takeover`]: async (request) => {
      await record(request);
      return (
        answers.takeover?.() ??
        json({ generation: answers.generation, current_entry_id: answers.current })
      );
    },
    [`POST ${SERVER}/api/v1/plays`]: async (request) => {
      await record(request);
      return new Response(null, { status: 204 });
    },
    [`POST ${SERVER}/api/v1/favorites/changes`]: async (request) => {
      await record(request);
      return new Response(null, { status: 204 });
    },
  });
  if (down) net.down.add(SERVER);
  const app = await start(native, path);
  const socket = () => net.sockets.at(-1)!;
  let seq = 0;

  async function serve(current: ReturnType<typeof stateRow>) {
    const { sub } = await subscription(socket, 'playback.state');
    seq += 1;
    if (seq === 1) {
      socket().receive({ type: 'snapshot_meta', sub, seq, data: { total: 1, counters: {} } });
      socket().receive({
        type: 'chunk',
        sub,
        data: { chunk: 0, start: 0, rows: [current] as never },
      });
    } else {
      socket().receive({
        type: 'delta',
        sub,
        seq,
        data: { op: 'upsert', id: current.id, key: current.key, row: current as never, total: 1 },
      });
    }
    await flushPromises();
  }

  async function serveQueue(entries = ['1', '2', '3']) {
    const { sub } = await subscription(socket, 'playback.queue');
    socket().receive({
      type: 'snapshot_meta',
      sub,
      seq: 1,
      data: { total: entries.length, counters: {} },
    });
    socket().receive({
      type: 'chunk',
      sub,
      data: {
        chunk: 0,
        start: 0,
        rows: entries.map((id, position) => ({
          id,
          key: [position, Number(id)],
          position,
          track: row(TRACKS[id] ?? id),
        })) as never,
      },
    });
    await flushPromises();
  }

  const sent = (path: string) =>
    calls.filter((call) => call.path === path).map((call) => call.body);
  const player = usePlayerStore();

  return { app, native, net, audio, calls, sent, answers, socket, serve, serveQueue, player };
}

export type World = Awaited<ReturnType<typeof playingWorld>>;

/** Playing entry `current` of the server's queue, with the copy of the queue read. */
export async function playing(options: Options & { current?: string } = {}) {
  const world = await playingWorld(options);
  await connect(world.net);
  const current = options.current ?? '1';
  await world.serve(stateRow(current));
  await vi.waitFor(() => expect(world.audio.src).not.toBe(''));
  await world.serveQueue();
  await world.player.play();
  world.audio.loaded();
  return world;
}

export function fakeTimers(): void {
  vi.useFakeTimers({
    toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date'],
  });
}

/** The connection breaks: the socket closes and nothing answers any more. */
export async function lose(world: Pick<World, 'net' | 'socket'>): Promise<void> {
  if (!vi.isFakeTimers()) fakeTimers();
  world.net.down.add(SERVER);
  world.socket().serverClose(1006);
  await vi.advanceTimersByTimeAsync(LINK_DOWN_MS);
  await vi.advanceTimersByTimeAsync(CONFIRM_PAUSE_MS);
  await vi.waitFor(() => expect(useOfflineState().offline).toBe(true));
  await flushPromises();
}

/** The server answers again, and the app finds out. */
export async function regain(world: Pick<World, 'net'>): Promise<void> {
  world.net.down.delete(SERVER);
  await vi.advanceTimersByTimeAsync(RETURN_MS);
  await vi.waitFor(() => expect(useOfflineState().offline).toBe(false));
  await flushPromises();
}

/** The audio moved on to `seconds`. */
export function heard(audio: FakeAudio, seconds: number): void {
  audio.currentTime = seconds;
  audio.emit('timeupdate');
}
