/**
 * The interface as remote control of the app's own player (change android-app, decision 5;
 * features/playback/remoteControl.ts).
 */
import { flushPromises } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { setAudioFactory } from '@/features/playback/audio';
import { REPORT_MS } from '@/features/playback/store';
import { type PlayerSnapshot, setPlatform, webPlatform } from '@/platform/platform';

import { FakeAudio } from './fakeAudio';
import { entry, FakePlayer, holding, nothing } from './fakePlayer';
import { json } from './fakeServer';
import { fakeQueue, type PlayerWorld, playerWorld, type WorldOptions } from './playerWorld';

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  setPlatform(webPlatform);
  setAudioFactory(() => new Audio());
});

type World = PlayerWorld & { app: FakePlayer; audio: FakeAudio };

async function world(
  snapshot: PlayerSnapshot = nothing(),
  options: WorldOptions = {},
): Promise<World> {
  const app = new FakePlayer();
  app.state = snapshot;
  setPlatform({ ...webPlatform, player: app });
  const audio = new FakeAudio();
  const found = await playerWorld(audio, {
    ...options,
    routes: {
      'POST /api/v1/playback/player-ticket': () => json({ ticket: 'ticket-1' }),
      'DELETE /api/v1/playback/queue/entries/3': () => new Response(null, { status: 204 }),
      ...options.routes,
    },
  });
  return { app, audio, ...found };
}

/** The player holds entry 1, and the row says the same. */
async function playing(change: Partial<PlayerSnapshot> = {}): Promise<World> {
  const w = await world(holding(change));
  await w.serve();
  w.app.log.length = 0;
  return w;
}

/** What the interface has asked the server to do, apart from the renewal of the session. */
const changes = (w: World) =>
  w.server.calls.filter((call) => !call.startsWith('GET ') && !call.endsWith('/auth/refresh'));

describe('the access of the player', () => {
  it('is brought at the start of the interface', async () => {
    const w = await world();

    await vi.waitFor(() => expect(w.app.starts).toEqual([[location.origin, 'user-1', 'ticket-1']]));
    expect(w.app.log).toEqual([]);
  });

  it('is brought again when the player has lost it or it was refused', async () => {
    const w = await playing();
    expect(w.app.starts).toHaveLength(1);

    w.app.change({ ticket: false, wanted: false });

    await vi.waitFor(() => expect(w.app.starts).toHaveLength(2));
    // A new ticket does not start the music.
    expect(w.app.log).toEqual([]);
  });
});

describe('a player that holds nothing', () => {
  it('shows the queue of the server paused and loads nothing', async () => {
    const w = await world();

    await w.serve({ position: 90_000 });

    expect(w.find('player-title').text()).toBe('Titel t-1');
    expect(w.player.playing).toBe(false);
    expect(w.player.wanted).toBe(false);
    expect(w.player.positionMs).toBe(90_000);
    expect(w.player.loaded).toBe('1');
    expect(w.app.log).toEqual([]);
    expect(w.audio.src).toBe('');
    expect(changes(w)).toEqual(['POST /api/v1/playback/player-ticket']);
  });

  it.each([
    ['play', (w: World) => w.player.play(), ['sync true']],
    ['next', (w: World) => w.player.next(), ['sync false', 'next']],
    ['previous', (w: World) => w.player.previous(), ['sync false', 'previous']],
    ['seek', (w: World) => w.player.seek(30_000), ['sync false', 'seek 30000']],
    ['pause', (w: World) => w.player.pause(), ['pause']],
  ])('is told what to do for "%s"', async (_name, act, told) => {
    const w = await world();
    await w.serve({ playing: false });

    await act(w);

    expect(w.app.log).toEqual(told);
  });
});

describe('while the player holds an entry', () => {
  it('shows what the player says', async () => {
    const w = await playing({ positionMs: 61_000, missing: ['3'] });

    expect(w.find('player-title').text()).toBe('Titel t-1');
    expect(w.player.playing).toBe(true);
    expect(w.player.positionMs).toBe(61_000);
    expect(w.player.durationMs).toBe(240_000);
    expect(w.player.problems.get('3')).toBe('missing');

    // The player has gone on; the row is not there yet.
    w.app.change({ entry: entry('2'), nextId: '3', positionMs: 0, wanted: false, missing: [] });
    await flushPromises();

    expect(w.find('player-title').text()).toBe('Held 2');
    expect(w.player.loaded).toBe('2');
    expect(w.player.playing).toBe(false);
    expect(w.player.problems.size).toBe(0);
  });

  it('passes the controls to the player', async () => {
    const w = await playing();

    await w.player.toggle();
    w.app.change({ wanted: false });
    await w.player.toggle();
    await w.player.next();
    await w.player.previous();
    await w.player.seek(12_000);

    expect(w.app.log).toEqual(['pause', 'play', 'next', 'previous', 'seek 12000']);
    expect(changes(w)).toEqual(['POST /api/v1/playback/player-ticket']);
  });

  it('does not wait for the server to pause', async () => {
    const w = await world(holding(), {
      routes: {
        'POST /api/v1/playback/player-ticket': () => new Promise<Response>(() => undefined),
      },
    });
    await w.serve();

    await w.player.pause();

    expect(w.app.log).toEqual(['pause']);
  });

  it('offers no seeking where the player cannot', async () => {
    const w = await playing({ seekable: false });

    await w.player.seek(12_000);

    expect(w.player.seekable).toBe(false);
    expect(w.app.log).toEqual([]);
  });

  it('reports nothing, skips nothing and asks for no address', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] });
    const w = await playing();

    await vi.advanceTimersByTimeAsync(2 * REPORT_MS);
    w.app.change({ positionMs: 239_000 });
    w.audio.emit('ended');
    await flushPromises();

    expect(changes(w)).toEqual(['POST /api/v1/playback/player-ticket']);
    expect(w.audio.src).toBe('');
  });

  it('tells the player once to ask when a row names another entry, and loads none', async () => {
    const w = await playing();

    // Another client has moved the queue on; its row comes again and again.
    await w.serve({ current: '3' });
    await w.serve({ current: '3', position: 10_000 });
    await w.serve({ current: '3', position: 20_000 });

    expect(w.app.log).toEqual(['sync false']);
    expect(w.player.loaded).toBe('1');
    expect(changes(w)).toEqual(['POST /api/v1/playback/player-ticket']);
  });

  it('tells the player when only the next entry is another one', async () => {
    const w = await playing();

    w.queue.entries = ['1', '4', '2', '3'];
    await w.serve();

    expect(w.app.log).toEqual(['sync false']);
  });

  it('says nothing for rows that name what the player holds', async () => {
    const w = await playing();

    await w.serve({ position: 30_000 });
    await w.serve({ position: 60_000 });

    expect(w.app.log).toEqual([]);
  });
});

describe('changes of the queue', () => {
  it.each([
    ['starting a queue', (w: World) => w.player.playTracks(['t-1']), 'POST /api/v1/playback/queue'],
    ['choosing an entry', (w: World) => w.player.playEntry('3'), 'PUT /api/v1/playback/state'],
  ])('holds the player around %s and then lets it take over', async (_name, act, request) => {
    const w = await playing();

    await act(w);

    expect(w.app.log).toEqual(['hold', 'sync true']);
    expect(changes(w).slice(1)).toEqual([request]);
  });

  it('releases the player if the server refuses the change', async () => {
    const w = await world(holding(), {
      routes: { 'POST /api/v1/playback/queue': () => json({ detail: 'no' }, 500) },
    });
    await w.serve();
    w.app.log.length = 0;

    await w.player.playTracks(['t-1']);

    expect(w.app.log).toEqual(['hold', 'release']);
  });

  it('changes nothing and says so if the player gets no answer', async () => {
    const w = await playing();
    w.app.unanswered = true;

    await w.player.playTracks(['t-1']);
    await w.player.playEntry('3');
    const chosen = await w.player.selectOutput('z1');
    await flushPromises();

    expect(chosen).toBe(false);
    expect(w.app.log).toEqual(['hold', 'hold', 'hold']);
    expect(changes(w)).toEqual(['POST /api/v1/playback/player-ticket']);
    expect(w.find('player-message').text()).toBe(
      'Der Server ist nicht erreichbar. Es wurde nichts geändert.',
    );
  });

  it('takes back what it said once a change gets through', async () => {
    const w = await playing();
    w.app.unanswered = true;
    await w.player.playEntry('3');
    w.app.unanswered = false;

    await w.player.playEntry('3');
    await flushPromises();

    expect(w.find('player-message').exists()).toBe(false);
  });

  it.each([
    ['removing', (w: World) => w.player.removeEntry('3')],
    ['adding', (w: World) => w.player.enqueue('append', ['t-9'])],
  ])('tells the player after %s entries, without holding it', async (_name, act) => {
    const w = await playing();

    await act(w);

    expect(w.app.log).toEqual(['sync false']);
  });
});

describe('a zone', () => {
  // @scenario client-apps > Playback in the background > Zone controlled from the phone
  it('ends what the player does when it is chosen', async () => {
    const w = await playing();

    await w.player.selectOutput('z1');
    await w.serve({ zone: 'z1', position: 70_000 });
    await w.serve({ zone: 'z1', current: '2' });

    expect(w.app.log).toEqual(['hold', 'clear']);
    expect(w.player.outputZone).toBe('z1');
    expect(w.find('player-title').text()).toBe('Titel t-2');
    expect(w.player.playing).toBe(true);
    // Its commands go to the server, as in every client.
    await w.player.next();
    await w.player.playTracks(['t-1']);
    expect(w.app.log).toEqual(['hold', 'clear']);
    expect(w.skips()).toHaveLength(1);
    expect(w.audio.src).toBe('');
    // Leaving the app stops nothing: the zone plays on.
    const before = changes(w).length;
    await w.player.leave();
    expect(changes(w)).toHaveLength(before);
    expect(w.app.log).toEqual(['hold', 'clear']);
  });

  it('has the player ask the server when the row names one, which then ends it', async () => {
    const w = await playing();

    await w.serve({ zone: 'z1' });
    await w.serve({ zone: 'z1', position: 5_000 });

    // Not `clear`: the player may have something of its own that the server does not know.
    expect(w.app.log).toEqual(['sync false']);
  });

  it('shows the queue paused back on this device', async () => {
    const w = await world();
    await w.serve({ zone: 'z1' });

    await w.player.selectOutput(null);
    await w.serve({ position: 90_000, playing: false });

    expect(w.app.log).toEqual(['hold', 'release']);
    expect(w.player.playing).toBe(false);
    expect(w.player.positionMs).toBe(90_000);
  });
});

describe('signing out, another account and another server', () => {
  it('lets the player report and empties it before the sign-out', async () => {
    const w = await playing();

    await w.player.signingOut();
    await w.session.logout();
    await flushPromises();

    expect(w.app.log).toEqual(['hold', 'clear']);
    // No new access for the account that leaves.
    expect(w.app.starts).toHaveLength(1);
    expect(w.app.state.entry).toBeNull();
  });

  it('empties a player when the server has ended the sign-in', async () => {
    const w = await playing();

    await w.session.clear();
    await flushPromises();

    expect(w.app.log).toEqual(['clear']);
  });

  it('empties it when the app leaves its server', async () => {
    const w = await playing();

    await w.player.release();

    expect(w.app.log).toEqual(['hold', 'clear']);
  });
});

describe('an interface that starts anew', () => {
  it('takes over what plays and only brings a new access', async () => {
    const w = await world(holding({ entry: entry('2'), nextId: '3', positionMs: 33_000 }), {
      queue: { ...fakeQueue(), current: '2' },
    });

    await w.serve();

    expect(w.app.log).toEqual([]);
    expect(w.app.starts).toHaveLength(1);
    expect(w.find('player-title').text()).toBe('Titel t-2');
    expect(w.player.wanted).toBe(true);
    expect(w.player.positionMs).toBe(33_000);
  });

  it.each([
    ['another account', { account: 'user-2' }],
    ['another server', { server: 'https://other.example.org' }],
  ])('empties a player that plays for %s', async (_name, change) => {
    const w = await world(holding(change));

    await w.serve();

    await vi.waitFor(() => expect(w.app.log).toEqual(['clear']));
    expect(w.app.starts.at(-1)).toEqual([location.origin, 'user-1', 'ticket-1']);
  });

  it('leaves the music alone while the server cannot be reached', async () => {
    const w = await world(holding(), { unreachable: true });
    await flushPromises();

    expect(w.app.log).toEqual([]);
    expect(w.app.starts).toEqual([]);
  });

  it('reads the player first when the app is visible again', async () => {
    const w = await playing();
    let visibility: DocumentVisibilityState = 'hidden';
    vi.spyOn(document, 'visibilityState', 'get').mockImplementation(() => visibility);

    // Meanwhile the player went on; the app heard nothing.
    w.app.state = holding({ entry: entry('2'), nextId: '3', positionMs: 5_000 });
    visibility = 'visible';
    document.dispatchEvent(new Event('visibilitychange'));
    await flushPromises();

    expect(w.player.loaded).toBe('2');
    expect(w.player.positionMs).toBe(5_000);
    // The row of before the app was hidden is behind: asked once, nothing is loaded.
    expect(w.app.log).toEqual(['sync false']);
  });
});
