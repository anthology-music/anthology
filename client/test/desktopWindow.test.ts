/**
 * Window and tray of the desktop app: closing, quitting and the tray menu (spec: client-apps,
 * Playback with a closed window). The native side is faked, everything else is the real client.
 */
import 'fake-indexeddb/auto';

import type { ClientMessage } from '@anthology/api-types';
import { flushPromises } from '@vue/test-utils';
import Dexie from 'dexie';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { setAudioFactory } from '@/features/playback/audio';
import { usePlayerStore } from '@/features/playback/store';
import { setServices } from '@/services';

import { bridge, network, startApp } from './fakeApp';
import { FakeAudio } from './fakeAudio';
import { fakeNative } from './fakeNative';
import { json, tokens } from './fakeServer';
import { type FakeSocket, welcome } from './fakeSocket';

vi.mock('@tauri-apps/api/core', () => ({
  invoke: (command: string, args?: unknown, options?: unknown) =>
    bridge.native!.invoke(command, args, options),
}));
vi.mock('@tauri-apps/api/event', () => ({
  listen: (event: string, listener: (event: { payload: unknown }) => void) =>
    bridge.native!.listen(event, listener),
}));

const SERVER = 'https://music.example.org';

type Subscribe = Extract<ClientMessage, { type: 'subscribe' }>;

const row = (current: string | null, { zone = null as string | null, playing = false } = {}) => ({
  id: 'queue-1',
  key: ['queue-1'],
  generation: 'g1',
  current_entry_id: current,
  current: current
    ? {
        id: `t-${current}`,
        key: [],
        title: `Titel ${current}`,
        artist: 'Nordlicht',
        album: 'Polarnacht',
        album_artist: 'Nordlicht',
        release_id: 'polarnacht',
        recording_id: null,
        disc_number: 1,
        track_number: 1,
        duration_ms: 240_000,
        format: 'flac',
        effective_quality: null,
        quality_status: null,
      }
    : null,
  next_entry_id: current === '1' ? '2' : null,
  position_ms: 0,
  playing,
  entries: 2,
  shortened: false,
  output_zone_id: zone,
  updated_at: '2026-12-26T10:00:00+00:00',
});

/** The signed-in app with its player, connected. */
async function start() {
  const audio = new FakeAudio();
  setAudioFactory(() => audio);
  const native = fakeNative({
    server: { url: SERVER, deviceId: 'device-1', insecureConfirmed: false },
    token: 'device-1.stored',
  });
  const writes: { path: string; body: Record<string, unknown> }[] = [];
  const written = async (request: Request) => {
    const text = await request.text();
    writes.push({
      path: `${request.method} ${new URL(request.url).pathname}`,
      body: (text ? JSON.parse(text) : {}) as Record<string, unknown>,
    });
  };
  // The answer to a skip: the entry that is current afterwards.
  const queue = { current: '2' };
  const net = network({
    [`POST ${SERVER}/api/v1/auth/refresh`]: () => json(tokens({ role: 'listener' })),
    [`PUT ${SERVER}/api/v1/playback/state`]: async (request) => {
      await written(request);
      return new Response(null, { status: 204 });
    },
    [`PUT ${SERVER}/api/v1/playback/output`]: async (request) => {
      await written(request);
      return new Response(null, { status: 204 });
    },
    [`POST ${SERVER}/api/v1/playback/skip`]: async (request) => {
      await written(request);
      return json({ current_entry_id: queue.current });
    },
    [`POST ${SERVER}/api/v1/playback/urls`]: async (request) => {
      const { entry_ids } = (await request.json()) as { entry_ids: string[] };
      return json(
        entry_ids.map((id) => ({
          entry_id: id,
          url: `/api/v1/media/originals/file-${id}?sig=x`,
          expires_at: new Date(Date.now() + 3_600_000).toISOString(),
          format: 'flac',
        })),
      );
    },
  });
  const app = await startApp(native, { path: '/local/albums' });
  await vi.waitFor(() => expect(net.sockets.length).toBeGreaterThan(0));
  const socket = net.sockets.at(-1)!;
  socket.open();
  await vi.waitFor(() => expect(socket.last('hello')).toBeDefined());
  socket.receive(welcome());
  await flushPromises();
  return { app, native, net, audio, writes, queue, serve: serving(socket) };
}

/** Sends the queue's state, first as a snapshot and then as deltas. */
function serving(socket: FakeSocket) {
  let seq = 0;
  return async (state: ReturnType<typeof row>) => {
    let sub = '';
    await vi.waitFor(() => {
      const found = socket.sent
        .filter(
          (message): message is Subscribe =>
            message.type === 'subscribe' && message.data.stream === 'playback.state',
        )
        .at(-1);
      expect(found).toBeDefined();
      sub = found!.sub;
    });
    seq += 1;
    if (seq === 1) {
      socket.receive({ type: 'snapshot_meta', sub, seq, data: { total: 1, counters: {} } });
      socket.receive({ type: 'chunk', sub, data: { chunk: 0, start: 0, rows: [state] } });
    } else {
      socket.receive({
        type: 'delta',
        sub,
        seq,
        data: { op: 'upsert', id: state.id, key: state.key, row: state, total: 1 },
      });
    }
    await flushPromises();
  };
}

type Started = Awaited<ReturnType<typeof start>>;

/** Plays the first entry of the queue on this computer. */
async function playing(started: Started) {
  await started.serve(row('1'));
  await vi.waitFor(() => expect(started.audio.src).toContain('file-1'));
  await usePlayerStore().play();
  started.audio.loaded();
  started.writes.length = 0;
}

async function event(started: Started, name: string, payload?: unknown) {
  started.native.emit(name, payload);
  await flushPromises();
}

const count = (started: Started, command: string) => started.native.commands(command).length;

const ended = (started: Started) => vi.waitFor(() => expect(count(started, 'app_quit')).toBe(1));

afterEach(async () => {
  setServices(null);
  setAudioFactory(() => new Audio());
  vi.unstubAllGlobals();
  document.body.innerHTML = '';
  localStorage.clear();
  for (const name of await Dexie.getDatabaseNames()) await Dexie.delete(name);
});

describe('closing the window', () => {
  // @scenario client-apps > Playback with a closed window > Closing during playback
  it('hides the window while a track plays, which goes on with the following entry', async () => {
    const started = await start();
    await playing(started);

    await event(started, 'close-requested');

    expect(count(started, 'window_hide')).toBe(1);
    expect(count(started, 'app_quit')).toBe(0);
    expect(started.audio.paused).toBe(false);

    // The track ends: the next one is loaded and played, with the window still hidden.
    const plays = started.audio.plays;
    started.audio.paused = true;
    started.audio.emit('pause');
    started.audio.emit('ended');
    await vi.waitFor(() =>
      expect(started.writes.map((write) => write.path)).toContain('POST /api/v1/playback/skip'),
    );
    await started.serve(row('2'));
    await vi.waitFor(() => expect(started.audio.src).toContain('file-2'));
    await vi.waitFor(() => expect(started.audio.plays).toBeGreaterThan(plays));
    expect(started.audio.paused).toBe(false);
    expect(count(started, 'app_quit')).toBe(0);
  });

  it('counts as playing between two tracks', async () => {
    const started = await start();
    await playing(started);
    started.audio.paused = true;
    started.audio.emit('pause');

    await event(started, 'close-requested');

    expect(count(started, 'window_hide')).toBe(1);
    expect(count(started, 'app_quit')).toBe(0);
  });

  // @scenario client-apps > Playback with a closed window > Closing without playback
  it.each([
    ['nothing was ever played', async (started: Started) => void (await started.serve(row(null)))],
    [
      'playback is paused',
      async (started: Started) => {
        await playing(started);
        await usePlayerStore().pause();
      },
    ],
    [
      'the queue was emptied during playback',
      async (started: Started) => {
        await playing(started);
        await started.serve(row(null));
      },
    ],
  ])('quits the app when %s', async (_, arrange) => {
    const started = await start();
    await arrange(started);

    await event(started, 'close-requested');

    await ended(started);
    expect(count(started, 'window_hide')).toBe(0);
  });

  // @scenario client-apps > Playback with a closed window > Closing without playback
  it('quits the app while only a zone plays, and leaves the zone playing', async () => {
    const started = await start();
    await playing(started);
    // Handed over to a zone, which plays.
    await started.serve(row('1', { zone: 'zone-1', playing: true }));
    started.writes.length = 0;

    await event(started, 'close-requested');

    await ended(started);
    expect(count(started, 'window_hide')).toBe(0);
    // Nothing is told to the server that would change the zone.
    expect(started.writes).toEqual([]);
  });

  it('keeps running when the queue ends while the window is hidden', async () => {
    const started = await start();
    await playing(started);
    await event(started, 'close-requested');
    // The server keeps the last entry at the end of the queue.
    started.queue.current = '1';

    started.audio.emit('ended');
    await vi.waitFor(() => expect(started.audio.paused).toBe(true));
    await flushPromises();

    expect(count(started, 'app_quit')).toBe(0);
  });

  it('keeps running when playback is paused while the window is hidden', async () => {
    const started = await start();
    await playing(started);
    await event(started, 'close-requested');

    await event(started, 'tray-action', { action: 'playPause' });

    expect(started.audio.paused).toBe(true);
    expect(count(started, 'app_quit')).toBe(0);
  });
});

describe('quitting', () => {
  it('stops playback, reports the position and ends the app', async () => {
    const started = await start();
    await playing(started);
    started.audio.currentTime = 61;

    await event(started, 'quit-requested');

    await ended(started);
    expect(started.audio.paused).toBe(true);
    expect(started.writes).toEqual([
      {
        path: 'PUT /api/v1/playback/state',
        body: { current_entry_id: '1', position_ms: 61_000, playing: false },
      },
    ]);
  });

  it('takes the way out once, however often it is asked for', async () => {
    const started = await start();
    await playing(started);

    started.native.emit('quit-requested');
    started.native.emit('quit-requested');
    await event(started, 'close-requested');

    await ended(started);
    expect(started.writes).toHaveLength(1);
  });

  it('ends only when a renewed sign-in is stored', async () => {
    const started = await start();
    let store!: () => void;
    const gate = new Promise<void>((resolve) => (store = resolve));
    const invoke = started.native.invoke;
    started.native.invoke = (command, args, options) =>
      command === 'secret_set'
        ? gate.then(() => invoke(command, args, options))
        : invoke(command, args, options);

    const renewal = started.app.services.session.refresh();
    await flushPromises();
    await event(started, 'quit-requested');
    expect(count(started, 'app_quit')).toBe(0);

    store();
    await renewal;
    await ended(started);
  });

  it('ends although the server does not take the position', async () => {
    const started = await start();
    await playing(started);
    started.net.routes[`PUT ${SERVER}/api/v1/playback/state`] = () =>
      new Promise<Response>(() => {});

    await event(started, 'quit-requested');

    await vi.waitFor(() => expect(count(started, 'app_quit')).toBe(1), { timeout: 3_000 });
  });
});

describe('the tray menu', () => {
  const tray = (started: Started) => started.native.commands('tray_state').at(-1)!.args;
  const labels = {
    show: 'Fenster anzeigen',
    play: 'Abspielen',
    pause: 'Pause',
    next: 'Nächster Titel',
    quit: 'Beenden',
  };

  it('follows the player and speaks the chosen language', async () => {
    const started = await start();
    expect(tray(started)).toEqual({ canPlay: false, playing: false, labels });

    await playing(started);
    await flushPromises();
    expect(tray(started)).toEqual({ canPlay: true, playing: true, labels });

    const { locale } = started.app.wrapper.vm.$i18n as unknown as { locale: string };
    expect(locale).toBe('de');
    (started.app.wrapper.vm.$i18n as unknown as { locale: string }).locale = 'en';
    await flushPromises();
    expect(tray(started)).toMatchObject({ labels: { show: 'Show window', quit: 'Quit' } });
  });

  it('plays, pauses and skips', async () => {
    const started = await start();
    await playing(started);

    await event(started, 'tray-action', { action: 'playPause' });
    expect(started.audio.paused).toBe(true);
    await event(started, 'tray-action', { action: 'playPause' });
    expect(started.audio.paused).toBe(false);
    started.writes.length = 0;
    await event(started, 'tray-action', { action: 'next' });
    expect(started.writes.map((write) => write.path)).toContain('POST /api/v1/playback/skip');
  });
});
