/**
 * The player of an app with offline content (spec: offline, playback): its own files while
 * connected, its own queue without a connection, and the return to the server.
 */
import 'fake-indexeddb/auto';

import { flushPromises } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { SLOW_MS } from '@/features/offline/controller';
import { OfflineIndex } from '@/features/offline/db';
import { useOfflineState } from '@/features/offline/state';
import { setAudioFactory } from '@/features/playback/audio';
import { usePlayerStore } from '@/features/playback/store';

import { bridge } from './fakeApp';
import { json } from './fakeServer';
import { cleanUp, connect, SERVER, signedIn, stored } from './offlineApp';
import {
  fakeTimers,
  heard,
  lose,
  own,
  playing,
  playingWorld,
  regain,
  stateRow,
  streamed,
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

const TAKEOVER = '/api/v1/playback/queue/takeover';
const REPORT = '/api/v1/playback/state';

const title = (world: World) => world.app.wrapper.find('[data-testid="player-title"]').text();

describe('its own files while connected', () => {
  // @scenario playback > Playback on this device > Track that is stored on the computer
  it('plays the stored file of the audio it would receive', async () => {
    const world = await playing();

    expect(world.audio.src).toBe(own('a'));
    // No audio is requested: the only addresses of media the app used are its own.
    expect(world.net.requests.filter((request) => request.includes('/media/'))).toEqual([]);
    expect(world.audio.plays).toBeGreaterThan(0);
    expect(world.native.offline.addresses).toBeGreaterThan(0);
  });

  // @scenario playback > Playback on this device > Stored in a lower quality
  it('streams from the server if the stored file is not the one it would receive', async () => {
    const world = await playing({ keys: { a: 'a-flac-original' }, prefer: false });

    expect(world.audio.src).toBe(streamed('a'));
  });

  // @scenario playback > Playback on this device > Stored music preferred
  it('plays the stored copy of another quality without asking for an address', async () => {
    // The server would deliver another file than the one that is stored.
    const world = await playing({ keys: { a: 'a-flac-original' } });

    expect(world.audio.src).toBe(own('a'));
    expect(world.sent('/api/v1/playback/urls')).toEqual([]);
    expect(world.net.requests.filter((request) => request.includes('/media/'))).toEqual([]);
  });

  it('asks for no address of a stored track that comes next', async () => {
    const world = await playing({ there: ['b', 'c'] });

    // "a" is streamed, "b" is stored.
    expect(world.audio.src).toBe(streamed('a'));
    expect(world.sent('/api/v1/playback/urls')).toEqual([{ entry_ids: ['1'] }]);
  });

  it('streams a track whose stored file cannot be read', async () => {
    const world = await playing();
    expect(world.audio.src).toBe(own('a'));

    world.audio.emit('error');

    await vi.waitFor(() => expect(world.audio.src).toBe(streamed('a')));
    expect(world.player.problems.size).toBe(0);
    expect(world.audio.paused).toBe(false);
  });

  it('keeps the address of the file service for no longer than one track', async () => {
    const world = await playing();
    const before = world.native.offline.addresses;

    await world.serve(stateRow('2', { playing: true }));
    await vi.waitFor(() => expect(world.audio.src).toBe(own('b')));

    expect(world.native.offline.addresses).toBeGreaterThan(before);
  });
});

describe('losing the connection while playing', () => {
  // @scenario offline > Playing without a connection > Connection lost while playing
  it('plays on, from the stored file once the stream runs dry, and on with the queue', async () => {
    const world = await playing({ keys: { a: 'a-other', b: 'b-other' }, prefer: false });
    heard(world.audio, 60);

    await lose(world);
    // The stream still has data.
    expect(world.audio.src).toBe(streamed('a'));
    world.audio.emit('waiting');
    await vi.waitFor(() => expect(world.audio.src).toBe(own('a')));
    world.audio.loaded();
    expect(world.audio.currentTime).toBe(60);
    expect(world.audio.paused).toBe(false);

    world.audio.currentTime = 240;
    world.audio.emit('ended');

    await vi.waitFor(() => expect(world.audio.src).toBe(own('b')));
    expect(title(world)).toBe('Titel b');
    expect(world.audio.paused).toBe(false);
  });

  it('switches at once if the stream has already failed', async () => {
    const world = await playing({ keys: { a: 'a-other' }, prefer: false });
    heard(world.audio, 30);
    fakeTimers();
    world.net.down.add(SERVER);

    world.audio.emit('error');
    await vi.waitFor(() => expect(world.audio.src).toBe(own('a')), { timeout: 10_000 });

    expect(useOfflineState().offline).toBe(true);
    expect(world.player.problems.size).toBe(0);
  });

  // @scenario offline > Playing without a connection > Connection breaks without notice
  it('goes on with the next stored track when the track ends and the skip gets no answer', async () => {
    const world = await playing({ there: ['a', 'c'] });
    // Nothing reports the loss: the socket stays open.
    world.net.down.add(SERVER);

    world.audio.currentTime = 240;
    world.audio.emit('ended');

    await vi.waitFor(() => expect(world.audio.src).toBe(own('c')));
    expect(title(world)).toBe('Titel c');
    expect(world.audio.paused).toBe(false);
    expect(world.player.problems.get('2')).toBe('notStored');
  });

  it('carries a skip out itself if it gets no answer within five seconds', async () => {
    const world = await playing();
    fakeTimers();
    world.net.silent.add(SERVER);

    void world.player.next();
    await vi.advanceTimersByTimeAsync(SLOW_MS);

    await vi.waitFor(() => expect(world.audio.src).toBe(own('b')));
  });

  it('hands the entry it plays back after an outage too short for the offline mode', async () => {
    const world = await playing();
    const skip = `POST ${SERVER}/api/v1/playback/skip`;
    // Only the skip gets no answer.
    world.net.routes[skip] = () => Promise.reject(new TypeError('gone'));

    await world.player.next();

    await vi.waitFor(() =>
      expect(world.sent(REPORT).at(-1)).toEqual({
        current_entry_id: '2',
        position_ms: 0,
        playing: true,
        counted: false,
      }),
    );
    expect(useOfflineState().offline).toBe(false);
    // It follows the server again.
    await world.serve(stateRow('3', { playing: true }));
    await vi.waitFor(() => expect(world.audio.src).toBe(own('c')));
    expect(world.sent(TAKEOVER)).toEqual([]);
  });

  // @scenario offline > Playing without a connection > Restart without a connection
  it('shows the track at its position, paused, after a restart', async () => {
    const world = await playing();
    await lose(world);
    heard(world.audio, 90);
    await world.player.leave();
    await cleanUp({ keep: true });

    const restarted = await playingWorld({ native: world.native, path: '/', down: true });
    await vi.waitFor(() => expect(restarted.audio.src).toBe(own('a')), { timeout: 10_000 });
    restarted.audio.loaded();
    await flushPromises();

    expect(useOfflineState().offline).toBe(true);
    expect(title(restarted as never)).toBe('Titel a');
    expect(restarted.audio.currentTime).toBe(90);
    expect(restarted.audio.plays).toBe(0);
    expect(restarted.app.wrapper.find('[data-testid="player-position"]').text()).toBe('1:30');
  }, 20_000);

  it('controls no zone any more and plays on this computer what the user starts', async () => {
    const world = await playingWorld();
    await connect(world.net);
    await world.serve(stateRow('1', { zone: 'kitchen', playing: true }));
    await world.serveQueue();

    await lose(world);

    expect(world.player.outputZone).toBeNull();
    expect(world.audio.paused).toBe(true);
    await world.player.play();
    await vi.waitFor(() => expect(world.audio.src).toBe(own('a')));
    expect(world.audio.paused).toBe(false);
  });

  it('stays with its own queue if the loss comes while the last connection is handled', async () => {
    const world = await playingWorld();
    let release!: () => void;
    const held = new Promise<void>((resolve) => (release = resolve));
    const read = world.native.offline.outbox;
    let reads = 0;
    // The handling of the first connection waits for the outbox.
    world.native.offline.outbox = async (account) => {
      if ((reads += 1) === 1) await held;
      return read(account);
    };
    await connect(world.net);
    await world.serve(stateRow('1', { zone: 'kitchen', playing: true }));
    await world.serveQueue();
    await vi.waitFor(() => expect(reads).toBeGreaterThan(0));

    await lose(world);
    release();
    await flushPromises();

    expect(world.player.local).not.toBeNull();
    expect(world.player.outputZone).toBeNull();
  });

  it('plays a list from the index, adds to the queue and seeks without requests', async () => {
    const world = await playing();
    await lose(world);
    const requests = world.net.requests.length;

    await world.player.playList({ list: 'release_tracks', release_id: 'polarnacht' }, 'c');
    await vi.waitFor(() => expect(world.audio.src).toBe(own('c')));
    await world.player.enqueue('append', ['a']);
    await world.player.enqueue('next', ['b']);
    world.audio.loaded();
    await world.player.seek(120_000);

    expect(world.audio.currentTime).toBe(120);
    expect(world.player.local!.entries.map((entry) => entry.track.id)).toEqual([
      'a',
      'b',
      'c',
      'b',
      'a',
    ]);
    expect(world.net.requests.slice(requests).filter((r) => r.includes('/playback/'))).toEqual([]);
  });

  it('shows the queue of the app with what is not stored', async () => {
    const world = await playing({ there: ['a', 'c'] });
    await lose(world);

    await world.app.wrapper.find('[data-testid="player-queue"]').trigger('click');

    await vi.waitFor(() =>
      expect(world.app.wrapper.find('[data-testid="queue-entry-2"]').text()).toContain(
        'Nicht offline gespeichert',
      ),
    );
    expect(world.app.wrapper.find('[data-testid="queue-entry-1"]').classes()).toContain(
      'queue-panel__row--current',
    );
  });
});

describe('the return to the server', () => {
  // @scenario offline > Return to the server > Connection returns while playing
  it('plays on and replaces the queue of the server with its own', async () => {
    const world = await playing();
    await lose(world);
    heard(world.audio, 42);
    const [source, plays] = [world.audio.src, world.audio.plays];

    await regain(world);

    await vi.waitFor(() => expect(world.sent(TAKEOVER)).toHaveLength(1));
    expect(world.sent(TAKEOVER)[0]).toEqual({
      track_ids: ['a', 'b', 'c'],
      current: 0,
      position_ms: 42_000,
      playing: true,
      counted: false,
    });
    expect([world.audio.src, world.audio.plays, world.audio.paused]).toEqual([
      source,
      plays,
      false,
    ]);
  });

  it('does not take its own queue up again if an entry was chosen during the return', async () => {
    const world = await playing();
    await lose(world);
    let answer: (ids: Set<string>) => void = () => undefined;
    vi.spyOn(OfflineIndex.prototype, 'storedTracks').mockReturnValueOnce(
      new Promise((resolve) => (answer = resolve)) as never,
    );
    const chosen = world.player.playEntry('2');

    await regain(world);
    await vi.waitFor(() => expect(world.player.local).toBeNull());
    answer(new Set(['a', 'b', 'c']));
    await chosen;

    expect(world.player.local).toBeNull();
  });

  // @scenario offline > Return to the server > Nothing played
  it('leaves the queue of the server if nothing was played', async () => {
    const world = await playing();
    await world.player.pause();
    await lose(world);

    await regain(world);

    expect(world.sent(TAKEOVER)).toEqual([]);
    expect(world.player.local).toBeNull();
  });

  // @scenario offline > Return to the server > Queue with tracks that are not stored
  it('hands over all tracks of the queue, also those that are not stored', async () => {
    const world = await playing({ there: ['a', 'c'] });
    await lose(world);

    await regain(world);

    await vi.waitFor(() => expect(world.sent(TAKEOVER)).toHaveLength(1));
    expect(world.sent(TAKEOVER)[0]!.track_ids).toEqual(['a', 'b', 'c']);
  });

  // @scenario offline > Return to the server > App closed before the return
  it('hands the queue over at the next start, paused at its position', async () => {
    const world = await playing();
    await lose(world);
    heard(world.audio, 75);
    await world.player.leave();
    await cleanUp({ keep: true });

    const restarted = await playingWorld({ native: world.native });
    await connect(restarted.net);

    await vi.waitFor(() => expect(restarted.sent(TAKEOVER)).toHaveLength(1));
    expect(restarted.sent(TAKEOVER)[0]).toEqual({
      track_ids: ['a', 'b', 'c'],
      current: 0,
      position_ms: 75_000,
      playing: false,
      counted: false,
    });
  });

  it('does not hand the same queue over again at the next start', async () => {
    const world = await playing();
    await lose(world);
    await regain(world);
    await vi.waitFor(() => expect(world.player.local).toBeNull());
    await flushPromises();
    await cleanUp({ keep: true });

    const restarted = await playingWorld({ native: world.native });
    await connect(restarted.net);
    await flushPromises();

    expect(restarted.sent(TAKEOVER)).toEqual([]);
  });

  // @scenario offline > Return to the server > Device controlled a zone
  it('keeps playing itself after a zone, which plays on', async () => {
    const world = await playingWorld();
    await connect(world.net);
    await world.serve(stateRow('1', { zone: 'kitchen', playing: true }));
    await world.serveQueue();
    await lose(world);
    await world.player.play();
    await vi.waitFor(() => expect(world.audio.paused).toBe(false));

    await regain(world);
    await vi.waitFor(() => expect(world.sent(TAKEOVER)).toHaveLength(1));
    await connect(world.net);
    await world.serve(stateRow('1', { generation: 'g2', playing: true }));

    expect(world.audio.paused).toBe(false);
    expect(world.audio.src).toBe(own('a'));
    expect(world.player.outputZone).toBeNull();
    // Nothing was sent to the zone: it plays on.
    expect(world.calls.filter((call) => call.path.includes('/zones/'))).toEqual([]);
    expect(world.sent('/api/v1/playback/output')).toEqual([]);
  });

  // @scenario offline > Return to the server > Current track deleted meanwhile
  it('plays a deleted track to its end and then the next one', async () => {
    const world = await playing();
    await lose(world);
    world.answers.current = '2';
    await regain(world);
    await vi.waitFor(() => expect(world.sent(TAKEOVER)).toHaveLength(1));
    await connect(world.net);

    await world.serve(stateRow('2', { generation: 'g2', playing: true }));

    expect(world.audio.src).toBe(own('a'));
    expect(world.audio.paused).toBe(false);
    expect(title(world)).toBe('Titel a');
    world.audio.currentTime = 240;
    world.audio.emit('ended');
    await vi.waitFor(() => expect(world.audio.src).toBe(own('b')));
    expect(title(world)).toBe('Titel b');
  });

  /** Back, with the takeover held back until the test answers it. */
  async function held() {
    const world = await playing();
    await lose(world);
    let release!: () => void;
    const answered = new Promise<void>((resolve) => (release = resolve));
    let first = true;
    world.answers.takeover = async () => {
      const generation = first ? 'g2' : 'g3';
      first = false;
      if (generation === 'g2') await answered;
      return json({ generation, current_entry_id: world.answers.current });
    };
    await regain(world);
    await vi.waitFor(() => expect(world.sent(TAKEOVER)).toHaveLength(1));
    await connect(world.net);
    return { world, release };
  }

  it('ignores a state of the old queue before the takeover and before its answer', async () => {
    const { world, release } = await held();

    await world.serve(stateRow('3', { generation: 'g1' }));
    expect(world.audio.src).toBe(own('a'));
    release();
    await flushPromises();
    // Late: the old queue once more, after the answer.
    await world.serve(stateRow('3', { generation: 'g1' }));

    expect(world.audio.src).toBe(own('a'));
    expect(title(world)).toBe('Titel a');
    await world.serve(stateRow('1', { generation: 'g2', playing: true }));
    expect(world.audio.src).toBe(own('a'));
    await vi.waitFor(() =>
      expect(world.sent(REPORT).at(-1)).toMatchObject({ current_entry_id: '1', playing: true }),
    );
  });

  it('takes a state of the new queue that arrives before the answer', async () => {
    const { world, release } = await held();

    await world.serve(stateRow('1', { generation: 'g2', playing: true }));
    release();
    await vi.waitFor(() => expect(world.player.local).toBeNull());

    expect(world.player.state!.generation).toBe('g2');
    expect(world.audio.src).toBe(own('a'));
  });

  it('sends the queue again after a skip during the request', async () => {
    const { world, release } = await held();

    await world.player.next();
    await vi.waitFor(() => expect(world.audio.src).toBe(own('b')));
    release();

    await vi.waitFor(() => expect(world.sent(TAKEOVER)).toHaveLength(2));
    expect(world.sent(TAKEOVER)[1]).toMatchObject({ current: 1, playing: true });
    await vi.waitFor(() => expect(world.player.local).toBeNull());
  });

  it('sends the queue again after a track ends during the request', async () => {
    const { world, release } = await held();

    world.audio.currentTime = 240;
    world.audio.emit('ended');
    await vi.waitFor(() => expect(world.audio.src).toBe(own('b')));
    release();

    await vi.waitFor(() => expect(world.sent(TAKEOVER)).toHaveLength(2));
    expect(world.sent(TAKEOVER)[1]).toMatchObject({ current: 1 });
    expect(world.sent('/api/v1/playback/skip')).toEqual([]);
  });

  it('goes on with its own queue if the takeover fails, and tries again', async () => {
    const world = await playing();
    await lose(world);
    let answers = 0;
    world.answers.takeover = () =>
      (answers += 1) === 1
        ? json({ detail: 'busy' }, 500)
        : json({ generation: 'g2', current_entry_id: '1' });

    await regain(world);
    await vi.waitFor(() => expect(world.sent(TAKEOVER)).toHaveLength(1));
    expect(world.player.local).not.toBeNull();
    await vi.advanceTimersByTimeAsync(15_000);

    await vi.waitFor(() => expect(world.sent(TAKEOVER)).toHaveLength(2));
    await vi.waitFor(() => expect(usePlayerStore().local).toBeNull());
  });
});

describe('a start without a connection, then one', () => {
  it('keeps the queue and hands it over once the session is back', async () => {
    const world = await playing();
    await lose(world);
    heard(world.audio, 20);
    await world.player.leave();
    await cleanUp({ keep: true });

    fakeTimers();
    const restarted = await playingWorld({ native: world.native, path: '/', down: true });
    await vi.waitFor(() => expect(restarted.audio.src).toBe(own('a')), { timeout: 10_000 });
    await regain(restarted);

    await vi.waitFor(() => expect(restarted.sent(TAKEOVER)).toHaveLength(1));
    expect(restarted.sent(TAKEOVER)[0]).toMatchObject({ current: 0, position_ms: 20_000 });
  }, 20_000);
});

describe('an album without a connection', () => {
  // @scenario offline > Playing without a connection > Album without a connection
  it('plays from the chosen track on to the end of the album', async () => {
    const native = signedIn();
    await stored(native, 'polarnacht', ['a', 'b', 'c', 'd', 'e']);
    const world = await playingWorld({ native, down: true, path: '/' });
    await vi.waitFor(() => expect(useOfflineState().offline).toBe(true));

    await world.player.playList({ list: 'release_tracks', release_id: 'polarnacht' }, 'c');

    for (const track of ['c', 'd', 'e']) {
      await vi.waitFor(() => expect(world.audio.src).toBe(own(track)));
      expect(world.audio.paused).toBe(false);
      world.audio.currentTime = 240;
      world.audio.emit('ended');
    }
    // The last track has ended.
    await flushPromises();
  });
});

describe('what is kept of the app’s queue', () => {
  afterEach(() => vi.restoreAllMocks());

  /** Writes into the index, by table. */
  function writes() {
    const counts = { entries: 0, queues: 0 };
    const put = IDBObjectStore.prototype.put;
    vi.spyOn(IDBObjectStore.prototype, 'put').mockImplementation(function (
      this: IDBObjectStore,
      ...args: Parameters<IDBObjectStore['put']>
    ) {
      if (this.name === 'queueEntries') counts.entries += 1;
      if (this.name === 'queues') counts.queues += 1;
      return put.apply(this, args);
    });
    return counts;
  }

  it('writes the entries only when they change', async () => {
    const world = await playing();
    await flushPromises();
    const counts = writes();

    await world.serve(stateRow('2', { playing: true }));
    await world.serve(stateRow('3', { playing: true, position: 1_000 }));
    await vi.waitFor(() => expect(counts.queues).toBeGreaterThan(0));

    expect(counts.entries).toBe(0);
    await lose(world);
    await world.player.enqueue('append', ['a']);
    await vi.waitFor(() => expect(counts.entries).toBe(1));
  });

  it('stores the position every 15 seconds while playing', async () => {
    const world = await playing();
    await lose(world);
    heard(world.audio, 10);
    await vi.advanceTimersByTimeAsync(15_000);
    heard(world.audio, 25);
    await flushPromises();
    // The app is killed: nothing is written on the way out.
    await cleanUp({ keep: true });

    const restarted = await playingWorld({ native: world.native, path: '/', down: true });
    await vi.waitFor(() => expect(restarted.audio.src).toBe(own('a')), { timeout: 10_000 });
    restarted.audio.loaded();

    expect(restarted.audio.currentTime).toBe(25);
  }, 20_000);
});

describe('a queue the server refuses for good', () => {
  it('gives its own queue up and follows that of the server', async () => {
    const world = await playing();
    await lose(world);
    await world.player.next();
    await vi.waitFor(() => expect(world.audio.src).toBe(own('b')));
    world.answers.takeover = () => json({ detail: 'too_many' }, 422);

    await regain(world);
    await vi.waitFor(() => expect(world.player.local).toBeNull());
    await vi.advanceTimersByTimeAsync(60_000);

    expect(world.sent(TAKEOVER)).toHaveLength(1);
    // The server's queue is shown, and a later start sends nothing again.
    expect(world.player.current?.id).toBe('a');
    await connect(world.net);
    await world.serve(stateRow('3'));
    await vi.waitFor(() => expect(world.player.current?.id).toBe('c'));
  });
});
