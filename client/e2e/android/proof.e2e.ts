/**
 * The proof of decision 5 of change android-app, on the installed proof build in an emulator:
 * the native player plays every format and transcode with seeking and resuming, and a queue of
 * the server goes on with the screen off, in forced idle mode, after the renderer was killed and
 * after a lost network. The interface's part is played by platform/androidProof.ts until the
 * store prepares the next entry (tasks 1.2 and 1.3).
 *
 * While a case runs with the screen off, nothing speaks to the web view: the test only watches
 * the server.
 */
import { setTimeout as sleep } from 'node:timers/promises';

import { afterAll, beforeAll, describe, expect, it } from 'vitest';

import {
  adb,
  appPid,
  grantLocalNetwork,
  Page,
  PACKAGE,
  rendererPids,
  shell,
  until,
} from './device';
import { examine } from './mp4';
import { ADMIN, APP_ADDRESS, Server, TRACKS } from './server';

const server = new Server();
let page: Page;
let ids: Record<string, string>;

const QUEUE = TRACKS.filter((track) => track.title.startsWith('Queue ')).map((t) => t.title);

interface Entry {
  at: number;
  event: string;
  hidden: boolean;
  [key: string]: unknown;
}

interface Player {
  position: number;
  duration: number | null;
  paused: boolean;
  seekable: boolean;
}

const player = () =>
  page.evaluate<Player>(
    `(() => { const a = anthologyProof.audio();
       return { position: a.currentTime, duration: a.duration || null, paused: a.paused,
                seekable: a.native.seekable }; })()`,
  );

const log = () => page.evaluate<Entry[]>('anthologyProof.log()');
const clearLog = () => page.evaluate('anthologyProof.clearLog()');
const open = (title: string, positionMs = 0) =>
  page.evaluate(`anthologyProof.open(${JSON.stringify(ids[title])}, ${positionMs})`);
const set = (expression: string) => page.evaluate(`void (anthologyProof.audio().${expression})`);

async function playsFrom(seconds: number, withinMs = 20_000): Promise<Player> {
  return until(
    `the position passes ${seconds} s`,
    async () => {
      const state = await player();
      return state.position > seconds && !state.paused ? state : undefined;
    },
    withinMs,
  );
}

const errors = async () => (await log()).filter((entry) => entry.event === 'error');

/**
 * Seek and resume in the track that is open. The end is the measure of the position: a player
 * that reads the wrong part of the file ends too early, too late or fails.
 */
async function seekAndResume(title: string, seconds: number): Promise<void> {
  await clearLog();
  await open(title);
  await playsFrom(2);
  expect((await player()).seekable).toBe(true);

  await set(`currentTime = ${seconds / 2}`);
  await sleep(4_000);
  const after = await player();
  expect(after.position).toBeGreaterThan(seconds / 2 + 2);
  expect(after.position).toBeLessThan(seconds / 2 + 8);

  await set('pause()');
  await sleep(1_000);
  const paused = (await player()).position;
  await sleep(2_000);
  expect((await player()).position).toBeCloseTo(paused, 0);
  await set('play()');
  await playsFrom(paused + 1);

  // Resuming as after a fresh start: loaded anew at a position.
  await open(title, (seconds / 4) * 1000);
  const resumed = await playsFrom(seconds / 4 + 2);
  expect(resumed.position).toBeLessThan(seconds / 4 + 8);

  const from = Date.now();
  await set(`currentTime = ${seconds - 10}`);
  await until(
    'the track ends',
    async () => ((await log()).some((e) => e.event === 'ended' && e.at > from) ? true : undefined),
    30_000,
  );
  const took = (Date.now() - from) / 1000;
  console.log(`${title}: 10 s before the end, it ended after ${took.toFixed(1)} s`);
  expect(took).toBeGreaterThan(7);
  expect(took).toBeLessThan(15);
  expect(await errors()).toEqual([]);
}

async function signIn(): Promise<void> {
  await page.type('input[autocomplete="url"]', APP_ADDRESS);
  await page.click('.server-form button[type="submit"]');
  await page.click('[data-testid="server-confirm"]');
  await sleep(1_000);
  page.close();
  page = await Page.attach();
  await page.type('input[autocomplete="username"]', ADMIN.username);
  await page.type('input[autocomplete="current-password"]', ADMIN.password);
  await page.click('button[type="submit"]');
  await until('signed in', async () =>
    (await page.evaluate<boolean>('anthologyProof.services().session.signedIn')) ? true : undefined,
  );
}

async function attach(): Promise<void> {
  page = await Page.attach();
}

const screenOff = () => shell('input keyevent KEYCODE_SLEEP');
const screenOn = () => {
  shell('input keyevent KEYCODE_WAKEUP');
  shell('wm dismiss-keyguard');
};
const airplane = (on: boolean) =>
  shell(`cmd connectivity airplane-mode ${on ? 'enable' : 'disable'}`);

const wakefulness = () => shell('dumpsys power | grep -m1 mWakefulness=');

/**
 * Play the queue of six and let `during` disturb it. Every track has to play, the server's queue
 * has to follow and every play has to be counted exactly once.
 */
async function queuePlays(during: () => Promise<void>): Promise<void> {
  const before = server.plays().length;
  await page.evaluate('anthologyProof.end()');
  await clearLog();
  await page.evaluate(`anthologyProof.begin(${JSON.stringify(QUEUE.map((t) => ids[t]))})`);
  await playsFrom(1);
  page.close();
  const started = Date.now();
  screenOff();
  await sleep(1_000);
  expect(wakefulness()).toContain('Asleep');

  await during();

  await until(
    'all six are counted',
    () => (server.plays().length - before >= QUEUE.length ? true : undefined),
    240_000,
  );
  console.log(`six tracks of 25 s counted after ${(Date.now() - started) / 1000} s`);
  // Nothing may follow: a skip that ran twice would show.
  await sleep(5_000);
  expect(server.plays().slice(before)).toEqual(QUEUE);
  expect(server.queueAt()).toBe(QUEUE.at(-1));

  screenOn();
  await attach();
  const entries = await log();
  for (const entry of entries) {
    console.log(
      `  +${((entry.at - started) / 1000).toFixed(1).padStart(6)} ${entry.hidden ? 'hidden ' : 'visible'} ${entry.event} ${JSON.stringify({ ...entry, at: undefined, hidden: undefined, event: undefined })}`,
    );
  }
}

describe('Android app', () => {
  beforeAll(async () => {
    await server.start();
    ids = server.tracks();
    airplane(false);
    screenOn();
    shell(`pm clear ${PACKAGE}`);
    grantLocalNetwork();
    shell('settings put system screen_off_timeout 1800000');
    shell(`am start -n ${PACKAGE}/.MainActivity`);
    await attach();
  });

  afterAll(async () => {
    airplane(false);
    shell('dumpsys deviceidle unforce');
    shell('dumpsys battery reset');
    screenOn();
    page?.close();
    await server.stop();
  });

  it('signs in over plain HTTP from the origin of the app', async () => {
    expect(await page.evaluate('location.origin')).toBe('http://anthology.localhost');
    await signIn();
  });

  it.each(['Long FLAC', 'Long MP3', 'Long M4A'])('seeks and resumes in %s', async (title) => {
    await seekAndResume(title, 120);
  });

  // @scenario playback > Playback on this device > Seeking in a transcode on Android
  it('seeks and resumes in a finished transcode', async () => {
    await page.evaluate(
      `anthologyProof.services().api.PUT('/api/v1/me/device-settings', { body: { audio_bitrate: '128' } }).then(() => true)`,
    );
    // The first time it is made; wait until it is finished and its tagged copy written.
    await open('Transcoded');
    await sleep(15_000);
    const source = await page.evaluate<string>('anthologyProof.audio().src');
    const served = await fetch(source.replace('10.0.2.2', '127.0.0.1'));
    const found = examine(Buffer.from(await served.arrayBuffer()));
    console.log(`served transcode: ${JSON.stringify(found)}`);
    // The tagger's copy, not the transcode as FFmpeg wrote it, which is smaller.
    expect(found.bytes).toBeGreaterThan(Math.min(...server.transcodes()));
    await seekAndResume('Transcoded', 120);
  });

  it('does not offer seeking while a transcode is written, and does afterwards', async () => {
    await clearLog();
    server.slowDown(true);
    try {
      await open('Growing');
      await playsFrom(2);
      expect((await player()).seekable).toBe(false);
      await set('currentTime = 90');
      await sleep(3_000);
      expect((await player()).position).toBeLessThan(20);
      // 180 s at six times real time.
      await until(
        'seeking is offered',
        async () => ((await player()).seekable ? true : undefined),
        60_000,
      );
      await set('currentTime = 90');
      await sleep(4_000);
      const after = await player();
      expect(after.position).toBeGreaterThan(92);
      expect(after.position).toBeLessThan(98);

      // Resuming in one that is still written: it waits and then starts there.
      const from = Date.now();
      await open('Long FLAC', 60_000);
      const resumed = await playsFrom(62, 60_000);
      console.log(`resumed at 60 s in a growing transcode after ${(Date.now() - from) / 1000} s`);
      expect(resumed.position).toBeLessThan(68);
      expect(await errors()).toEqual([]);
    } finally {
      server.slowDown(false);
      await page.evaluate(
        `anthologyProof.services().api.PUT('/api/v1/me/device-settings', { body: { audio_bitrate: 'original' } }).then(() => true)`,
      );
    }
  });

  it('plays the whole queue with the screen off', async () => {
    await queuePlays(async () => {});
  });

  it('plays the whole queue in forced idle mode', async () => {
    try {
      await queuePlays(async () => {
        shell('dumpsys battery unplug');
        shell('dumpsys deviceidle enable');
        shell('dumpsys deviceidle force-idle deep');
        expect(shell('dumpsys deviceidle get deep')).toBe('IDLE');
        // It stays there to the end of the queue.
        await sleep(100_000);
        expect(shell('dumpsys deviceidle get deep')).toBe('IDLE');
      });
    } finally {
      shell('dumpsys deviceidle unforce');
      shell('dumpsys battery reset');
    }
  });

  it('plays on when the renderer is killed, also at a change of track', async () => {
    adb('root');
    adb('wait-for-device');
    await attach();
    const app = appPid();
    await queuePlays(async () => {
      for (const seconds of [35, 38]) {
        // Once in the middle of the second track, once just before the change to the fourth.
        await sleep(seconds * 1000);
        const before = rendererPids();
        expect(before.length).toBeGreaterThan(0);
        shell(`kill -9 ${before.join(' ')}`);
        await until('a new renderer runs', () =>
          rendererPids().some((pid) => !before.includes(pid)) ? true : undefined,
        );
      }
    });
    expect(appPid()).toBe(app);
    const entries = await log();
    expect(entries.filter((entry) => entry.event === 'reloaded')).toHaveLength(2);
  });

  it('plays on through a lost network and follows when it returns', async () => {
    await queuePlays(async () => {
      await sleep(15_000);
      airplane(true);
      // Longer than a track: a change of track happens without the server.
      await sleep(45_000);
      airplane(false);
    });
  });

  it('waits where it is for the network and goes on there', async () => {
    await page.evaluate('anthologyProof.end()');
    await clearLog();
    await open('Noise 1');
    await playsFrom(3);
    airplane(true);
    await sleep(1_000);
    // Beyond what is buffered.
    await set('currentTime = 360');
    await sleep(30_000);
    const stalled = await player();
    expect(stalled.position).toBeCloseTo(360, -1);
    const failures = (await errors()).map((entry) => entry.failure);
    expect(failures).toEqual(['network']);
    airplane(false);
    const from = Date.now();
    await playsFrom(362, 60_000);
    console.log(`played again ${(Date.now() - from) / 1000} s after the network was back`);
    expect((await player()).position).toBeLessThan(380);
  });
});
