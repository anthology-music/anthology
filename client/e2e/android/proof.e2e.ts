/**
 * The proof of decision 5 of change android-app, on the installed proof build in an emulator:
 * the app's own player store with the native player plays every format and transcode with
 * seeking and resuming, and a queue goes on with the screen off, in forced idle mode, after the
 * renderer was killed and after a lost network, each play counted once.
 *
 * While the screen is off, nothing speaks to the web view: the test only watches the server and
 * the system's media session.
 */
import { setTimeout as sleep } from 'node:timers/promises';

import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest';

import {
  adb,
  appPid,
  grantLocalNetwork,
  mediaSession,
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
  paused: boolean;
  seekable: boolean;
}

/** The position and the pause of the audio, the seeking that the bar offers. */
const player = () =>
  page.evaluate<Player>(
    `(() => { const a = anthologyProof.audio();
       return { position: a.currentTime, paused: a.paused,
                seekable: anthologyProof.player().seekable }; })()`,
  );

const store = (call: string) => page.evaluate(`anthologyProof.player().${call}.then(() => true)`);
const log = () => page.evaluate<Entry[]>('anthologyProof.log()');
const clearLog = () => page.evaluate('anthologyProof.clearLog()');
/** Start a new queue and wait for its first entry, so that nothing is read from the one before. */
async function play(titles: string[]): Promise<void> {
  const loaded = () => page.evaluate<string | null>('anthologyProof.player().loaded');
  const before = await loaded();
  await store(`playTracks(${JSON.stringify(titles.map((t) => ids[t]))})`);
  await until('the new queue is loaded', async () =>
    (await loaded()) !== before ? true : undefined,
  );
}
const errors = async () => (await log()).filter((entry) => entry.event === 'error');

const bitrate = (value: string) =>
  page.evaluate(
    `anthologyProof.services().api.PUT('/api/v1/me/device-settings', { body: { audio_bitrate: '${value}' } }).then(() => true)`,
  );

/** What the store, the audio and the log hold, for a case that failed. */
async function dump(): Promise<void> {
  console.log(
    await page.evaluate<string>(
      `(() => { const p = anthologyProof.player(), a = anthologyProof.audio();
         return JSON.stringify({ loaded: p.loaded, current: p.state?.current_entry_id,
           title: p.current?.title, playing: p.playing, wanted: p.wanted, position: a.currentTime,
           paused: a.paused, src: a.src.slice(0, 80), live: anthologyProof.services().sync.connection.state,
           log: anthologyProof.log().slice(-12) }); })()`,
    ),
  );
}

async function playsFrom(seconds: number, withinMs = 30_000): Promise<Player> {
  return until(
    `the position passes ${seconds} s`,
    async () => {
      const state = await player();
      return state.position > seconds && !state.paused ? state : undefined;
    },
    withinMs,
  ).catch(async (error: unknown) => {
    await dump();
    throw error;
  });
}

async function attach(): Promise<void> {
  page?.close();
  page = await Page.attach();
  await until(
    'the proof hook is there',
    async () => (await page.evaluate<boolean>("'anthologyProof' in window")) || undefined,
  );
}

const signedIn = () =>
  page.evaluate<boolean>('anthologyProof.services().session.signedIn').catch(() => false);

async function signIn(): Promise<void> {
  if (await page.evaluate<boolean>(`!!document.querySelector('input[autocomplete="url"]')`)) {
    await page.type('input[autocomplete="url"]', APP_ADDRESS);
    await page.click('.server-form button[type="submit"]');
    await page.click('[data-testid="server-confirm"]');
    await sleep(1_000);
    await attach();
  }
  await page.type('input[autocomplete="username"]', ADMIN.username);
  await page.type('input[autocomplete="current-password"]', ADMIN.password);
  await page.click('button[type="submit"]');
  await until('signed in', async () => (await signedIn()) || undefined);
}

/**
 * End the app and start it: the player holds nothing, the queue is shown where the server has
 * it. The sign-in is kept in memory only until pull request 2.
 */
async function restartApp(): Promise<void> {
  page.close();
  shell(`am force-stop ${PACKAGE}`);
  shell(`am start -n ${PACKAGE}/.MainActivity`);
  await attach();
  await signIn();
}

const screenOff = () => shell('input keyevent KEYCODE_SLEEP');
const screenOn = () => {
  shell('input keyevent KEYCODE_WAKEUP');
  shell('wm dismiss-keyguard');
};
const airplane = (on: boolean) =>
  shell(`cmd connectivity airplane-mode ${on ? 'enable' : 'disable'}`);
const press = (key: 'next' | 'pause') => shell(`cmd media_session dispatch ${key}`);

async function sleeping(): Promise<void> {
  page.close();
  screenOff();
  await sleep(1_000);
  // The screen is off: asleep or, on newer systems, dozing.
  expect(shell('dumpsys power | grep -m1 mWakefulness=')).toMatch(/Asleep|Dozing/);
}

function report(entries: Entry[], since: number): void {
  for (const { at, hidden, event, ...rest } of entries) {
    console.log(
      `  +${((at - since) / 1000).toFixed(1).padStart(6)} ${hidden ? 'hidden ' : 'visible'} ${event} ${JSON.stringify(rest)}`,
    );
  }
}

/** The skips since `since` as the server got them; every one has to name its entry. */
function skipsSince(since: number): void {
  const skips = server.proxy.skips.filter((skip) => skip.at >= since);
  console.log(
    `skips: ${skips.map((s) => `${s.body.from_entry_id?.slice(0, 4)}@${s.body.position_ms}${s.lost ? ' LOST' : ''}`).join(', ')}`,
  );
  expect(skips.filter((skip) => !skip.body.from_entry_id)).toEqual([]);
}

/** Wake, look at what the interface recorded and at what the server got. */
async function wakeAndReport(since: number): Promise<Entry[]> {
  screenOn();
  await attach();
  const entries = await log();
  report(entries, since);
  skipsSince(since);
  return entries;
}

/** Wait until the queue's plays from `before` on are counted, and that nothing follows. */
async function counted(before: number, titles: string[], since: number): Promise<void> {
  try {
    await until(
      `${titles.length} plays are counted`,
      () => (server.plays().length - before >= titles.length ? true : undefined),
      240_000,
    );
  } catch (error) {
    console.log(`counted: ${JSON.stringify(server.plays().slice(before))}`);
    console.log(`server: playing ${server.playing()} at ${server.queueAt()}`);
    console.log(`system: ${JSON.stringify(mediaSession())}`);
    await wakeAndReport(since);
    console.log(`interface: ${JSON.stringify(await player())}`);
    throw error;
  }
  console.log(`${titles.length} plays counted after ${(Date.now() - since) / 1000} s`);
  // Nothing may follow: a skip that ran twice would show.
  await sleep(5_000);
  expect(server.plays().slice(before)).toEqual(titles);
  expect(server.queueAt()).toBe(titles.at(-1));
}

/** Silence what plays, so that its plays are not counted into the next case. */
async function quiet(): Promise<number> {
  await store('pause()');
  await sleep(2_000);
  return server.plays().length;
}

/** Play the queue of six with the screen off and let `during` disturb it. */
async function queuePlays(during: () => Promise<void>): Promise<Entry[]> {
  const before = await quiet();
  await clearLog();
  const since = Date.now();
  await play(QUEUE);
  await playsFrom(1);
  await sleeping();
  await during();
  await counted(before, QUEUE, since);
  return wakeAndReport(since);
}

/** Start the queue, switch the screen off and wait until the first track plays for a while. */
async function queueAsleep(): Promise<{ before: number; since: number }> {
  const before = await quiet();
  await clearLog();
  const since = Date.now();
  await play(QUEUE);
  await playsFrom(3);
  await sleeping();
  return { before, since };
}

const shows = (state: string, title: string, withinMs = 10_000) =>
  until(
    `the system shows ${state} ${title}`,
    () => {
      const now = mediaSession();
      return now.state === state && now.title === title ? true : undefined;
    },
    withinMs,
  );

async function seekAndResume(title: string, seconds: number): Promise<void> {
  await clearLog();
  await play([title]);
  await playsFrom(2);
  expect((await player()).seekable).toBe(true);

  await store(`seek(${(seconds / 2) * 1000})`);
  await sleep(4_000);
  const after = await player();
  expect(after.position).toBeGreaterThan(seconds / 2 + 2);
  expect(after.position).toBeLessThan(seconds / 2 + 8);

  await store('pause()');
  await sleep(1_000);
  const paused = (await player()).position;
  await sleep(2_000);
  expect((await player()).position).toBeCloseTo(paused, 0);
  await store('play()');
  await playsFrom(paused + 1);

  // Resuming: the app is started anew and loads at the position the server has.
  await store('pause()');
  await store(`seek(${(seconds / 4) * 1000})`);
  await restartApp();
  await clearLog();
  await sleep(2_000);
  expect((await player()).paused).toBe(true);
  await store('play()');
  const resumed = await playsFrom(seconds / 4 + 2);
  expect(resumed.position).toBeLessThan(seconds / 4 + 8);

  const from = Date.now();
  await store(`seek(${(seconds - 10) * 1000})`);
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

describe('Android app', () => {
  beforeAll(async () => {
    await server.start();
    ids = server.tracks();
    // For killing the renderer; only emulators without Google's services allow it.
    adb('root');
    adb('wait-for-device');
    airplane(false);
    screenOn();
    shell(`pm clear ${PACKAGE}`);
    grantLocalNetwork();
    shell('settings put system screen_off_timeout 1800000');
    shell(`am start -n ${PACKAGE}/.MainActivity`);
    await attach();
  });

  // A case that failed must not take the following ones with it.
  afterEach(async () => {
    airplane(false);
    shell('dumpsys deviceidle unforce');
    shell('dumpsys battery reset');
    server.slowDown(false);
    server.proxy.losing = false;
    server.proxy.outageAtIndex = 0;
    screenOn();
    if (!appPid()) shell(`am start -n ${PACKAGE}/.MainActivity`);
    await attach();
    if (await signedIn()) await bitrate('original');
  });

  afterAll(async () => {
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
    await bitrate('128');
    // The first time it is made; wait until it is finished and its tagged copy written.
    await play(['Transcoded']);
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
    await bitrate('128');
    await clearLog();
    server.slowDown(true);
    const from = Date.now();
    await play(['Growing']);
    await playsFrom(2);
    expect((await player()).seekable).toBe(false);
    await store('seek(90000)');
    await sleep(3_000);
    expect((await player()).position).toBeLessThan(20);
    // 180 s at six times real time.
    await until(
      'seeking is offered',
      async () => ((await player()).seekable ? true : undefined),
      60_000,
    );
    console.log(`seeking offered ${(Date.now() - from) / 1000} s after the start`);
    await store('seek(90000)');
    const after = await playsFrom(92);
    expect(after.position).toBeLessThan(98);
    expect(await errors()).toEqual([]);
  });

  it('resumes in a transcode that is still written', async () => {
    await play(['Long FLAC']);
    await playsFrom(2);
    await store('pause()');
    await store('seek(60000)');
    await bitrate('128');
    server.slowDown(true);
    await restartApp();
    await clearLog();
    const from = Date.now();
    await store('play()');
    const resumed = await playsFrom(62, 90_000);
    console.log(`resumed at 60 s in a growing transcode after ${(Date.now() - from) / 1000} s`);
    expect(resumed.position).toBeLessThan(68);
    expect(await errors()).toEqual([]);
  });

  // @scenario client-apps > Playback in the background > Screen off
  it('plays the whole queue with the screen off', async () => {
    await queuePlays(async () => {});
  });

  it('plays the whole queue in forced idle mode', async () => {
    await queuePlays(async () => {
      shell('dumpsys battery unplug');
      shell('dumpsys deviceidle enable');
      shell('dumpsys deviceidle force-idle deep');
      expect(shell('dumpsys deviceidle get deep')).toBe('IDLE');
      // It stays there to the end of the queue.
      await sleep(100_000);
      expect(shell('dumpsys deviceidle get deep')).toBe('IDLE');
    });
  });

  // In the middle of a track, just before a change of track, and just around one.
  it.each([
    [35, 38],
    [23, 25],
    [24.5, 50],
  ])('plays on when the renderer is killed after %s and %s s more', async (first, second) => {
    const app = appPid();
    const entries = await queuePlays(async () => {
      for (const seconds of [first, second]) {
        await sleep(seconds * 1000);
        const before = rendererPids();
        expect(before.length).toBeGreaterThan(0);
        shell(`kill -9 ${before.join(' ')}`);
        const killed = Date.now();
        await until('a new renderer runs', () =>
          rendererPids().some((pid) => !before.includes(pid)) ? true : undefined,
        );
        console.log(`new renderer ${(Date.now() - killed) / 1000} s after the kill`);
      }
    });
    expect(appPid()).toBe(app);
    expect(entries.filter((entry) => entry.event === 'interface')).toHaveLength(2);
  });

  it.each([
    [15, 45],
    [23, 30],
    [45, 60],
  ])('plays on through a network lost after %s s for %s s', async (after, length) => {
    await queuePlays(async () => {
      await sleep(after * 1000);
      airplane(true);
      await sleep(length * 1000);
      airplane(false);
    });
  });

  it('plays on when the network goes away while an index is read', async () => {
    const before = server.proxy.outages;
    server.proxy.outageAtIndex = 10_000;
    await queuePlays(async () => {});
    expect(server.proxy.outages).toBe(before + 1);
  });

  it('counts each play once when the answers to the skips get lost', async () => {
    server.proxy.losing = true;
    const since = Date.now();
    await queuePlays(async () => {});
    expect(server.proxy.skips.filter((s) => s.at >= since && s.lost).length).toBeGreaterThan(4);
  });

  it.each([1, 2, 3])('waits for the network where it is, and goes on there (%s)', async () => {
    await quiet();
    await play(['Noise 1']);
    await playsFrom(3);
    await clearLog();
    airplane(true);
    await sleep(1_000);
    // Beyond what is buffered.
    await store('seek(360000)');
    await sleep(30_000);
    const stalled = await player();
    console.log(`without a network: ${JSON.stringify(stalled)}`);
    expect(stalled.position).toBeCloseTo(360, -1);
    expect((await errors()).map((entry) => entry.failure)).toEqual(['network']);
    airplane(false);
    const from = Date.now();
    await playsFrom(362, 60_000);
    console.log(`played again ${(Date.now() - from) / 1000} s after the network was back`);
    expect((await player()).position).toBeLessThan(380);
  });

  // @scenario playback > Player controls > Media key
  it.each([1, 2, 3])('goes on to the next track for the media session (%s)', async () => {
    const { before, since } = await queueAsleep();
    const pressed = Date.now();
    press('next');
    await shows('PLAYING', 'Queue 2');
    console.log(`"next": the system shows Queue 2 after ${(Date.now() - pressed) / 1000} s`);
    await until('the server follows', () => server.queueAt() === 'Queue 2' || undefined, 10_000);
    console.log(`"next": the server follows after ${(Date.now() - pressed) / 1000} s`);
    await counted(before, QUEUE.slice(1), since);
    await wakeAndReport(since);
  });

  it.each([1, 2, 3])('goes on to the next track without a network (%s)', async () => {
    const { before, since } = await queueAsleep();
    airplane(true);
    await sleep(3_000);
    const pressed = Date.now();
    press('next');
    await shows('PLAYING', 'Queue 2');
    console.log(`"next" offline: Queue 2 plays after ${(Date.now() - pressed) / 1000} s`);
    await sleep(6_000);
    expect(mediaSession()).toEqual({ state: 'PLAYING', title: 'Queue 2' });
    expect(server.queueAt()).toBe('Queue 1');
    airplane(false);
    const back = Date.now();
    await until('the server follows', () => server.queueAt() === 'Queue 2' || undefined, 90_000);
    console.log(`"next" offline: the server follows ${(Date.now() - back) / 1000} s after`);
    await counted(before, QUEUE.slice(1), since);
    await wakeAndReport(since);
  });

  it.each([false, true])(
    'stays paused after the media session paused (offline %s)',
    async (cut) => {
      const { before, since } = await queueAsleep();
      if (cut) {
        airplane(true);
        await sleep(3_000);
      }
      press('pause');
      await shows('PAUSED', 'Queue 1');
      // Longer than a track.
      await sleep(40_000);
      expect(mediaSession()).toEqual({ state: 'PAUSED', title: 'Queue 1' });
      if (cut) {
        airplane(false);
        await sleep(70_000);
        expect(mediaSession()).toEqual({ state: 'PAUSED', title: 'Queue 1' });
      }
      console.log(`server: playing ${server.playing()} at ${server.queueAt()}`);
      expect(server.playing()).toBe(false);
      expect(server.plays().length).toBe(before);
      await wakeAndReport(since);
      const state = await player();
      console.log(`after waking: ${JSON.stringify(state)}`);
      expect(state.paused).toBe(true);
      expect(state.position).toBeLessThan(12);
    },
  );
});
