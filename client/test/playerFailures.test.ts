/**
 * The player of the web client and the desktop app when audio or requests fail (change
 * android-app, decision 5): a lost network marks nothing, an expired address is renewed, and a
 * skip is not repeated.
 */
import { flushPromises } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { setAudioFactory } from '@/features/playback/audio';

import { FakeAudio } from './fakeAudio';
import { fakeQueue, playerWorld, type WorldOptions } from './playerWorld';

afterEach(() => {
  vi.useRealTimers();
  setAudioFactory(() => new Audio());
});

/** The HTML element with its error. */
class BrowserAudio extends FakeAudio {
  error: { code: number } | null = null;

  fail(code: number): void {
    this.error = { code };
    this.emit('error');
  }
}

const NETWORK = 2;
const NOT_SUPPORTED = 4;
const file = (entry: string) => `/api/v1/media/originals/file-${entry}?`;

async function playing(options: WorldOptions = {}) {
  const audio = new BrowserAudio();
  const w = await playerWorld(audio, options);
  await w.serve({ playing: false });
  await vi.waitFor(() => expect(audio.src).toContain(file('1')));
  await w.player.play();
  audio.loaded();
  return { audio, ...w };
}

function later(ms: number): void {
  vi.useFakeTimers({ toFake: ['Date'] });
  vi.setSystemTime(Date.now() + ms);
}

describe('a lost network', () => {
  it.each([
    ['the element says so', NETWORK, false],
    ['the live connection is down', NOT_SUPPORTED, true],
  ])('marks nothing when %s, and goes on with "play"', async (_name, code, down) => {
    const w = await playing();
    w.audio.currentTime = 30;
    if (down) w.socket().serverClose(1006);
    const first = w.audio.src;

    w.audio.fail(code);
    w.audio.paused = true;
    await flushPromises();

    expect(w.player.problems.size).toBe(0);
    expect(w.skips()).toEqual([]);
    expect(w.player.wanted).toBe(false);
    expect(w.player.positionMs).toBe(30_000);
    expect(w.audio.src).toBe(first);
    await w.player.play();
    w.audio.loaded();
    expect(w.audio.src).not.toBe('');
    expect(w.audio.currentTime).toBe(30);
    expect(w.audio.paused).toBe(false);
  });

  it('marks nothing when the addresses get no answer', async () => {
    const audio = new BrowserAudio();
    const w = await playerWorld(audio, { queue: { ...fakeQueue(), noAddresses: true } });
    await w.serve({ position: 40_000 });
    await w.player.play();

    expect(w.player.problems.size).toBe(0);
    expect(w.skips()).toEqual([]);
    expect(w.reports().at(-1)).toMatchObject({ current_entry_id: '1', position_ms: 40_000 });
    w.queue.noAddresses = false;
    await w.player.play();
    await vi.waitFor(() => expect(audio.src).toContain(file('1')));
    audio.loaded();
    expect(audio.currentTime).toBe(40);
  });

  it('does not repeat a skip that got no answer', async () => {
    const w = await playing();
    w.queue.lose = 1;

    await w.player.next();
    await w.reconnect();

    expect(w.skips()).toHaveLength(1);
  });

  it('marks a file that cannot be played and goes on', async () => {
    const w = await playing();

    w.audio.fail(NOT_SUPPORTED);

    await vi.waitFor(() => expect(w.skips()).toHaveLength(1));
    expect(w.player.problems.get('1')).toBe('missing');
  });
});

describe('an expired address', () => {
  // @scenario playback > Playback on this device > Going on after a long pause
  it('is renewed before "play", and the track goes on where it was', async () => {
    const w = await playing();
    w.audio.currentTime = 50;
    await w.player.pause();
    const first = w.audio.src;
    later(2 * 3_600_000);

    await w.player.play();
    w.audio.loaded();

    expect(w.audio.src).toContain(file('1'));
    expect(w.audio.src).not.toBe(first);
    expect(w.audio.currentTime).toBe(50);
    expect(w.audio.paused).toBe(false);
    expect(w.player.problems.size).toBe(0);
    expect(w.skips()).toEqual([]);
  });

  it('is renewed once if the element fails with it', async () => {
    const w = await playing();
    w.audio.currentTime = 50;
    const first = w.audio.src;
    later(2 * 3_600_000);

    w.audio.fail(NOT_SUPPORTED);
    await vi.waitFor(() => expect(w.audio.src).not.toBe(first));
    w.audio.loaded();

    expect(w.audio.currentTime).toBe(50);
    expect(w.player.problems.size).toBe(0);
    w.audio.fail(NOT_SUPPORTED);
    await vi.waitFor(() => expect(w.skips()).toHaveLength(1));
    expect(w.player.problems.get('1')).toBe('missing');
  });

  it('does no harm if the clock of the device is wrong', async () => {
    const w = await playing({ queue: { ...fakeQueue(), expiresInMs: -3_600_000 } });
    w.audio.currentTime = 20;
    await w.player.pause();

    await w.player.play();
    w.audio.loaded();

    expect(w.audio.currentTime).toBe(20);
    expect(w.audio.paused).toBe(false);
    expect(w.player.problems.size).toBe(0);
  });
});

describe('skips', () => {
  it('moves two entries when "next" is pressed twice before the state answers', async () => {
    const w = await playing();

    await Promise.all([w.player.next(), w.player.next()]);

    expect(w.skips().map((skip) => skip.from_entry_id)).toEqual(['1', '2']);
    expect(w.queue.current).toBe('3');
    expect(w.queue.plays).toEqual([]);
  });

  it('skips nothing for a track that ends while "next" is on its way', async () => {
    const w = await playing();
    const release = w.hold();

    const pressed = w.player.next();
    w.audio.currentTime = 240;
    w.audio.emit('ended');
    release();
    await pressed;
    await flushPromises();

    expect(w.queue.current).toBe('2');
  });
});
