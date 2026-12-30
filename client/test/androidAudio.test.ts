/** The interface's side of the Android app's native player (platform/androidAudio.ts). */
import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { TrackDescription } from '@/features/playback/audio';
import { AndroidAudio, type HeldState, type PlayerEvent } from '@/platform/androidAudio';

const TRACK: TrackDescription = {
  title: 'Title',
  artist: 'Artist',
  album: 'Album',
  durationMs: 200_000,
  coverUrl: null,
};

interface Load {
  item: { entry: string; url: string };
  generation: number;
  positionMs: number;
  play: boolean;
}

function fakeBridge() {
  let listener: (event: PlayerEvent) => void = () => undefined;
  const calls: [string, unknown?][] = [];
  const call =
    (name: string) =>
    (options?: unknown): Promise<void> => {
      calls.push(options === undefined ? [name] : [name, options]);
      return Promise.resolve();
    };
  const bridge = {
    held: undefined as HeldState | undefined,
    calls,
    emit: (event: PlayerEvent) => listener(event),
    last: <T>(name: string) => calls.filter(([called]) => called === name).at(-1)?.[1] as T,
    count: (name: string) => calls.filter(([called]) => called === name).length,
    owner: call('owner'),
    load: call('load'),
    prepareNext: call('prepareNext'),
    goOn: call('goOn'),
    play: call('play'),
    pause: call('pause'),
    seek: call('seek'),
    setVolume: call('setVolume'),
    stop: call('stop'),
    clear: call('clear'),
    acknowledge: call('acknowledge'),
    commandTaken: call('commandTaken'),
    snapshot: () => Promise.resolve(bridge.held ? { snapshot: bridge.held } : {}),
    addListener: (_name: 'player', added: (event: PlayerEvent) => void) => {
      listener = added;
      return Promise.resolve();
    },
  };
  return bridge;
}

const EVENTS = [
  'loadedmetadata',
  'timeupdate',
  'durationchange',
  'play',
  'pause',
  'playing',
  'waiting',
  'ended',
  'error',
  'advanced',
  'command',
  'seekablechange',
];

let bridge: ReturnType<typeof fakeBridge>;
let audio: AndroidAudio;
let seen: string[];

const settle = () => vi.waitFor(() => undefined);

beforeEach(() => {
  bridge = fakeBridge();
  audio = new AndroidAudio(bridge, new Set(['flac', 'aac', 'wav']));
  seen = [];
  for (const type of EVENTS) {
    audio.addEventListener(type, () => {
      const reason = type === 'play' || type === 'pause' ? `:${audio.reason}` : '';
      seen.push(type + reason);
    });
  }
});

/** Entry `1` is loaded and plays; returns its generation. */
async function playing(): Promise<number> {
  audio.describe('1', TRACK);
  audio.src = 'https://music.example.org/1';
  await audio.play();
  await settle();
  seen.length = 0;
  return bridge.last<Load>('load').generation;
}

/** Prepare entry `2`; returns the generation the player was given for it. */
function prepare(url = 'https://music.example.org/2'): number {
  audio.prepareNext({ entry: '2', url, track: TRACK });
  return bridge.last<{ generation: number }>('prepareNext').generation;
}

const advanced = (generation: number, url = 'https://music.example.org/2'): PlayerEvent => ({
  type: 'advanced',
  generation,
  from: '1',
  to: '2',
  url,
  endPositionMs: 199_000,
});

describe('the player of the Android app', () => {
  it('loads once, at the position named at loadedmetadata', async () => {
    audio.addEventListener('loadedmetadata', () => (audio.currentTime = 30));
    audio.describe('1', TRACK);
    audio.src = 'https://music.example.org/1';
    await audio.play();
    await settle();

    expect(bridge.count('load')).toBe(1);
    expect(bridge.last('load')).toMatchObject({
      item: { entry: '1', url: 'https://music.example.org/1', track: TRACK },
      positionMs: 30_000,
      play: true,
    });
    expect(bridge.count('play') + bridge.count('seek')).toBe(0);
  });

  it('reports no pause for a new source', async () => {
    await playing();
    audio.describe('3', TRACK);
    audio.src = 'https://music.example.org/3';
    await settle();

    expect(audio.paused).toBe(true);
    expect(seen).toEqual(['loadedmetadata']);
  });

  it('gives each play and pause its reason, in their order', async () => {
    const generation = await playing();
    audio.pause();
    bridge.emit({ type: 'play', generation });
    bridge.emit({ type: 'pause', generation, reason: 'unplugged' });
    // The system's controls and the end of the ten minutes name none.
    bridge.emit({ type: 'play', generation });
    bridge.emit({ type: 'pause', generation });
    await settle();

    expect(seen).toEqual(['pause:null', 'play:user', 'pause:unplugged', 'play:user', 'pause:user']);
  });

  it('lists a change of track before the event, at the position of the new one', async () => {
    await playing();
    const next = prepare();
    let listed: unknown;
    audio.addEventListener('advanced', () => {
      listed = [[...audio.advances], audio.currentTime, audio.src];
    });
    bridge.emit(advanced(next));
    await settle();

    expect(listed).toEqual([
      [{ from: '1', to: '2', endPositionMs: 199_000 }],
      0,
      'https://music.example.org/2',
    ]);
    expect(seen).toEqual(['advanced']);
    audio.acknowledge(audio.advances[0]!);
    expect(audio.advances).toEqual([]);
  });

  it('follows a change to an address that was replaced on the way', async () => {
    await playing();
    const first = prepare();
    prepare('https://music.example.org/2-renewed');
    // The player had gone on to the first one before the renewal reached it.
    bridge.emit(advanced(first));
    bridge.emit({ type: 'state', generation: first, positionMs: 4_000, durationMs: 200_000 });

    expect(audio.src).toBe('https://music.example.org/2');
    expect(audio.currentTime).toBe(4);
  });

  it('keeps a new source when a change of the old one arrives late', async () => {
    await playing();
    const next = prepare();
    audio.describe('3', TRACK);
    audio.src = 'https://music.example.org/3';
    bridge.emit(advanced(next));
    await settle();

    expect(audio.src).toBe('https://music.example.org/3');
    // It still is a change the server has to hear of.
    expect(audio.advances).toHaveLength(1);
  });

  it('asks the player to go on to an entry', () => {
    audio.goOn('2');
    expect(bridge.last('goOn')).toEqual({ to: '2' });
  });

  it('drops events of an earlier load', async () => {
    const earlier = await playing();
    audio.describe('3', TRACK);
    audio.src = 'https://music.example.org/3';
    await settle();
    seen.length = 0;
    bridge.emit({ type: 'error', generation: earlier, failure: 'source' });
    bridge.emit({ type: 'ended', generation: earlier });

    expect(seen).toEqual([]);
  });

  it('pauses without a reason before it has ended', async () => {
    const generation = await playing();
    bridge.emit({ type: 'ended', generation, positionMs: 200_000 });
    await settle();

    expect(audio.paused).toBe(true);
    expect(seen).toContain('pause:null');
    expect(seen).toContain('ended');
  });

  it('says why it failed and whether it can seek', async () => {
    const generation = await playing();
    bridge.emit({ type: 'seekable', generation, seekable: false });
    bridge.emit({ type: 'error', generation, failure: 'expired' });

    expect(audio.seekable).toBe(false);
    expect(audio.failure).toBe('expired');
    expect(seen).toEqual(['seekablechange', 'error']);
    audio.src = 'https://music.example.org/1b';
    expect([audio.seekable, audio.failure]).toEqual([true, null]);
  });

  it('answers a command once, and not one that was withdrawn', async () => {
    const generation = await playing();
    bridge.emit({ type: 'command', generation, id: 1, action: 'next' });
    expect(audio.takeCommand()).toEqual({ id: 1, action: 'next' });
    expect(bridge.last('commandTaken')).toEqual({ id: 1 });
    expect(audio.takeCommand()).toBeNull();

    bridge.emit({ type: 'command', generation, id: 2, action: 'previous' });
    bridge.emit({ type: 'commandWithdrawn', generation, id: 2 });
    expect(audio.takeCommand()).toBeNull();
    expect(bridge.count('commandTaken')).toBe(1);
  });

  it('takes over what the player holds, without loading it again', async () => {
    bridge.held = {
      server: 'https://music.example.org',
      account: 'account',
      item: { entry: '2', url: 'https://music.example.org/2', track: TRACK },
      generation: 7,
      positionMs: 12_000,
      wanted: true,
      advances: [{ from: '1', to: '2', endPositionMs: 199_000 }],
      seekable: true,
      paused: false,
    };
    const snapshot = await audio.snapshot();

    expect(snapshot).toMatchObject({ item: { entry: '2' }, positionMs: 12_000, wanted: true });
    expect([audio.src, audio.currentTime, audio.paused]).toEqual([
      'https://music.example.org/2',
      12,
      false,
    ]);
    expect(audio.advances).toHaveLength(1);
    expect(bridge.count('load')).toBe(0);
    // Its events are heard again.
    bridge.emit({ type: 'state', generation: 7, positionMs: 13_000, durationMs: 200_000 });
    expect(audio.currentTime).toBe(13);
  });

  it('holds nothing after clear', async () => {
    await playing();
    audio.clear();

    expect([audio.src, audio.paused, audio.advances.length]).toEqual(['', true, 0]);
    expect(bridge.count('clear')).toBe(1);
  });

  it('plays what the device has decoders for', () => {
    expect(audio.canPlayType('audio/flac')).toBe('probably');
    expect(audio.canPlayType('audio/mp4; codecs="mp4a.40.2"')).toBe('probably');
    expect(audio.canPlayType('audio/wav')).toBe('probably');
    expect(audio.canPlayType('audio/mpeg')).toBe('');
    expect(audio.canPlayType('audio/aiff')).toBe('');
  });
});
