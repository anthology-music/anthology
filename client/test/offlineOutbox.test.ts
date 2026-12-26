/**
 * Plays and favorites without a connection (spec: offline): counted by the app, kept per
 * account next to the files, and sent after the connection returns.
 */
import 'fake-indexeddb/auto';

import { flushPromises } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { RETURN_MS } from '@/features/offline/controller';
import type { OutboxData } from '@/features/offline/outbox';
import { useOfflineState } from '@/features/offline/state';
import { useFavoritesStore } from '@/features/personal-data/favorites';
import { setAudioFactory } from '@/features/playback/audio';

import { bridge } from './fakeApp';
import { json } from './fakeServer';
import { cleanUp, connect, ME, SERVER, signedIn, stored } from './offlineApp';
import {
  fakeTimers,
  heard,
  lose,
  own,
  playing,
  playingWorld,
  regain,
  stateRow,
  type World,
} from './offlinePlayback';

vi.mock('@tauri-apps/api/core', () => ({
  invoke: (command: string, args?: unknown, options?: unknown) =>
    bridge.native!.invoke(command, args, options),
}));
vi.mock('@tauri-apps/api/event', () => ({
  listen: (event: string, listener: (event: { payload: unknown }) => void) =>
    bridge.native!.listen(event, listener),
}));

afterEach(async () => {
  await cleanUp();
  setAudioFactory(() => new Audio());
});

const PLAYS = '/api/v1/plays';
const CHANGES = '/api/v1/favorites/changes';
const TAKEOVER = '/api/v1/playback/queue/takeover';

interface SentPlay {
  id: string;
  track_id: string;
  recording_id: string | null;
  played_at: string;
  entry_id: string | null;
}

const plays = (world: World) =>
  world.sent(PLAYS).flatMap((body) => body.plays as unknown as SentPlay[]);
const outbox = (world: World, account = ME) =>
  world.native.offline.outboxes.get(account) as OutboxData | undefined;

/** Hear the current track to its end. */
async function finish(world: World, next: string) {
  heard(world.audio, 240);
  world.audio.emit('ended');
  await vi.waitFor(() => expect(world.audio.src).toBe(own(next)));
  world.audio.loaded();
}

describe('plays without a connection', () => {
  it('counts a track once at half its length and sends it after the return', async () => {
    const world = await playing();
    await lose(world);

    heard(world.audio, 119);
    await flushPromises();
    expect(outbox(world)).toBeUndefined();
    heard(world.audio, 120);
    heard(world.audio, 200);
    await vi.waitFor(() => expect(outbox(world)?.plays).toHaveLength(1));
    const played = outbox(world)!.plays[0]!;
    expect(played).toMatchObject({ track_id: 'a', entry_id: '1' });
    expect(played.id).toMatch(/^[0-9a-f-]{36}$/);

    await regain(world);

    await vi.waitFor(() => expect(outbox(world)).toBeUndefined());
    expect(plays(world)).toEqual([played]);
    expect(world.sent(PLAYS)[0]!.now).toEqual(expect.any(String));
  });

  it('sends ten plays with their times, and only the broken-off one with its entry', async () => {
    const world = await playing();
    await lose(world);
    await world.player.enqueue('append', ['a', 'b', 'c', 'a', 'b', 'c', 'a']);
    const started = Date.now();

    for (const next of ['b', 'c', 'a', 'b', 'c', 'a', 'b', 'c', 'a']) {
      await vi.advanceTimersByTimeAsync(240_000 - 1_000);
      await finish(world, next);
    }
    heard(world.audio, 240);
    await vi.waitFor(() => expect(outbox(world)?.plays).toHaveLength(10));
    await regain(world);
    await vi.waitFor(() => expect(outbox(world)).toBeUndefined());

    const sent = plays(world);
    expect(sent).toHaveLength(10);
    expect(new Set(sent.map((play) => play.id)).size).toBe(10);
    expect(sent.map((play) => play.entry_id)).toEqual(['1', ...Array<null>(9).fill(null)]);
    const times = sent.map((play) => Date.parse(play.played_at));
    expect(times[0]).toBeGreaterThanOrEqual(started);
    expect(times).toEqual([...times].sort((a, b) => a - b));
    expect(new Set(times).size).toBe(10);
  });

  it('keeps them until the server took them, with the same IDs', async () => {
    const world = await playing();
    await lose(world);
    heard(world.audio, 120);
    await vi.waitFor(() => expect(outbox(world)?.plays).toHaveLength(1));
    let tries = 0;
    world.net.routes[`POST ${SERVER}${PLAYS}`] = async (request) => {
      const body = (await request.json()) as Record<string, unknown>;
      world.calls.push({ method: 'POST', path: PLAYS, body });
      // The first answer is lost.
      return (tries += 1) === 1 ? json({}, 502) : new Response(null, { status: 204 });
    };

    await regain(world);
    await vi.waitFor(() => expect(plays(world)).toHaveLength(1));
    // The queue waits for the plays.
    expect(world.sent(TAKEOVER)).toEqual([]);
    await vi.advanceTimersByTimeAsync(RETURN_MS);

    await vi.waitFor(() => expect(outbox(world)).toBeUndefined());
    expect(plays(world).map((play) => play.id)).toEqual([plays(world)[0]!.id, plays(world)[0]!.id]);
    await vi.waitFor(() => expect(world.sent(TAKEOVER)).toHaveLength(1));
  });

  it('sends plays before the queue, and says whether the current one is counted', async () => {
    const world = await playing();
    await lose(world);
    heard(world.audio, 130);
    await vi.waitFor(() => expect(outbox(world)?.plays).toHaveLength(1));

    await regain(world);
    await vi.waitFor(() => expect(world.sent(TAKEOVER)).toHaveLength(1));

    const order = world.calls.map((call) => call.path);
    expect(order.indexOf(PLAYS)).toBeLessThan(order.indexOf(TAKEOVER));
    expect(world.sent(TAKEOVER)[0]).toMatchObject({ counted: true });
  });

  it('leaves a track that is played across the return to the server', async () => {
    const world = await playing();
    await lose(world);
    heard(world.audio, 60);

    await regain(world);
    await vi.waitFor(() => expect(world.sent(TAKEOVER)).toHaveLength(1));
    await connect(world.net);
    await world.serve(stateRow('1', { generation: 'g2', playing: true }));
    heard(world.audio, 200);
    await flushPromises();

    expect(world.sent(TAKEOVER)[0]).toMatchObject({ counted: false });
    expect(outbox(world)).toBeUndefined();
    expect(plays(world)).toEqual([]);
  });

  /** Back, with the takeover on its way until the test releases it. */
  async function held(fail: boolean) {
    const world = await playing();
    await lose(world);
    heard(world.audio, 100);
    let release!: () => void;
    const answered = new Promise<void>((resolve) => (release = resolve));
    let first = true;
    world.answers.takeover = async () => {
      if (!first) return json({ generation: 'g3', current_entry_id: '2' });
      first = false;
      await answered;
      return fail ? json({}, 500) : json({ generation: 'g2', current_entry_id: '1' });
    };
    await regain(world);
    await vi.waitFor(() => expect(world.sent(TAKEOVER)).toHaveLength(1));
    return { world, release };
  }

  it('does not count the current track while the queue is on its way', async () => {
    const { world, release } = await held(false);

    heard(world.audio, 150);
    await flushPromises();
    release();
    await vi.waitFor(() => expect(world.player.local).toBeNull());

    expect(outbox(world)).toBeUndefined();
    expect(plays(world)).toEqual([]);
  });

  it('counts it after all if the takeover failed', async () => {
    const { world, release } = await held(true);

    heard(world.audio, 150);
    release();
    await flushPromises();
    heard(world.audio, 151);

    await vi.waitFor(() =>
      expect(plays(world).length + (outbox(world)?.plays.length ?? 0)).toBe(1),
    );
  });

  it('counts a track that is left while the queue is on its way', async () => {
    const { world, release } = await held(false);

    heard(world.audio, 150);
    await world.player.next();
    await vi.waitFor(() => expect(world.audio.src).toBe(own('b')));
    release();

    await vi.waitFor(() => expect(plays(world).map((play) => play.track_id)).toEqual(['a']));
  });

  // @scenario offline > Plays and favorites without a connection > Other account signs in first
  it('keeps the outbox of an account until that account is signed in again', async () => {
    const native = signedIn();
    await stored(native);
    await stored(native, 'other', ['d'], { account: 'user-2' });
    const waiting = {
      plays: [
        {
          id: '2b6f0c1e-9a1d-4c52-8f0a-5d3f6a1c9e01',
          track_id: 'd',
          recording_id: null,
          played_at: '2026-12-20T10:00:00.000Z',
          entry_id: null,
        },
      ],
      favorites: {},
    };
    await native.offline.setOutbox('user-2', waiting);

    const world = await playingWorld({ native });
    await connect(world.net);
    await flushPromises();

    expect(plays(world)).toEqual([]);
    expect(native.offline.outboxes.get('user-2')).toEqual(waiting);

    // The account that made them signs in.
    await cleanUp({ keep: true });
    const later = await playingWorld({ native, account: 'user-2' });
    await connect(later.net);

    await vi.waitFor(() => expect(plays(later)).toEqual(waiting.plays));
    await vi.waitFor(() => expect(native.offline.outboxes.has('user-2')).toBe(false));
  });
});

describe('a damaged outbox', () => {
  it('is emptied although a change is kept under another name', async () => {
    const native = signedIn();
    await stored(native);
    await native.offline.setOutbox(ME, {
      plays: [],
      favorites: {
        wrong: { target_type: 'release', target_id: 'x', favorite: true, changed_at: 'then' },
      },
    });

    const world = await playingWorld({ native });
    await connect(world.net);

    await vi.waitFor(() => expect(native.offline.outboxes.has(ME)).toBe(false));
    expect(world.sent(CHANGES)).toHaveLength(1);
  });
});

describe('favorites without a connection', () => {
  const marked = () => useFavoritesStore().has('release', 'polarnacht');

  // @scenario offline > Plays and favorites without a connection > Favorite visible at once
  it('shows a change at once, also after a restart, and sends the last one', async () => {
    const native = signedIn();
    await stored(native);
    fakeTimers();
    await playingWorld({ native, down: true, path: '/' });
    await vi.waitFor(() => expect(useOfflineState().offline).toBe(true));
    expect(marked()).toBe(false);

    await useFavoritesStore().toggle('release', 'polarnacht');
    expect(marked()).toBe(true);
    // What leaving the server would lose is known without a restart.
    await vi.waitFor(() => expect(useOfflineState().unsent).toEqual({ plays: 0, favorites: 1 }));

    await cleanUp({ keep: true });
    fakeTimers();
    const restarted = await playingWorld({ native, down: true, path: '/' });
    await vi.waitFor(() => expect(marked()).toBe(true));

    await useFavoritesStore().toggle('release', 'polarnacht');
    expect(marked()).toBe(false);
    await useFavoritesStore().toggle('release', 'polarnacht');
    await regain(restarted);

    await vi.waitFor(() => expect(restarted.sent(CHANGES)).toHaveLength(1));
    expect(restarted.sent(CHANGES)[0]!.changes).toEqual([
      {
        target_type: 'release',
        target_id: 'polarnacht',
        favorite: true,
        changed_at: expect.any(String),
      },
    ]);
    await vi.waitFor(() => expect(native.offline.outboxes.has(ME)).toBe(false));
    await vi.waitFor(() => expect(useOfflineState().unsent.favorites).toBe(0));
    expect(restarted.sent(CHANGES)[0]!.now).toEqual(expect.any(String));
  });

  it('knows the favorites of the server without a connection', async () => {
    const world = await playing();
    await vi.waitFor(() =>
      expect(
        world
          .socket()
          .sent.some((m) => m.type === 'subscribe' && m.data.stream === 'personal.favorites'),
      ).toBe(true),
    );
    const sub = world
      .socket()
      .sent.find((m) => m.type === 'subscribe' && m.data.stream === 'personal.favorites')!;
    const id = (sub as { sub: number | string }).sub as never;
    world
      .socket()
      .receive({ type: 'snapshot_meta', sub: id, seq: 1, data: { total: 1, counters: {} } });
    world.socket().receive({
      type: 'chunk',
      sub: id,
      data: {
        chunk: 0,
        start: 0,
        rows: [{ id: 'f1', key: ['f1'], target_type: 'release', target_id: 'polarnacht' }] as never,
      },
    });
    await flushPromises();

    await lose(world);

    await vi.waitFor(() => expect(marked()).toBe(true));
  });
});

describe('what the server refuses for good', () => {
  it('drops only the refused entries and goes on with the queue', async () => {
    const world = await playing();
    await lose(world);
    await world.player.enqueue('append', ['a']);
    for (const next of ['b', 'c', 'a']) await finish(world, next);
    await vi.waitFor(() => expect(outbox(world)?.plays).toHaveLength(3));
    const bad = outbox(world)!.plays[1]!.id;
    const added: string[] = [];
    world.net.routes[`POST ${SERVER}${PLAYS}`] = async (request) => {
      const body = (await request.json()) as { plays: SentPlay[] };
      if (body.plays.some((play) => play.id === bad)) return json({}, 422);
      added.push(...body.plays.map((play) => play.track_id));
      return new Response(null, { status: 204 });
    };

    await regain(world);

    await vi.waitFor(() => expect(world.sent(TAKEOVER)).toHaveLength(1));
    expect(added).toEqual(['a', 'c']);
    expect(outbox(world)).toBeUndefined();
  });

  it('keeps everything on an answer that may be different later', async () => {
    const world = await playing();
    await lose(world);
    heard(world.audio, 120);
    await vi.waitFor(() => expect(outbox(world)?.plays).toHaveLength(1));
    let requests = 0;
    world.net.routes[`POST ${SERVER}${PLAYS}`] = () => {
      requests += 1;
      return json({}, 429);
    };

    await regain(world);
    await vi.waitFor(() => expect(requests).toBe(1));

    expect(outbox(world)?.plays).toHaveLength(1);
    expect(world.sent(TAKEOVER)).toEqual([]);
  });
});
