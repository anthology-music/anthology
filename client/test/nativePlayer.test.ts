/**
 * The store with a native player (change android-app, decision 5): the prepared entry, changes
 * of track it makes by itself, its reasons and failures, and a new start of the interface.
 */
import { flushPromises } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { AudioSnapshot } from '@/features/playback/audio';
import { setAudioFactory } from '@/features/playback/audio';
import { GIVE_UP_MS, RETRY_MS } from '@/features/playback/nativePlayer';
import { REPORT_MS } from '@/features/playback/store';
import { setPlatform, webPlatform } from '@/platform/platform';

import { FakeNativeAudio } from './fakeNativeAudio';
import { fakeQueue, type PlayerWorld, playerWorld, type WorldOptions } from './playerWorld';

afterEach(() => {
  vi.useRealTimers();
  setAudioFactory(() => new Audio());
});

const file = (entry: string) => `/api/v1/media/originals/file-${entry}?`;
const prepared = (audio: FakeNativeAudio) => audio.prepared?.entry ?? null;

async function world(options: WorldOptions = {}) {
  const audio = new FakeNativeAudio();
  return { audio, ...(await playerWorld(audio, options)) };
}

type World = PlayerWorld & { audio: FakeNativeAudio };

/** Entry 1 plays, entry 2 is prepared. */
async function playing(options: WorldOptions = {}): Promise<World> {
  const w = await world(options);
  await w.serve({ playing: false });
  await vi.waitFor(() => expect(w.audio.src).toContain(file('1')));
  await w.player.play();
  w.audio.loaded();
  await vi.waitFor(() => expect(prepared(w.audio)).toBe('2'));
  return w;
}

/** The server's queue has moved: its row arrives, and the next entry is prepared. */
async function follow(w: World, entry: string, next: string): Promise<void> {
  await vi.waitFor(() => expect(w.queue.current).toBe(entry));
  await w.serve();
  await vi.waitFor(() => expect(prepared(w.audio)).toBe(next));
}

function fakeTimers(): void {
  vi.useFakeTimers({
    toFake: ['setTimeout', 'clearTimeout', 'setInterval', 'clearInterval', 'Date'],
  });
}

describe('loading and preparing', () => {
  it('describes a track before its source and prepares the next one behind it', async () => {
    const w = await playing();

    expect(w.audio.log).toEqual(['describe 1', `src ${w.audio.src}`]);
    expect(w.audio.owners.at(-1)).toEqual([location.origin, 'user-1']);
    expect(w.audio.described.get('1')).toEqual({
      title: 'Titel t-1',
      artist: 'Nordlicht',
      album: 'Polarnacht',
      durationMs: 240_000,
      coverUrl: null,
    });
    expect(w.audio.prepared).toEqual({
      entry: '2',
      url: expect.stringContaining(file('2')),
      track: expect.objectContaining({ title: 'Titel t-2' }),
    });
  });

  it.each([
    ['there is no next entry', { entries: ['1'] }],
    ['the next track has no playable format', { nextFormat: null }],
    ['the next entry has no address', { noUrl: '2' }],
    ['the server is older and names no next track', { older: true }],
  ])('prepares nothing while %s', async (_name, change) => {
    const w = await world({ queue: { ...fakeQueue(), ...change } });
    await w.serve();
    await vi.waitFor(() => expect(w.audio.src).toContain(file('1')));
    await flushPromises();

    expect(w.audio.prepared).toBeNull();
  });

  it('prepares nothing while the app plays its own queue', async () => {
    const w = await playing();
    const nothing = () => Promise.resolve(null);
    w.player.useOffline({
      fileUrl: nothing,
      stored: () => Promise.resolve(new Set<string>()),
      tracks: () => Promise.resolve([]),
      ask: (request) => request,
      connectionLost: () => Promise.resolve(true),
      reattach: () => undefined,
      save: () => undefined,
      counted: () => undefined,
    });

    w.player.detach(true);

    expect(w.audio.prepared).toBeNull();
    w.audio.currentTime = 10;
    w.audio.emit('timeupdate');
    await flushPromises();
    expect(w.audio.prepared).toBeNull();
    w.player.useOffline(null);
  });

  it('skips from the entry that ended with nothing prepared', async () => {
    const w = await world({ queue: { ...fakeQueue(), older: true } });
    await w.serve({ playing: false });
    await vi.waitFor(() => expect(w.audio.src).toContain(file('1')));
    await w.player.play();

    w.audio.currentTime = 240;
    w.audio.finish();

    await vi.waitFor(() =>
      expect(w.skips()).toEqual([
        { by: 1, playing: true, position_ms: 240_000, from_entry_id: '1' },
      ]),
    );
    expect(w.player.wanted).toBe(true);
  });

  it('prepares the next entry anew when the queue changes', async () => {
    const w = await playing();

    w.queue.entries = ['1', '4', '2', '3'];
    await w.serve();

    await vi.waitFor(() => expect(prepared(w.audio)).toBe('4'));
  });

  it('replaces a prepared address that expires before the current track ends', async () => {
    const w = await playing({ queue: { ...fakeQueue(), expiresInMs: 6 * 60_000 } });
    fakeTimers();
    const first = w.audio.prepared!.url;
    vi.advanceTimersByTime(3 * 60_000);
    w.audio.currentTime = 10;

    // Three minutes are left of the address and more of the track.
    w.audio.emit('timeupdate');

    await vi.waitFor(() => expect(w.audio.prepared!.url).not.toBe(first));
    expect(prepared(w.audio)).toBe('2');
  });

  it('asks for no address again and again if the clock of the device is wrong', async () => {
    const w = await playing({ queue: { ...fakeQueue(), expiresInMs: -3_600_000 } });
    const requests = w.sent('/api/v1/playback/urls').length;

    for (let second = 1; second <= 5; second += 1) {
      w.audio.currentTime = second;
      w.audio.emit('timeupdate');
      await flushPromises();
    }

    expect(w.sent('/api/v1/playback/urls')).toHaveLength(requests);
    expect(w.audio.paused).toBe(false);
    expect(w.player.problems.size).toBe(0);
  });

  it('reports at the position updates, as timers slow down on a hidden page', async () => {
    const w = await playing();
    fakeTimers();
    const before = w.reports().length;
    vi.setSystemTime(Date.now() + REPORT_MS);
    w.audio.currentTime = 20;

    w.audio.emit('timeupdate');

    await vi.waitFor(() => expect(w.reports()).toHaveLength(before + 1));
    expect(w.reports().at(-1)).toEqual({
      current_entry_id: '1',
      position_ms: 20_000,
      playing: true,
    });
  });

  it('offers no seeking while the player cannot', async () => {
    const w = await playing();
    const slider = () => w.find('player-seek');

    w.audio.seekable = false;
    w.audio.emit('seekablechange');
    await flushPromises();
    await w.player.seek(30_000);

    expect(slider().attributes('aria-disabled')).toBe('true');
    expect(w.audio.currentTime).toBe(0);
    w.audio.seekable = true;
    w.audio.emit('seekablechange');
    await flushPromises();
    await w.player.seek(30_000);
    expect(slider().attributes('aria-disabled')).not.toBe('true');
    expect(w.audio.currentTime).toBe(30);
  });
});

describe('a change of track the player made', () => {
  it('shows the next track and skips from the one that ended, at its end', async () => {
    const w = await playing();
    const release = w.hold();

    w.audio.advance(239_000);
    await flushPromises();

    expect(w.find('player-title').text()).toBe('Titel t-2');
    expect(w.skips()).toEqual([{ by: 1, playing: true, position_ms: 239_000, from_entry_id: '1' }]);
    release();
    await follow(w, '2', '3');
    expect(w.audio.acknowledged).toEqual([{ from: '1', to: '2', endPositionMs: 239_000 }]);
    expect(w.queue.plays).toEqual(['1']);
    // The player went on by itself: its source was not set.
    expect(w.audio.sources).toHaveLength(1);
  });

  it('ignores a late row of the entry that was left, also after the answer', async () => {
    const w = await playing();
    const release = w.hold();
    w.audio.advance();
    await w.serve({ current: '1', position: 100_000 });

    release();
    await flushPromises();
    await w.serve({ current: '1', position: 100_000 });

    expect(w.audio.sources).toHaveLength(1);
    expect(w.find('player-title').text()).toBe('Titel t-2');
    await follow(w, '2', '3');
    expect(w.audio.sources).toHaveLength(1);
  });

  it('sends a skip again after a lost answer, and the play counts once', async () => {
    const w = await playing();
    w.queue.lose = 1;

    w.audio.advance();
    await vi.waitFor(() => expect(w.skips()).toHaveLength(1));
    // Reports wait for the answer.
    const reports = w.reports().length;
    await w.player.seek(5_000);
    expect(w.reports()).toHaveLength(reports);
    await w.reconnect();

    await vi.waitFor(() => expect(w.audio.acknowledged).toHaveLength(1));
    expect(w.skips()).toHaveLength(2);
    expect(w.skips()[1]).toEqual(w.skips()[0]);
    expect(w.queue.current).toBe('2');
    expect(w.queue.plays).toEqual(['1']);
    await vi.waitFor(() => expect(w.reports().length).toBeGreaterThan(reports));
    expect(w.reports().at(-1)).toMatchObject({ current_entry_id: '2', position_ms: 5_000 });
  });

  it('moves on once more when "next" is pressed while the player advances', async () => {
    const w = await playing();
    const release = w.hold();

    w.audio.advance();
    const pressed = w.player.next();
    release();
    await pressed;

    expect(w.skips().map((skip) => skip.from_entry_id)).toEqual(['1', '2']);
    expect(w.queue.current).toBe('3');
    expect(w.queue.plays).toEqual(['1']);
    await w.serve();
    await vi.waitFor(() => expect(w.audio.src).toContain(file('3')));
  });

  it('counts both plays when the player goes on twice before the server answers', async () => {
    const w = await playing();
    const release = w.hold();
    w.audio.advance();
    // The row of the second entry is there before the answer: the third is prepared.
    await w.serve({ current: '2' });
    await vi.waitFor(() => expect(prepared(w.audio)).toBe('3'));
    w.audio.advance();

    release();

    await vi.waitFor(() => expect(w.audio.acknowledged).toHaveLength(2));
    expect(w.queue.current).toBe('3');
    expect(w.queue.plays).toEqual(['1', '2']);
    await follow(w, '3', '4');
  });

  it('waits with the end of a short next track for the change on its way', async () => {
    const w = await playing();
    const release = w.hold();
    w.audio.advance();

    w.audio.currentTime = 240;
    w.audio.finish();
    release();

    await vi.waitFor(() => expect(w.queue.current).toBe('3'));
    expect(w.skips().map((skip) => skip.from_entry_id)).toEqual(['1', '2']);
    expect(w.queue.plays).toEqual(['1', '2']);
  });

  it('loads what the server answers if the queue was changed meanwhile', async () => {
    const w = await playing();
    const release = w.hold();
    w.audio.advance();
    // Another entry was chosen.
    w.queue.current = '4';

    release();
    await vi.waitFor(() => expect(w.audio.acknowledged).toHaveLength(1));
    await w.serve();

    await vi.waitFor(() => expect(w.audio.src).toContain(file('4')));
    expect(w.audio.paused).toBe(false);
  });

  it('stops if the queue ended at the entry that was left', async () => {
    const w = await playing();
    const release = w.hold();
    w.audio.advance();
    // The next entry was removed meanwhile.
    w.queue.entries = ['1'];

    release();
    await vi.waitFor(() => expect(w.audio.acknowledged).toHaveLength(1));
    await w.serve();

    await vi.waitFor(() => expect(w.audio.src).toContain(file('1')));
    expect(w.audio.paused).toBe(true);
    expect(w.player.wanted).toBe(false);
  });

  it.each([
    ['an entry is chosen', (w: World) => w.player.playEntry('4')],
    ['a queue is started', (w: World) => w.player.playTracks(['t-4'])],
    ['a zone is chosen', (w: World) => w.player.selectOutput('z1')],
  ])('waits for the skip before %s', async (_name, act) => {
    const w = await playing();
    const release = w.hold();
    w.audio.advance();
    await flushPromises();
    const writes = () => w.calls.filter((call) => !call.path.endsWith('/urls')).length;
    const before = writes();

    const done = act(w);
    await flushPromises();
    expect(writes()).toBe(before);
    release();
    await done;

    expect(writes()).toBeGreaterThan(before);
  });

  it('gives a choice up that waited for ten minutes', async () => {
    const w = await playing();
    w.queue.down = true;
    fakeTimers();
    w.audio.advance();

    const done = w.player.playEntry('4');
    await vi.advanceTimersByTimeAsync(GIVE_UP_MS);
    await done;

    expect(w.reports().filter((report) => report.current_entry_id === '4')).toEqual([]);
  });
});

describe('"next" to the prepared entry', () => {
  it.each([
    ['the button', (w: World) => void w.player.next()],
    ['the system controls', (w: World) => w.audio.send('next')],
  ])('goes at once with %s, without a network, and counts once', async (_name, press) => {
    const w = await playing();
    w.queue.down = true;
    w.audio.currentTime = 200;

    press(w);

    expect(w.audio.asked).toEqual(['2']);
    expect(w.audio.src).toContain(file('2'));
    await flushPromises();
    expect(w.find('player-title').text()).toBe('Titel t-2');
    expect(w.audio.sources).toHaveLength(1);
    w.queue.down = false;
    await w.reconnect();
    await vi.waitFor(() => expect(w.audio.acknowledged).toHaveLength(1));
    expect(w.skips().at(-1)).toEqual({
      by: 1,
      playing: true,
      position_ms: 200_000,
      from_entry_id: '1',
    });
    expect(w.queue.current).toBe('2');
    expect(w.queue.plays).toEqual(['1']);
  });

  it('stays paused', async () => {
    const w = await playing();
    await w.player.pause();

    await w.player.next();

    await vi.waitFor(() => expect(w.queue.current).toBe('2'));
    expect(w.skips()).toEqual([expect.objectContaining({ playing: false, from_entry_id: '1' })]);
    expect(w.audio.paused).toBe(true);
    expect(w.player.wanted).toBe(false);
  });

  it('means the old entry if the player goes on by itself in the same moment', async () => {
    const w = await playing();
    w.audio.slow = true;

    await w.player.next();
    w.audio.advance();
    // The call arrives afterwards and is ignored.
    w.audio.arrive();

    await vi.waitFor(() => expect(w.audio.acknowledged).toHaveLength(1));
    await flushPromises();
    expect(w.skips().map((skip) => skip.from_entry_id)).toEqual(['1']);
    expect(w.queue.current).toBe('2');
  });

  it.each([
    ['before', true],
    ['after', false],
  ])('moves two entries when pressed twice, %s the player has answered', async (_name, slow) => {
    const w = await playing();
    w.audio.slow = slow;

    const first = w.player.next();
    const second = w.player.next();
    w.audio.arrive();
    await Promise.all([first, second]);

    await vi.waitFor(() => expect(w.queue.current).toBe('3'));
    expect(w.skips().map((skip) => skip.from_entry_id)).toEqual(['1', '2']);
    expect(w.audio.asked).toEqual(['2']);
  });

  it('goes on again while the change before is not acknowledged', async () => {
    const w = await playing();
    const release = w.hold();
    await w.player.next();
    await w.serve({ current: '2' });
    await vi.waitFor(() => expect(prepared(w.audio)).toBe('3'));

    await w.player.next();

    expect(w.audio.src).toContain(file('3'));
    release();
    await vi.waitFor(() => expect(w.audio.acknowledged).toHaveLength(2));
    expect(w.queue.current).toBe('3');
    expect(w.skips().map((skip) => skip.from_entry_id)).toEqual(['1', '2']);
  });

  it('does not go on while a "previous" is on its way', async () => {
    const w = await playing();
    const release = w.hold();
    const back = w.player.previous();

    const forth = w.player.next();
    expect(w.audio.asked).toEqual([]);
    release();
    await Promise.all([back, forth]);
  });

  it('skips as before while nothing is prepared', async () => {
    const w = await world({ queue: { ...fakeQueue(), older: true } });
    await w.serve({ playing: false });
    await vi.waitFor(() => expect(w.audio.src).toContain(file('1')));

    await w.player.next();

    expect(w.audio.asked).toEqual([]);
    expect(w.skips()).toEqual([expect.objectContaining({ from_entry_id: '1' })]);
  });
});

describe('commands of the system', () => {
  it('carries out "next" and "previous"', async () => {
    const w = await playing();

    w.audio.send('next');
    await follow(w, '2', '3');
    await vi.waitFor(() => expect(w.audio.src).toContain(file('2')));
    w.audio.currentTime = 1;
    w.audio.send('previous');

    await vi.waitFor(() => expect(w.queue.current).toBe('1'));
    expect(w.skips().map((skip) => [skip.by, skip.from_entry_id])).toEqual([
      [1, '1'],
      [-1, '2'],
    ]);
  });

  it('starts the track again with "previous" after three seconds', async () => {
    const w = await playing();
    w.audio.currentTime = 30;

    w.audio.send('previous');
    await flushPromises();

    expect(w.audio.currentTime).toBe(0);
    expect(w.skips()).toEqual([]);
  });

  it('drops a waiting command whose entry has been left', async () => {
    const w = await playing();
    const release = w.hold();
    w.audio.advance();
    // Nothing is prepared yet: the command waits for the skip.
    w.audio.send('next');
    await w.serve({ current: '4' });
    await vi.waitFor(() => expect(w.audio.src).toContain(file('4')));

    release();

    await vi.waitFor(() => expect(w.audio.acknowledged).toHaveLength(1));
    await flushPromises();
    expect(w.skips().map((skip) => skip.from_entry_id)).toEqual(['1']);
  });

  it('does nothing with a command the player withdrew', async () => {
    const w = await playing();

    w.audio.emit('command');
    await flushPromises();

    expect(w.skips()).toEqual([]);
  });
});

describe('pauses and starts', () => {
  it.each(['user', 'unplugged', 'focus_lost'] as const)(
    'takes a pause with "%s" as the end of the wish for sound, and reports it',
    async (reason) => {
      const w = await playing();
      w.audio.currentTime = 12;

      w.audio.pausedBy(reason);
      await flushPromises();

      expect(w.player.playing).toBe(false);
      expect(w.player.wanted).toBe(false);
      expect(w.reports().at(-1)).toEqual({
        current_entry_id: '1',
        position_ms: 12_000,
        playing: false,
      });
    },
  );

  it('keeps the wish for sound through an interruption', async () => {
    const w = await playing();

    w.audio.pausedBy('interrupted');
    await flushPromises();

    expect(w.player.playing).toBe(false);
    expect(w.player.wanted).toBe(true);
    void w.audio.play();
    expect(w.player.playing).toBe(true);
    expect(w.player.wanted).toBe(true);
  });

  it('wants sound again when the system controls start it', async () => {
    const w = await playing();
    w.audio.pausedBy('user');
    await flushPromises();

    w.audio.userPlay();
    await flushPromises();

    expect(w.player.wanted).toBe(true);
    expect(w.reports().at(-1)).toMatchObject({ playing: true });
  });

  it('loads the entry anew when the controls start what was given up', async () => {
    const w = await playing();
    w.queue.down = true;
    fakeTimers();
    w.audio.currentTime = 240;
    w.audio.finish();
    await vi.advanceTimersByTimeAsync(GIVE_UP_MS);
    expect(w.player.wanted).toBe(false);
    w.queue.down = false;

    w.audio.userPlay();

    await vi.waitFor(() => expect(w.audio.sources).toHaveLength(2));
    expect(w.player.wanted).toBe(true);
  });

  it('goes back with "previous" to the entry it had gone on from', async () => {
    const w = await playing();
    w.audio.advance();
    await follow(w, '2', '3');

    await w.player.previous();
    await w.serve();

    await vi.waitFor(() => expect(w.audio.src).toContain(file('1')));
  });

  it('leaves the wish as it is at a pause and a start without a reason', async () => {
    const w = await playing();

    w.audio.pause();
    expect(w.player.wanted).toBe(true);
    await w.player.pause();
    void w.audio.play();

    expect(w.player.wanted).toBe(false);
  });
});

describe('failures', () => {
  it('keeps entry, position and source while the player tries the network again', async () => {
    const w = await playing();
    fakeTimers();
    w.audio.currentTime = 30;
    w.audio.emit('timeupdate');

    w.audio.emit('waiting');
    w.audio.fail('network');
    await vi.advanceTimersByTimeAsync(60_000);

    expect(w.audio.sources).toHaveLength(1);
    expect(w.skips()).toEqual([]);
    expect(w.player.problems.size).toBe(0);
    expect(w.player.wanted).toBe(true);
    expect(w.player.positionMs).toBe(30_000);

    // Ten silent minutes: the player pauses.
    w.audio.pausedBy('user');
    await flushPromises();
    expect(w.player.wanted).toBe(false);
    expect(w.player.positionMs).toBe(30_000);
    expect(w.audio.sources).toHaveLength(1);
  });

  it('renews a refused address once and goes on at the same position', async () => {
    const w = await playing();
    w.audio.currentTime = 30;
    const first = w.audio.src;

    w.audio.fail('expired');
    await vi.waitFor(() => expect(w.audio.sources).toHaveLength(2));
    w.audio.loaded();

    expect(w.audio.src).not.toBe(first);
    expect(w.audio.src).toContain(file('1'));
    expect(w.audio.currentTime).toBe(30);
    expect(w.audio.paused).toBe(false);
    expect(w.player.problems.size).toBe(0);

    // A second refusal counts as a broken file.
    w.audio.fail('expired');
    await vi.waitFor(() => expect(w.skips()).toHaveLength(1));
    expect(w.player.problems.get('1')).toBe('missing');
  });

  it('marks a missing file and goes on', async () => {
    const w = await playing();

    w.audio.fail('source');

    await vi.waitFor(() => expect(w.skips()).toHaveLength(1));
    expect(w.skips()[0]).toMatchObject({ from_entry_id: '1' });
    expect(w.player.problems.get('1')).toBe('missing');
  });

  it('asks for the addresses again when the connection is back', async () => {
    const w = await world();
    w.queue.noAddresses = true;
    await w.serve();
    await vi.waitFor(() => expect(w.sent('/api/v1/playback/urls')).toHaveLength(1));
    await w.player.play();
    w.queue.noAddresses = false;

    await w.reconnect();

    await vi.waitFor(() => expect(w.audio.src).toContain(file('1')));
    expect(w.audio.paused).toBe(false);
    expect(w.player.problems.size).toBe(0);
  });

  it('starts no music by itself after ten minutes without an answer', async () => {
    const w = await world();
    w.queue.noAddresses = true;
    fakeTimers();
    await w.serve({ position: 50_000 });
    await w.player.play();
    await vi.advanceTimersByTimeAsync(GIVE_UP_MS);
    expect(w.player.wanted).toBe(false);

    w.queue.noAddresses = false;
    await vi.advanceTimersByTimeAsync(RETRY_MS);

    await vi.waitFor(() => expect(w.audio.src).toContain(file('1')));
    w.audio.loaded();
    expect(w.audio.plays).toBe(0);
    expect(w.audio.currentTime).toBe(50);
  });

  it('repeats a skip after ten minutes without asking for music', async () => {
    const plain = await world({ queue: { ...fakeQueue(), older: true } });
    await plain.serve({ playing: false });
    await vi.waitFor(() => expect(plain.audio.src).toContain(file('1')));
    await plain.player.play();
    plain.queue.down = true;
    fakeTimers();

    plain.audio.currentTime = 240;
    plain.audio.finish();
    await vi.advanceTimersByTimeAsync(GIVE_UP_MS);
    expect(plain.player.wanted).toBe(false);
    plain.queue.down = false;
    await vi.advanceTimersByTimeAsync(60_000);

    await vi.waitFor(() => expect(plain.queue.current).toBe('2'));
    expect(plain.skips().at(-1)).toMatchObject({ from_entry_id: '1', playing: false });
    expect(plain.queue.plays).toEqual(['1']);
    await plain.serve();
    await vi.waitFor(() => expect(plain.audio.src).toContain(file('2')));
    expect(plain.audio.paused).toBe(true);
  });
});

describe('a zone, signing out and another server', () => {
  it('reports its position and ends playback when a zone is chosen', async () => {
    const w = await playing();
    w.audio.currentTime = 70;

    await w.player.selectOutput('z1');
    await w.serve({ zone: 'z1', position: 70_000 });

    const paths = w.calls.filter((call) => call.method === 'PUT').map((call) => call.path);
    expect(paths.slice(-2)).toEqual(['/api/v1/playback/state', '/api/v1/playback/output']);
    expect(w.reports().at(-1)).toMatchObject({ position_ms: 70_000 });
    expect(w.audio.cleared).toBe(1);
    expect(w.audio.src).toBe('');
    // The zone's queue plays on: nothing here is touched again.
    await w.serve({ zone: 'z1', current: '2' });
    expect(w.audio.cleared).toBe(1);
    expect(w.audio.prepared).toBeNull();

    // Back on the phone, paused.
    await w.serve({ position: 90_000 });
    await vi.waitFor(() => expect(w.audio.src).toContain(file('1')));
    expect(w.audio.paused).toBe(true);
  });

  it('ends playback when the user signs out', async () => {
    const w = await playing();

    await w.session.logout();
    await flushPromises();

    expect(w.audio.cleared).toBeGreaterThan(0);
    expect(w.audio.src).toBe('');
    expect(w.player.wanted).toBe(false);
  });

  it('ends playback when the server is changed, after it told the position', async () => {
    const w = await playing();
    w.audio.currentTime = 44;

    await w.player.release();

    expect(w.reports().at(-1)).toMatchObject({ position_ms: 44_000 });
    expect(w.audio.cleared).toBe(1);
  });
});

describe('an interface that starts anew', () => {
  const held = (change: Partial<AudioSnapshot> = {}): AudioSnapshot => ({
    server: location.origin,
    account: 'user-1',
    item: {
      entry: '2',
      url: 'http://anthology.test/held',
      track: {
        title: 'Titel t-2',
        artist: 'Nordlicht',
        album: 'Polarnacht',
        durationMs: 240_000,
        coverUrl: null,
      },
    },
    positionMs: 33_000,
    wanted: true,
    advances: [{ from: '1', to: '2', endPositionMs: 239_000 }],
    ...change,
  });

  async function restarted(snapshot: AudioSnapshot, options: WorldOptions = {}) {
    const audio = new FakeNativeAudio();
    audio.held = snapshot;
    return { audio, ...(await playerWorld(audio, options)) };
  }

  it('takes over what plays and sends the change the server does not know', async () => {
    const w = await restarted(held());

    // The server still names the entry that was left.
    await w.serve({ current: '1' });

    await vi.waitFor(() => expect(w.audio.acknowledged).toHaveLength(1));
    expect(w.skips()).toEqual([{ by: 1, playing: true, position_ms: 239_000, from_entry_id: '1' }]);
    expect(w.queue.plays).toEqual(['1']);
    await w.serve();
    await vi.waitFor(() => expect(prepared(w.audio)).toBe('3'));
    expect(w.audio.sources).toEqual([]);
    expect(w.audio.paused).toBe(false);
    expect(w.player.wanted).toBe(true);
    expect(w.player.positionMs).toBe(33_000);
    expect(w.find('player-title').text()).toBe('Titel t-2');
  });

  it('marks nothing if the address it took over is refused before its row is there', async () => {
    const w = await restarted(held());
    const release = w.hold();
    await w.serve({ current: '1' });

    w.audio.fail('expired');
    await flushPromises();
    expect(w.player.problems.size).toBe(0);
    release();
    await vi.waitFor(() => expect(w.queue.current).toBe('2'));
    await w.serve();

    await vi.waitFor(() => expect(w.audio.src).toContain(file('2')));
    w.audio.loaded();
    expect(w.audio.currentTime).toBe(33);
    expect(w.audio.paused).toBe(false);
  });

  it('shows what the player holds paused, without loading it again', async () => {
    const queue = { ...fakeQueue(), current: '2' };
    const w = await restarted(held({ wanted: false, advances: [] }), { queue });

    await w.serve({ playing: false });
    await flushPromises();

    expect(w.audio.sources).toEqual([]);
    expect(w.player.wanted).toBe(false);
    expect(w.player.playing).toBe(false);
    expect(w.player.positionMs).toBe(33_000);
  });

  it('sends the changes also if nothing is wanted, and shows the held entry paused', async () => {
    const w = await restarted(held({ wanted: false }));

    await w.serve({ current: '1', playing: false });
    await vi.waitFor(() => expect(w.audio.acknowledged).toHaveLength(1));
    await w.serve();

    expect(w.skips()).toEqual([
      { by: 1, playing: false, position_ms: 239_000, from_entry_id: '1' },
    ]);
    expect(w.queue.plays).toEqual(['1']);
    expect(w.audio.sources).toEqual([]);
    expect(w.audio.paused).toBe(true);
    expect(w.player.wanted).toBe(false);
    expect(w.find('player-title').text()).toBe('Titel t-2');
  });

  it.each([
    ['another account', { account: 'user-2' }],
    ['another server', { server: 'https://other.example.org' }],
  ])('silences a player that plays for %s', async (_name, change) => {
    const w = await restarted(held(change));

    await w.serve();

    await vi.waitFor(() => expect(w.audio.src).toContain(file('1')));
    expect(w.audio.cleared).toBe(1);
    expect(w.skips()).toEqual([]);
    expect(w.audio.paused).toBe(true);
  });

  it('compares with the server the app belongs to', async () => {
    setPlatform({ ...webPlatform, serverBase: () => 'https://music.example.org' });
    const w = await restarted(held({ server: 'https://music.example.org', advances: [] }));

    await w.serve({ current: '2' });

    expect(w.audio.cleared).toBe(0);
    expect(w.player.wanted).toBe(true);
  });

  it('leaves the music alone while the server cannot be reached', async () => {
    const w = await restarted(held(), { unreachable: true });
    await flushPromises();

    expect(w.audio.cleared).toBe(0);
    expect(w.audio.sources).toEqual([]);
    expect(w.skips()).toEqual([]);
  });
});
