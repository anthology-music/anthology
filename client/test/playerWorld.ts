/**
 * The player with a server whose queue behaves like the real one for skips (spec: playback,
 * Play queue): a skip that names another entry than the current one changes nothing.
 */
import type { ClientMessage } from '@anthology/api-types';
import { flushPromises } from '@vue/test-utils';
import { expect, vi } from 'vitest';

import App from '@/App.vue';
import { type AudioLike, setAudioFactory } from '@/features/playback/audio';
import { usePlayerStore } from '@/features/playback/store';

import { json, tokens } from './fakeServer';
import { type FakeSocket, welcome } from './fakeSocket';
import { fakeServices, mountWithApp } from './mount';

type Subscribe = Extract<ClientMessage, { type: 'subscribe' }>;

export const DURATION = 240_000;

export const track = (id: string, format: string | null = 'flac') => ({
  id,
  key: [],
  title: `Titel ${id}`,
  artist: 'Nordlicht',
  album: 'Polarnacht',
  album_artist: 'Nordlicht',
  release_id: 'polarnacht',
  recording_id: `recording-${id}`,
  disc_number: 1,
  track_number: 1,
  duration_ms: DURATION,
  format,
  sample_rate_hz: 44_100,
  bit_depth: 16,
  bitrate_kbps: null,
  effective_quality: null,
  quality_status: null,
  cover: null,
});

export function fakeQueue() {
  return {
    entries: ['1', '2', '3', '4'],
    current: '1' as string | null,
    playing: true,
    position: 0,
    zone: null as string | null,
    /** The entry each play was counted for. */
    plays: [] as string[],
    counted: null as string | null,
    /** No request gets an answer. */
    down: false,
    /** Answers of skips that get lost although the server has carried them out. */
    lose: 0,
    /** Address requests are refused by nobody and answered by nobody. */
    noAddresses: false,
    expiresInMs: 3_600_000,
    /** Skips are answered only after `release()`. */
    held: null as Promise<void> | null,
    /** An entry the server has no delivery for. */
    noUrl: null as string | null,
    /** The server sends no `next` (before the change). */
    older: false,
    nextFormat: 'flac' as string | null,
  };
}

export type FakeQueue = ReturnType<typeof fakeQueue>;

export function stateRow(queue: FakeQueue, change: Partial<FakeQueue> = {}) {
  const { current, entries, position, playing, zone, older, nextFormat } = { ...queue, ...change };
  const index = current ? entries.indexOf(current) : -1;
  const next = index >= 0 ? (entries[index + 1] ?? null) : null;
  return {
    id: 'queue-1',
    key: ['queue-1'],
    output_zone_id: zone,
    generation: 'g1',
    current_entry_id: current,
    current: current ? track(`t-${current}`) : null,
    next_entry_id: next,
    ...(older ? {} : { next: next ? track(`t-${next}`, nextFormat) : null }),
    position_ms: position,
    playing,
    entries: entries.length,
    shortened: false,
    updated_at: '2026-12-30T10:00:00+00:00',
  };
}

export interface Call {
  method: string;
  path: string;
  body: Record<string, unknown>;
}

export interface WorldOptions {
  queue?: FakeQueue;
  /** The server does not answer the renewal of the session. */
  unreachable?: boolean;
  path?: string;
}

export async function playerWorld(
  audio: AudioLike,
  { queue = fakeQueue(), unreachable = false, path = '/local/albums' }: WorldOptions = {},
) {
  setAudioFactory(() => audio);
  const calls: Call[] = [];
  let addresses = 0;
  const record = async (request: Request) => {
    const text = await request.text();
    const body = (text ? JSON.parse(text) : {}) as Record<string, unknown>;
    calls.push({ method: request.method, path: new URL(request.url).pathname, body });
    if (queue.down) throw new TypeError('gone');
    return body;
  };
  const services = fakeServices(
    {
      'POST /api/v1/auth/refresh': () => {
        if (unreachable) throw new TypeError('gone');
        return json(tokens({ role: 'listener' }));
      },
      'POST /api/v1/auth/logout': () => new Response(null, { status: 204 }),
      'POST /api/v1/playback/queue': async (request) => {
        await record(request);
        return json({ entries: 4, shortened: false });
      },
      'POST /api/v1/playback/urls': async (request) => {
        const { entry_ids } = (await record(request)) as { entry_ids: string[] };
        if (queue.noAddresses) return json({ detail: 'bad_gateway' }, 502);
        addresses += 1;
        return json(
          entry_ids.map((id) => ({
            entry_id: id,
            url: id === queue.noUrl ? null : `/api/v1/media/originals/file-${id}?sig=${addresses}`,
            expires_at: new Date(Date.now() + queue.expiresInMs).toISOString(),
            format: 'flac',
          })),
        );
      },
      'POST /api/v1/playback/skip': async (request) => {
        const body = await record(request);
        await queue.held;
        const from = body.from_entry_id as string | undefined;
        if (!from || from === queue.current) {
          const index = queue.entries.indexOf(queue.current!);
          if ((body.position_ms as number) >= DURATION / 2 && queue.counted !== queue.current) {
            queue.plays.push(queue.current!);
            queue.counted = queue.current;
          }
          const target = queue.entries[index + (body.by as number)];
          queue.playing = body.playing as boolean;
          if (target) {
            queue.current = target;
            queue.position = 0;
            queue.counted = null;
          } else if (body.by === 1) queue.playing = false;
        }
        if (queue.lose > 0) {
          queue.lose -= 1;
          throw new TypeError('lost');
        }
        return json({ current_entry_id: queue.current });
      },
      'PUT /api/v1/playback/state': async (request) => {
        await record(request);
        return new Response(null, { status: 204 });
      },
      'PUT /api/v1/playback/output': async (request) => {
        await record(request);
        return new Response(null, { status: 204 });
      },
    },
    { 'anthology.refreshToken': 'device-1.stored' },
  );
  const wrapper = await mountWithApp(App, { path, guard: true });
  const socket = (): FakeSocket => services.sockets.latest();
  const player = usePlayerStore();

  async function open(): Promise<void> {
    socket().open();
    await vi.waitFor(() => expect(socket().last('hello')).toBeDefined());
    socket().receive(welcome());
    await flushPromises();
  }
  if (!unreachable) await open();

  const subscription = () =>
    services.sockets.sockets
      .flatMap((one) => one.sent)
      .filter(
        (message): message is Subscribe =>
          message.type === 'subscribe' && message.data.stream === 'playback.state',
      )
      .at(-1);

  let seq = 0;
  /** Send the state row of the server's queue, or of an earlier moment of it. */
  async function serve(change: Partial<FakeQueue> = {}): Promise<void> {
    await vi.waitFor(() => expect(subscription()).toBeDefined());
    const { sub } = subscription()!;
    const row = stateRow(queue, change) as never as { id: string; key: string[] };
    seq += 1;
    if (seq === 1) {
      socket().receive({ type: 'snapshot_meta', sub, seq, data: { total: 1, counters: {} } });
      socket().receive({ type: 'chunk', sub, data: { chunk: 0, start: 0, rows: [row] } });
    } else {
      socket().receive({
        type: 'delta',
        sub,
        seq,
        data: { op: 'upsert', id: row.id, key: row.key, row, total: 1 },
      });
    }
    await flushPromises();
  }

  /** The live connection breaks and opens again. */
  async function reconnect(): Promise<void> {
    const count = services.sockets.sockets.length;
    socket().serverClose(1006);
    await vi.waitFor(() => expect(services.sockets.sockets.length).toBeGreaterThan(count), {
      timeout: 5_000,
    });
    await open();
  }

  /** Hold the answers of skips back until the returned function is called. */
  function hold(): () => void {
    let release!: () => void;
    queue.held = new Promise<void>((resolve) => (release = resolve));
    return () => {
      queue.held = null;
      release();
    };
  }

  const sent = (path: string, method?: string) =>
    calls
      .filter((call) => call.path === path && (!method || call.method === method))
      .map((call) => call.body);
  const skips = () => sent('/api/v1/playback/skip');
  const reports = () => sent('/api/v1/playback/state');
  const find = (testid: string) => wrapper.find(`[data-testid="${testid}"]`);

  return {
    ...services,
    wrapper,
    queue,
    calls,
    socket,
    player,
    serve,
    reconnect,
    hold,
    sent,
    skips,
    reports,
    find,
  };
}

export type PlayerWorld = Awaited<ReturnType<typeof playerWorld>>;
