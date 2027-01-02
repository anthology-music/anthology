/**
 * The proof of decision 5 of change android-app, on the installed proof build in an emulator:
 * the app's own player, which follows the queue by itself, plays every format and transcode
 * with seeking and resuming, and goes on while the interface is stopped.
 *
 * "Stopped" is certain: the screen is off and the web view's renderer gets `kill -STOP`, so that
 * every system shows the same; it is continued at the end. Meanwhile the test only watches the
 * server and the system's media session. One case (Android 17 and newer) lets the web view stop
 * by itself.
 *
 * The server of the proof gives addresses and access tokens a minute of life; the proof build
 * of the app waits two minutes instead of ten without sound.
 */
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync } from 'node:fs';
import { createServer } from 'node:net';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';

import {
  afterAll,
  afterEach,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  type RunnerTestCase,
} from 'vitest';

import {
  adb,
  appPid,
  becomeRoot,
  framesDrawn,
  grantLocalNetwork,
  inFront,
  mediaSession,
  notification,
  Page,
  PACKAGE,
  reachServer,
  rendererPids,
  shell,
  swipeAway,
  tapText,
  until,
  untilOnScreen,
} from './device';
import { examine } from './mp4';
import { ADMIN, APP_ADDRESS, APP_TLS_ADDRESS, Server } from './server';

/** The app and what tools/android-check builds for the cases of an update. */
const ROOT = fileURLToPath(new URL('../../../', import.meta.url));
const APP_APK = join(
  ROOT,
  'client/src-capacitor/android/app/build/outputs/apk/debug/app-debug.apk',
);
const UPDATES = join(ROOT, '.cache/android/update');
const server = new Server();
let page: Page;
let ids: Record<string, string>;

/** Eleven changes of track, five minutes. */
const TWELVE = Array.from({ length: 12 }, (_, i) => `Queue ${i + 1}`);
const QUEUE = TWELVE.slice(0, 6);
const CLOCK = 'com.android.deskclock';
const sdk = Number(shell('getprop ro.build.version.sdk'));

interface Logged {
  at: number;
  event: 'interface' | 'change';
  hidden: boolean;
  [key: string]: unknown;
}

/** What the native player says of itself. */
interface Snapshot {
  entry: { id: string; title: string } | null;
  positionMs: number;
  wanted: boolean;
  waiting: boolean;
  seekable: boolean;
  missing: string[];
  ticket: boolean;
  alone: boolean;
  needsTicket: boolean;
  unsentPlays: number;
}

interface Player {
  title: string | null;
  position: number;
  wanted: boolean;
  waiting: boolean;
  seekable: boolean;
  missing: string[];
}

const snapshot = () => page.evaluate<Snapshot>('anthologyProof.snapshot()');
const player = async (): Promise<Player> => {
  const now = await snapshot();
  return {
    title: now.entry?.title ?? null,
    position: now.positionMs / 1000,
    wanted: now.wanted,
    waiting: now.waiting,
    seekable: now.seekable,
    missing: now.missing,
  };
};

const store = (call: string) => page.evaluate(`anthologyProof.player().${call}.then(() => true)`);
const log = () => page.evaluate<Logged[]>('anthologyProof.log()');
const clearLog = () => page.evaluate('anthologyProof.clearLog()');

async function play(titles: string[]): Promise<void> {
  const before = (await snapshot()).entry?.id;
  const start = () => store(`playTracks(${JSON.stringify(titles.map((t) => ids[t]))})`);
  const loaded = (withinMs: number) =>
    until(
      'the new queue is loaded',
      async () => {
        const entry = (await snapshot()).entry;
        return entry && entry.id !== before && entry.title === titles[0] ? true : undefined;
      },
      withinMs,
    );
  await start();
  // While adb keeps this process, its proxy answers nothing. The app then says that the server
  // does not answer and starts nothing; the user asks again.
  await loaded(15_000).catch(async () => {
    await dump();
    await start();
    await loaded(30_000);
  });
}

const bitrate = (value: string) =>
  page.evaluate(
    `anthologyProof.services().api.PUT('/api/v1/me/device-settings', { body: { audio_bitrate: '${value}' } }).then(() => true)`,
  );

/** What the player, the store and the log hold, for a case that failed. */
async function dump(): Promise<void> {
  console.log(`player: ${JSON.stringify(await snapshot())}`);
  console.log(
    await page.evaluate<string>(
      `(() => { const p = anthologyProof.player();
         return JSON.stringify({ loaded: p.loaded, title: p.current?.title, playing: p.playing,
           live: anthologyProof.services().sync.connection.state,
           log: anthologyProof.log().slice(-12) }); })()`,
    ),
  );
}

async function playsFrom(seconds: number, withinMs = 30_000): Promise<Player> {
  return until(
    `the position passes ${seconds} s`,
    async () => {
      const state = await player();
      return state.position > seconds && state.wanted && !state.waiting ? state : undefined;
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

const there = (selector: string) =>
  page.evaluate<boolean>(`!!document.querySelector(${JSON.stringify(selector)})`);

const appears = (selector: string, withinMs = 30_000) =>
  until(`"${selector}" appears`, async () => (await there(selector)) || undefined, withinMs);

const SERVER_FIELD = 'input[autocomplete="url"]';
const PASSWORD_FIELD = 'input[autocomplete="current-password"]';

async function enterServer(address: string): Promise<void> {
  // An address that is still there would be continued.
  await page.evaluate(`document.querySelector('${SERVER_FIELD}')?.select()`);
  await page.type(SERVER_FIELD, address);
  await page.click('.server-form button[type="submit"]');
}

/** The app reloads when it has taken a server. */
async function reloaded(): Promise<void> {
  await sleep(1_000);
  await attach();
}

async function typeSignIn(): Promise<void> {
  await page.type('input[autocomplete="username"]', ADMIN.username);
  await page.type('input[autocomplete="current-password"]', ADMIN.password);
  await page.click('button[type="submit"]');
  await untilSignedIn();
}

/** What the form for the server shows, and whether the app may reach the local network. */
async function describeServerForm(): Promise<void> {
  const shown = await page
    .evaluate<string>(
      `JSON.stringify({
        text: document.querySelector('.server-form')?.innerText,
        address: document.querySelector('${SERVER_FIELD}')?.value,
        disabled: document.querySelector('.server-form button[type="submit"]')?.disabled,
        focus: document.hasFocus(),
      })`,
    )
    .catch(String);
  const granted = shell(`dumpsys package ${PACKAGE} | grep ACCESS_LOCAL_NETWORK || true`);
  console.log(`server form: ${shown}; in front: ${focused()}; permission: ${granted}`);
}

async function signIn(): Promise<void> {
  // Never decide on a page that has drawn nothing yet. The sign-in outlives a restart: then no
  // form comes.
  const found = await until('a form or the signed-in interface', async () => {
    if (await signedIn()) return 'signed in';
    const form = await there(`${SERVER_FIELD}, input[autocomplete="username"]`);
    return form ? 'form' : undefined;
  });
  if (found === 'signed in') return;
  if (await there(SERVER_FIELD)) {
    // A case that failed may have left it refused.
    grantLocalNetwork();
    await enterServer(APP_ADDRESS);
    await page.click('[data-testid="server-confirm"]').catch(async (error: unknown) => {
      await describeServerForm();
      throw error;
    });
    await reloaded();
  }
  await typeSignIn();
}

const untilSignedIn = () => until('signed in', async () => (await signedIn()) || undefined);

async function startApp(): Promise<void> {
  shell(`am start -n ${PACKAGE}/.MainActivity`);
  await attach();
}

/**
 * Do something that ends the app. The access tokens of the proof live for a minute, so the app
 * renews every second; ended between the server's answer and its storing, it would be signed
 * out, which no app can help. So no renewal reaches the server meanwhile.
 */
async function ending(end: () => void): Promise<void> {
  server.proxy.renewalsLost = true;
  try {
    await sleep(2_000);
    page.close();
    end();
    // The proxy lives in this process, which adb blocks: a renewal that the app sent before
    // it ended may still lie unread. Let it be lost too.
    await sleep(1_000);
  } finally {
    server.proxy.renewalsLost = false;
  }
}

const forceStop = () => shell(`am force-stop ${PACKAGE}`);

const stopApp = () => ending(forceStop);

/** The app as after installing it. */
async function freshApp({ grant = true } = {}): Promise<void> {
  page.close();
  shell(`pm clear ${PACKAGE}`);
  if (grant) grantLocalNetwork();
  await startApp();
  await appears(SERVER_FIELD);
}

/**
 * End the app and start it: the player holds nothing, the queue is shown where the server has
 * it, and nobody has to sign in again.
 */
async function restartApp(): Promise<void> {
  await stopApp();
  await startApp();
  await untilSignedIn();
}

const AUTHORITIES = '/data/misc/user/0/cacerts-added';

/** As Android keeps an authority that the user installed; the app must not run meanwhile. */
function installAuthority({ certificate, storeName }: { certificate: string; storeName: string }) {
  shell(`mkdir -p ${AUTHORITIES}`);
  adb('push', certificate, `${AUTHORITIES}/${storeName}`);
  shell(`chown -R system:system ${AUTHORITIES} && chmod 755 ${AUTHORITIES}`);
  shell(`chmod 644 ${AUTHORITIES}/${storeName} && restorecon -R ${AUTHORITIES}`);
}

const removeAuthority = ({ storeName }: { storeName: string }) =>
  shell(`rm -f ${AUTHORITIES}/${storeName}`);

const installedVersion = () => /versionName=(\S+)/.exec(shell(`dumpsys package ${PACKAGE}`))?.[1];

/** The system's switch "Install unknown apps" of the app. */
const allowInstalls = (allowed: boolean) =>
  shell(`appops set ${PACKAGE} REQUEST_INSTALL_PACKAGES ${allowed ? 'allow' : 'default'}`);

/** The version that tools/android-check has built next to the app under test. */
const newer = () => readFileSync(join(UPDATES, 'version'), 'utf8').trim();

/** An .apk that the server offers: the next version, or one that the app has to refuse. */
function offered(which: 'newer' | 'other-package' | 'installed' | 'foreign-key'): string {
  if (which === 'installed') return APP_APK;
  if (which !== 'foreign-key') return join(UPDATES, `${which}.apk`);
  // Signed anew with a key made on the spot.
  const folder = mkdtempSync(join(tmpdir(), 'anthology-foreign-'));
  const apk = join(folder, 'foreign.apk');
  const key = join(folder, 'foreign.jks');
  execFileSync('keytool', [
    ...['-genkeypair', '-keystore', key, '-storepass', 'throwaway', '-alias', 'foreign'],
    ...['-keyalg', 'RSA', '-keysize', '2048', '-validity', '2', '-dname', 'CN=Throwaway'],
  ]);
  execFileSync(join(process.env.ANDROID_HOME!, 'build-tools/36.0.0/apksigner'), [
    ...['sign', '--ks', key, '--ks-pass', 'pass:throwaway', '--out', apk],
    join(UPDATES, 'newer.apk'),
  ]);
  return apk;
}

/** Put the app under test back after a case that updated it, and the server with it. */
async function endUpdate(): Promise<void> {
  allowInstalls(false);
  if (server.released) await server.release();
  const version = JSON.parse(readFileSync(join(ROOT, 'client/package.json'), 'utf8')).version;
  if (installedVersion() !== version) {
    page?.close();
    adb('install', '-r', '-d', APP_APK);
  }
}

/** The buttons of the system's question whether to update the app. */
const questionShown = () =>
  until(
    'the system asks about the update',
    () => (focused().includes('packageinstaller') ? true : undefined),
    60_000,
  );

const updateFailed = () =>
  page.evaluate<string>(`document.querySelector('.update__failed')?.textContent ?? ''`);

/** Agree to the system's question, and wait until the new version is there and runs. */
async function agreeAndRestart(version: string): Promise<void> {
  page.close();
  await tapText(/^update$/i);
  await until(
    `version ${version} is installed`,
    () => (installedVersion() === version ? true : undefined),
    120_000,
  );
  // The installation has ended the app. Newer systems open it again by themselves, which
  // destroys an activity started meanwhile; on the others the user opens it.
  const reopened = await until(
    'the system opens the app again',
    () => (inFront() === PACKAGE ? true : undefined),
    10_000,
  ).catch(() => false);
  console.log(`after the installation the system ${reopened ? 'opened' : 'did not open'} the app`);
  if (reopened) await attach();
  else await startApp();
  await untilSignedIn();
}

/** What has the screen: the app, or a dialog or page of the system. */
const focused = () => shell('dumpsys window | grep -m1 mCurrentFocus');

/** Tap a button of the system by its id. */
async function tap(id: string): Promise<void> {
  const [x, y] = await untilOnScreen(`the system shows ${id}`, () => {
    shell('uiautomator dump /sdcard/window.xml');
    const found = new RegExp(
      `resource-id="${id}"[^>]*bounds="\\[(\\d+),(\\d+)\\]\\[(\\d+),(\\d+)\\]"`,
    ).exec(shell('cat /sdcard/window.xml'));
    if (!found) return undefined;
    const [left, top, right, bottom] = found.slice(1).map(Number) as [
      number,
      number,
      number,
      number,
    ];
    return [(left + right) / 2, (top + bottom) / 2] as const;
  });
  shell(`input tap ${Math.round(x)} ${Math.round(y)}`);
}

/** Renew the sign-in as the interface does before a request, without waiting for it. */
const renew = () => page.evaluate('void anthologyProof.services().session.refresh()');

/** What the app's private storage holds of this name. */
const stored = (name: string) => shell(`cat /data/data/${PACKAGE}/shared_prefs/${name}.xml`);

/** The entry of the app that holds the audio focus now: the last of the system's stack. */
const focusOnTop = () =>
  shell('dumpsys audio')
    .split('Audio Focus stack entries')[1]
    ?.split('\n\n')[0]
    ?.split('\n')
    .filter((line) => line.includes('pack: '))
    .at(-1) ?? '';

/** Let a timer of the system's clock ring: it takes the audio focus until it is ended. */
async function ringClock(): Promise<void> {
  // Set again if nothing rings: the clock of Android 35 can crash on its first timer
  // ("Bad notification for startForeground").
  await until(
    'the clock has taken the audio focus',
    async () => {
      shell(
        'am start -a android.intent.action.SET_TIMER --ei android.intent.extra.alarm.LENGTH 1 ' +
          '--ez android.intent.extra.alarm.SKIP_UI true',
      );
      // It rings some seconds later.
      for (let waited = 0; waited < 10; waited += 1) {
        await sleep(1_000);
        if (focusOnTop().includes(`pack: ${CLOCK}`)) return true;
      }
      return undefined;
    },
    45_000,
  );
}

const screenOff = () => shell('input keyevent KEYCODE_SLEEP');
const screenOn = () => {
  shell('input keyevent KEYCODE_WAKEUP');
  shell('wm dismiss-keyguard');
};
async function airplane(on: boolean): Promise<void> {
  shell(`cmd connectivity airplane-mode ${on ? 'enable' : 'disable'}`);
  if (on) return;
  // The mobile network is back at once, but not every emulator has one (none on GitHub), and with
  // the screen off Android does not look for the Wi-Fi for minutes. The cases are about a network
  // that is back.
  await until(
    'the device has a network again',
    async () => {
      if (/Active default network: \d+/.test(shell('dumpsys connectivity'))) return true;
      shell('cmd wifi start-scan');
      // A search takes a few seconds.
      await sleep(3_000);
      return undefined;
    },
    60_000,
  );
}
/** Declare the emulator's Wi-Fi as metered, as the user can in the system's settings. */
function metered(on: boolean): void {
  // The command does its work and ends with 255.
  shell(`cmd netpolicy set metered-network AndroidWifi ${on} || true`);
  expect(shell('cmd netpolicy list wifi-networks')).toContain(`AndroidWifi;${on}`);
}

const press = (key: 'next' | 'previous' | 'pause' | 'play') =>
  shell(`cmd media_session dispatch ${key}`);

/** The renderers that a case stopped; they are continued also after a failure. */
let stopped: number[] = [];

function stopRenderer(): void {
  stopped = rendererPids();
  expect(stopped.length).toBeGreaterThan(0);
  shell(`kill -STOP ${stopped.join(' ')}`);
}

function continueRenderer(): void {
  if (stopped.length) shell(`kill -CONT ${stopped.join(' ')} || true`);
  stopped = [];
}

/** Switch the screen off and, unless it is to stop by itself, stop the interface. */
async function sleeping(stop = true): Promise<void> {
  page.close();
  screenOff();
  await sleep(1_000);
  // The screen is off: asleep or, on newer systems, dozing.
  expect(shell('dumpsys power | grep -m1 mWakefulness=')).toMatch(/Asleep|Dozing/);
  if (!stop) return;
  // Not before Android could freeze a process (10 s), and not while the web view still draws:
  // a renderer stopped with a frame in flight makes the app's main thread wait for it, and the
  // player lives there. Android does not freeze the renderer of an app that plays (measured),
  // and a web view that stops by itself stops only its page's JavaScript.
  await sleep(9_000);
  let drawn = framesDrawn();
  await until(
    'the web view has drawn its last frame',
    async () => {
      await sleep(3_000);
      const before = drawn;
      drawn = framesDrawn();
      return drawn === before ? true : undefined;
    },
    60_000,
  );
  stopRenderer();
}

/** Wait until `seconds` after `since`, when the case's queue was started. */
async function at(since: number, seconds: number): Promise<void> {
  const left = since + seconds * 1000 - Date.now();
  expect(left, `already past ${seconds} s`).toBeGreaterThan(0);
  await sleep(left);
}

function report(entries: Logged[], since: number): void {
  for (const { at, hidden, event, ...rest } of entries) {
    console.log(
      `  +${((at - since) / 1000).toFixed(1).padStart(6)} ${hidden ? 'hidden ' : 'visible'} ${event} ${JSON.stringify(rest)}`,
    );
  }
}

/** What the player asked since `since`; the interface may not have skipped for it. */
function askedSince(since: number): void {
  const asked = server.proxy.progress.filter((request) => request.at >= since);
  console.log(
    `progress: ${asked.map((r) => `${r.body.by}:${r.body.entry_id}@${r.body.position_ms}${r.lost ? ' LOST' : ''}`).join(', ')}`,
  );
  expect(server.proxy.skips).toBe(0);
}

/**
 * Continue the interface and look at it again: the right track at the right position, the music
 * not restarted, still signed in.
 */
async function wake(since: number, { stillSignedIn = true } = {}): Promise<void> {
  const before = mediaSession();
  continueRenderer();
  screenOn();
  await attach();
  askedSince(since);
  report(await log(), since);
  if (!stillSignedIn) return;
  if (before.state === 'PLAYING' || before.state === 'PAUSED') {
    await until('the interface shows the track of the system', async () => {
      const shown = await page.evaluate<string | null>(
        'anthologyProof.player().current?.title ?? null',
      );
      return shown === mediaSession().title ? true : undefined;
    });
    const after = await player();
    if (after.title === before.title) {
      expect(after.position).toBeGreaterThanOrEqual(before.position - 1);
    }
  }
  expect(await signedIn()).toBe(true);
}

/** The titles the server was at, in their order, while the case waited. */
function watch(): { trail: string[]; end: () => void } {
  const trail: string[] = [];
  const timer = setInterval(() => {
    const at = server.queueAt();
    if (at && at !== trail.at(-1)) trail.push(at);
  }, 1_000);
  return { trail, end: () => clearInterval(timer) };
}

/** Wait until the queue's plays from `before` on are counted, and that nothing follows. */
async function counted(
  before: number,
  titles: string[],
  since: number,
  withinMs = 400_000,
): Promise<void> {
  try {
    await until(
      `${titles.length} plays are counted`,
      () => (server.plays().length - before >= titles.length ? true : undefined),
      withinMs,
    );
  } catch (error) {
    console.log(`counted: ${JSON.stringify(server.plays().slice(before))}`);
    console.log(`server: playing ${server.playing()} at ${server.queueAt()}`);
    console.log(`system: ${JSON.stringify(mediaSession())}`);
    await wake(since).catch(() => undefined);
    await dump();
    throw error;
  }
  console.log(`${titles.length} plays counted after ${(Date.now() - since) / 1000} s`);
  // The last track is counted before it is over. At its end the player pauses at its start: look
  // only then, or that would pass for a step back.
  await until('the queue has ended', () => mediaSession().state === 'PAUSED' || undefined);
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

/** Start a queue and stop the interface once the first track plays. */
async function queueAsleep(
  titles = QUEUE,
  stop = true,
): Promise<{ before: number; since: number }> {
  const before = await quiet();
  await clearLog();
  const since = Date.now();
  await play(titles);
  await playsFrom(3);
  await sleeping(stop);
  return { before, since };
}

/** Play a queue while the interface is stopped and let `during` disturb it. */
async function queuePlays(
  during: (since: number) => Promise<void> = async () => {},
  titles = QUEUE,
  { stop = true, counts = titles } = {},
): Promise<void> {
  const { before, since } = await queueAsleep(titles, stop);
  const watched = watch();
  try {
    await during(since);
    await counted(before, counts, since);
  } finally {
    watched.end();
  }
  // The server never stepped back.
  const order = [...watched.trail];
  let from = 0;
  for (const title of order) {
    const found = titles.indexOf(title, from);
    expect(found, `the server went from ${order.join(', ')}`).toBeGreaterThanOrEqual(0);
    from = found;
  }
  await wake(since);
}

const shows = (state: string, title: string, withinMs = 10_000) =>
  until(
    `the system shows ${state} ${title}`,
    () => {
      const now = mediaSession();
      return now.state === state && now.title === title ? true : undefined;
    },
    withinMs,
  ).catch((error: unknown) => {
    console.log(`system: ${JSON.stringify(mediaSession())}; server at ${server.queueAt()}`);
    throw error;
  });

/** Wait until the system stops showing music as playing or about to. */
const silent = (withinMs: number) =>
  until(
    'the music ends',
    () => (['PLAYING', 'BUFFERING'].includes(mediaSession().state) ? undefined : true),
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
  await sleep(2_000);
  await restartApp();
  await clearLog();
  await sleep(2_000);
  expect((await player()).wanted).toBe(false);
  await store('play()');
  const resumed = await playsFrom(seconds / 4 + 2);
  expect(resumed.position).toBeLessThan(seconds / 4 + 8);

  const from = Date.now();
  await store(`seek(${(seconds - 10) * 1000})`);
  await until(
    'the track ends, and with it the queue',
    async () => ((await player()).wanted ? undefined : true),
    30_000,
  );
  const took = (Date.now() - from) / 1000;
  console.log(`${title}: 10 s before the end, it ended after ${took.toFixed(1)} s`);
  expect(took).toBeGreaterThan(7);
  expect(took).toBeLessThan(15);
  expect((await player()).missing).toEqual([]);
}

/**
 * "2/4" runs the second of four parts, each on an emulator of its own: the cases last as long as
 * their music. They are dealt out in turn, so that a new one needs no list. Every part signs in
 * first; apart from that no case needs another one.
 */
const [part, parts] = (() => {
  const value = process.env.ANTHOLOGY_ANDROID_PART || '1/1';
  const [, i, n] = (/^([1-9]\d*)\/([1-9]\d*)$/.exec(value) ?? []).map(Number);
  if (!i || !n || i > n) throw new Error(`ANTHOLOGY_ANDROID_PART is not a part: ${value}`);
  return [i, n];
})();

function inThisPart(task: Readonly<RunnerTestCase>): boolean {
  const index = task.suite!.tasks.findIndex((other) => other.id === task.id);
  return index === 0 || (index - 1) % parts === part - 1;
}

describe('Android app', () => {
  beforeAll(async () => {
    await server.start();
    ids = server.tracks();
    // For killing the renderer; only emulators without Google's services allow it.
    await becomeRoot();
    await airplane(false);
    await reachServer(APP_ADDRESS);
    screenOn();
    shell(`pm clear ${PACKAGE}`);
    grantLocalNetwork();
    shell('settings put system screen_off_timeout 1800000');
    shell(`am start -n ${PACKAGE}/.MainActivity`);
    await attach();
  });

  beforeEach(({ task, skip }) => {
    if (!inThisPart(task)) skip(`not in part ${part}/${parts}`);
  });

  // A case that failed must not take the following ones with it.
  afterEach(async ({ task }) => {
    if (!inThisPart(task)) return;
    await airplane(false);
    shell('dumpsys deviceidle unforce');
    shell('dumpsys battery reset');
    server.slowDown(false);
    shell(`am force-stop ${CLOCK}`);
    server.proxy.losing = false;
    server.proxy.renewalsLost = false;
    server.proxy.outageAtIndex = 0;
    server.proxy.cutDownload = false;
    server.proxy.keepTickets();
    metered(false);
    await endUpdate();
    continueRenderer();
    screenOn();
    // In front again, also after a case that failed in another app or in a dialog of the system.
    if (!appPid() || inFront() !== PACKAGE) shell(`am start -n ${PACKAGE}/.MainActivity`);
    await attach();
    if (await signedIn()) {
      await bitrate('original').catch((error: unknown) => {
        // Why the app's own part got no answer.
        console.log(shell('logcat -d -v time -s Anthology:W'));
        throw error;
      });
      // A case that controlled the speakers hands playback back.
      await page.evaluate(
        'Promise.resolve(anthologyProof.player().outputZone && anthologyProof.player().selectOutput(null)).then(() => true)',
      );
    }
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
    const entry = (await snapshot()).entry!.id;
    const source = await page.evaluate<string>(
      `anthologyProof.services().api.POST('/api/v1/playback/urls', { body: { entry_ids: ['${entry}'] } })
         .then((answer) => answer.data[0].url)`,
    );
    const served = await fetch(
      new URL(source, `http://127.0.0.1:${new URL(`http://${APP_ADDRESS}`).port}`),
    );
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
    expect((await player()).missing).toEqual([]);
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
    expect((await player()).missing).toEqual([]);
  });

  // @scenario client-apps > Playback in the background > Screen off
  // @scenario client-apps > Playback in the background > Longer than an address is valid
  it('goes on through twelve entries while the interface is stopped', async () => {
    await queuePlays(undefined, TWELVE);
  });

  // Android 17 stops the web view by itself about a minute after the screen is off.
  it.runIf(sdk >= 37)('goes on while the interface stops by itself', async () => {
    await queuePlays(undefined, TWELVE, { stop: false });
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

  // @scenario playback > Playback on this device > Short interruption of the network
  it('plays on through a network lost for a minute in the middle of a track', async () => {
    const titles = ['Long FLAC', 'Queue 1'];
    const from = Date.now();
    await queuePlays(async () => {
      await airplane(true);
      await sleep(60_000);
      await airplane(false);
    }, titles);
    // Nothing was jumped over: the two took at least as long as they last.
    expect(Date.now() - from).toBeGreaterThan((120 + 25) * 1000);
  });

  it('gets to the end of the prepared entry without a network, and on when it is back', async () => {
    await queuePlays(async (since) => {
      // Shortly before the first change of track, until after the end of the next one.
      await at(since, 22);
      await airplane(true);
      await at(since, 62);
      expect(mediaSession()).toMatchObject({ state: 'BUFFERING', title: 'Queue 2' });
      await airplane(false);
    });
  });

  it('pauses after a network that stays away too long', async () => {
    const { before, since } = await queueAsleep();
    await at(since, 22);
    await airplane(true);
    // The track that plays, the prepared one, and the two minutes of the proof build.
    await sleep(200_000);
    expect(mediaSession().state).toBe('PAUSED');
    await airplane(false);
    await sleep(30_000);
    // At the start of the entry after the last one that played (decision 5).
    expect(mediaSession()).toMatchObject({ state: 'PAUSED', title: 'Queue 3', position: 0 });
    expect(server.queueAt()).toBe('Queue 3');
    expect(server.plays().slice(before)).toEqual(QUEUE.slice(0, 2));
    await wake(since);
    expect((await player()).wanted).toBe(false);
  });

  it('plays on when the network goes away while an index is read', async () => {
    const before = server.proxy.outages;
    server.proxy.outageAtIndex = 10_000;
    await queuePlays();
    expect(server.proxy.outages).toBe(before + 1);
  });

  it('counts each play once when the answers to its requests get lost', async () => {
    server.proxy.losing = true;
    const since = Date.now();
    await queuePlays();
    const lost = server.proxy.progress.filter((r) => r.at >= since && r.lost);
    expect(lost.filter((r) => r.body.by === 1).length).toBeGreaterThan(3);
    expect(lost.filter((r) => r.body.by === 0).length).toBeGreaterThan(0);
  });

  // @scenario client-apps > Playback in the background > Next and previous with the screen off
  // @scenario playback > Player controls > Media key
  // @scenario playback > Playback on this device > Going on after a long pause
  it('obeys the media session: next, previous, pause and play after a minute', async () => {
    const { since } = await queueAsleep();
    press('next');
    await shows('PLAYING', 'Queue 2');
    await until('the server follows', () => server.queueAt() === 'Queue 2' || undefined, 10_000);
    press('previous');
    // On a slow machine more than three seconds of the track are over: then "previous" leads to
    // its start, and pressed again to the entry before.
    await shows('PLAYING', 'Queue 1', 3_000).catch(async () => {
      press('previous');
      await shows('PLAYING', 'Queue 1');
    });
    await until('the server follows', () => server.queueAt() === 'Queue 1' || undefined, 10_000);
    await sleep(8_000);
    press('pause');
    await shows('PAUSED', 'Queue 1');
    const paused = mediaSession().position;
    // The address has expired.
    await sleep(70_000);
    press('play');
    await shows('PLAYING', 'Queue 1', 20_000);
    await sleep(3_000);
    // At the same position: not from the start, and nothing jumped over.
    expect(mediaSession().position).toBeGreaterThanOrEqual(paused);
    expect(mediaSession().position).toBeLessThan(paused + 10);
    press('pause');
    await wake(since);
    expect((await player()).missing).toEqual([]);
  });

  it('goes on to the prepared entry without a network', async () => {
    // The first track is long, so that it is left long before its half and is not counted.
    const titles = ['Long FLAC', ...QUEUE.slice(1)];
    const { before, since } = await queueAsleep(titles);
    await airplane(true);
    await sleep(3_000);
    press('next');
    await shows('PLAYING', 'Queue 2');
    await sleep(6_000);
    expect(server.queueAt()).toBe('Long FLAC');
    await airplane(false);
    await until('the server follows', () => server.queueAt() === 'Queue 2' || undefined, 90_000);
    await counted(before, QUEUE.slice(1), since);
    await wake(since);
  });

  // @scenario client-apps > Playback in the background > Track that cannot be played with the screen off
  it('goes on after an entry that cannot be delivered', async () => {
    const titles = ['Queue 1', 'Broken', 'Queue 2'];
    server.removeFile('Broken');
    await queuePlays(undefined, titles, { counts: ['Queue 1', 'Queue 2'] });
  });

  // @scenario client-apps > Playback in the background > Track removed with the screen off
  it('does not play a next entry that was removed more than a minute before', async () => {
    const titles = ['Long FLAC', 'Withdrawn', 'Queue 2'];
    await queuePlays(() => Promise.resolve(server.removeTrack('Withdrawn')), titles, {
      counts: ['Long FLAC', 'Queue 2'],
    });
  });

  it('plays the successor of a removed current entry', async () => {
    const titles = ['Long FLAC', 'Queue 1', 'Queue 2'];
    await queuePlays(
      async () => {
        server.removeEntry('Long FLAC');
        // It learns it with its next report.
        await shows('PLAYING', 'Queue 1', 70_000);
      },
      titles,
      { counts: ['Queue 1', 'Queue 2'] },
    );
  });

  it('ends when the current track is removed from the library', async () => {
    const { since } = await queueAsleep(['Doomed', 'Queue 1']);
    server.removeTrack('Doomed');
    // Removed in time: it is the track that still plays.
    expect(mediaSession()).toMatchObject({ state: 'PLAYING', title: 'Doomed' });
    await silent(70_000);
    await wake(since);
    expect((await player()).title).toBeNull();
  });

  // @scenario client-apps > Playback in the background > Interface ended by the system
  it('plays on when the renderer is killed, and shows the right track on return', async () => {
    const app = appPid();
    const before = await quiet();
    await clearLog();
    const since = Date.now();
    await play(QUEUE);
    await playsFrom(3);
    await sleeping(false);
    await sleep(35_000);
    const killedAt = Date.now();
    shell(`kill -9 ${rendererPids().join(' ')}`);
    await counted(before, QUEUE, since);
    expect(appPid()).toBe(app);
    screenOn();
    await attach();
    await until('the interface shows the track', async () =>
      (await page.evaluate<string | null>('anthologyProof.player().current?.title ?? null')) ===
      QUEUE.at(-1)
        ? true
        : undefined,
    );
    // Loaded anew, once: the first load was before the log of this case began.
    const loads = (await log()).filter((entry) => entry.event === 'interface');
    expect(loads).toHaveLength(1);
    expect(loads[0]!.at).toBeGreaterThan(killedAt);
    askedSince(since);
  });

  // @scenario client-apps > Safe storage of the sign-in > Restart
  it('is still signed in after a restart, with nothing readable stored', async () => {
    await restartApp();
    expect(await there(PASSWORD_FIELD)).toBe(false);
    // A refresh token and a device ID read as a UUID; what lies there is sealed.
    const uuid = /[0-9a-f]{8}-[0-9a-f]{4}-/;
    expect(stored('sign-in')).toContain('name="token"');
    expect(stored('sign-in')).not.toMatch(uuid);
    expect(stored('server')).toContain('sealedDeviceId');
    expect(stored('server')).not.toMatch(uuid);
  });

  // @scenario client-apps > Android app > Start on a phone without a network
  it('starts without a network, says so and keeps the sign-in', async () => {
    await stopApp();
    shell('cmd connectivity airplane-mode enable');
    await startApp();
    await appears('[data-testid="unreachable-retry"]');
    expect(await there(PASSWORD_FIELD)).toBe(false);
    await airplane(false);
    // By itself or by the button, whichever is first.
    await until('signed in', async () => {
      if (await signedIn()) return true;
      await page.evaluate(`document.querySelector('[data-testid="unreachable-retry"]')?.click()`);
      return undefined;
    });
  });

  // The rules for a transfer to a new device: test/androidApp.test.ts.
  // @scenario client-apps > Android app > Backup of the device
  it('gives nothing to a backup of the device', () => {
    shell('bmgr enable true');
    shell('bmgr transport com.android.localtransport/.LocalTransport');
    expect(shell(`bmgr backupnow ${PACKAGE}`)).toContain('Backup is not allowed');
  });

  it('keeps the sign-in when the interface is ended while it renews', async () => {
    const from = server.proxy.renewals.length;
    const held = server.proxy.holdRenewal('after');
    await renew();
    // The server has replaced the token, the app does not have the new one yet.
    await held.reached;
    shell('input keyevent KEYCODE_HOME');
    await sleep(1_000);
    page.close();
    shell(`kill -9 ${rendererPids().join(' ')}`);
    await sleep(1_000);
    held.release();
    await startApp();
    await untilSignedIn();
    // The token that is stored is the one that counts.
    await page.evaluate('anthologyProof.services().session.refresh()');
    expect(await signedIn()).toBe(true);
    const renewals = server.proxy.renewals.slice(from);
    expect(renewals.length).toBeGreaterThanOrEqual(2);
    expect(renewals.filter((r) => r.status !== 200)).toEqual([]);
    // Asked by the native part, not by the web view.
    expect(renewals.filter((r) => !r.agent.startsWith('okhttp/'))).toEqual([]);
  });

  it('keeps the sign-in when the app ends before the server hears of a renewal', async () => {
    const held = server.proxy.holdRenewal('before');
    await renew();
    await held.reached;
    // The one renewal under way is the held one.
    page.close();
    forceStop();
    held.release();
    await startApp();
    await untilSignedIn();
  });

  // The answer is lost: the app comes back with the token that the server has replaced.
  // @scenario users > Refresh token rotation > Answer lost
  it('keeps the sign-in when the app ends before it gets the answer to a renewal', async () => {
    const from = server.proxy.renewals.length;
    const held = server.proxy.holdRenewal('after');
    await renew();
    await held.reached;
    const before = stored('sign-in');
    page.close();
    forceStop();
    held.release();
    expect(stored('sign-in')).toBe(before);
    await startApp();
    await untilSignedIn();
    const renewals = server.proxy.renewals.slice(from);
    expect(renewals.length).toBeGreaterThanOrEqual(2);
    expect(renewals.filter((renewal) => renewal.status !== 200)).toEqual([]);
  });

  it('keeps the sign-in when the app ends before the interface hears of a renewal', async () => {
    const held = server.proxy.holdRenewal('after');
    await renew();
    await held.reached;
    const before = stored('sign-in');
    // The interface hears nothing from here on.
    stopRenderer();
    held.release();
    await until('the new token is stored', () => stored('sign-in') !== before || undefined);
    page.close();
    forceStop();
    stopped = [];
    await startApp();
    await untilSignedIn();
  });

  // Android 17 introduced the permission.
  // @scenario client-apps > Access to the local network > Server at home
  // @scenario client-apps > Access to the local network > Permission refused
  it.runIf(sdk >= 37)('asks for the local network, names a refusal and a withdrawal', async () => {
    const dialog = 'com.android.permissioncontroller:id/permission';
    await freshApp({ grant: false });
    await enterServer(APP_ADDRESS);
    await appears('[data-testid="local-network"]');
    // Explained first: the system has not asked yet.
    expect(focused()).toContain(PACKAGE);
    await page.click('[data-testid="local-network-allow"]');
    await tap(`${dialog}_deny_button`);
    await appears('[data-testid="local-network-refused"]');
    await page.click('[data-testid="local-network-settings"]');
    await until('the settings open', () => focused().includes('com.android.settings') || undefined);
    shell('input keyevent KEYCODE_BACK');

    await page.click('[data-testid="local-network-allow"]');
    await tap(`${dialog}_allow_button`);
    // A dialog that is still moving may miss the touch.
    await until('the dialog is gone', () => focused().includes(PACKAGE) || undefined, 5_000).catch(
      () => tap(`${dialog}_allow_button`),
    );
    await appears('[data-testid="server-confirm"]');
    await page.click('[data-testid="server-confirm"]');
    await reloaded();
    await typeSignIn();

    // Withdrawn, which ends the app.
    await ending(() => shell(`pm revoke ${PACKAGE} android.permission.ACCESS_LOCAL_NETWORK`));
    await startApp();
    await appears('[data-testid="local-network-allow"]');
    expect(await there(PASSWORD_FIELD)).toBe(false);
    grantLocalNetwork();
    await restartApp();
  });

  // @scenario client-apps > Android app > Own authority on Android
  it('connects over HTTPS once the authority of the operator is installed', async () => {
    const authority = await server.serveTls();
    try {
      await freshApp();
      await enterServer(APP_TLS_ADDRESS);
      await appears('[data-testid="server-problem"]');

      await stopApp();
      installAuthority(authority);
      await startApp();
      await appears(SERVER_FIELD);
      await enterServer(APP_TLS_ADDRESS);
      // Encrypted: no confirmation.
      await appears(PASSWORD_FIELD);
      await typeSignIn();
      await until(
        'the live connection is open',
        async () =>
          (await page.evaluate('anthologyProof.services().sync.connection.state')) === 'live' ||
          undefined,
      );
      // The record is JSON, which escapes the slashes.
      expect(stored('server')).toContain('https:');
      expect(stored('server')).toContain(APP_TLS_ADDRESS);
    } finally {
      removeAuthority(authority);
      await freshApp();
      await signIn();
    }
  });

  // @scenario client-apps > Updating the app from the server > Update on Android
  it('updates itself from the server over plain HTTP, and stays signed in', async () => {
    await signIn();
    await quiet();
    await server.release(newer(), offered('newer'));
    allowInstalls(true);
    await restartApp();
    await play(['Long FLAC']);
    await playsFrom(3);

    expect(server.positionMs()).toBeLessThan(2_000);
    await page.click('[data-testid="update-install"]');
    await questionShown();
    // The position was stored before the question, and the music stops only with the
    // installation.
    expect(server.positionMs()).toBeGreaterThan(2_000);
    expect(mediaSession().state).toBe('PLAYING');
    await agreeAndRestart(newer());

    expect(stored('server')).toContain(APP_ADDRESS);
    await until('the queue is shown', () =>
      snapshot().then((now) => (now.entry === null ? true : undefined)),
    );
    expect(server.queueAt()).toBe('Long FLAC');
  });

  // @scenario client-apps > Updating the app from the server > Update on Android
  it('updates itself from the server over HTTPS, and stays signed in', async () => {
    const authority = await server.serveTls();
    try {
      await freshApp();
      await stopApp();
      installAuthority(authority);
      await startApp();
      await appears(SERVER_FIELD);
      await enterServer(APP_TLS_ADDRESS);
      await appears(PASSWORD_FIELD);
      await typeSignIn();
      await server.release(newer(), offered('newer'));
      allowInstalls(true);
      await restartApp();

      await page.click('[data-testid="update-install"]');
      await questionShown();
      await agreeAndRestart(newer());

      expect(stored('server')).toContain(APP_TLS_ADDRESS);
    } finally {
      removeAuthority(authority);
      await endUpdate();
      await freshApp();
      await signIn();
    }
  });

  // @scenario client-apps > Updating the app from the server > Foreign or older package on Android
  // @scenario client-apps > Signed packages > Update that is not signed by the project
  // @scenario client-apps > Signed packages > Older package under a newer version number
  it('installs nothing of a foreign key, another package, another version or an older one', async () => {
    await signIn();
    const version = installedVersion();
    const announced = newer();
    const later = announced.replace(/^(\d+)\.(\d+)\..*$/, (_, a, b) => `${a}.${Number(b) + 1}.0`);
    allowInstalls(true);
    for (const [name, apk, says] of [
      ['another key', offered('foreign-key'), announced],
      ['another package', offered('other-package'), announced],
      ['another version than announced', offered('newer'), later],
      ['an older version', offered('installed'), announced],
    ] as const) {
      await server.release(says, apk);
      await restartApp();
      await page.click('[data-testid="update-install"]');
      await until(
        `${name} is refused`,
        async () =>
          /Prüfung nicht bestanden|failed the check/.test(await updateFailed()) || undefined,
        60_000,
      ).catch(async (error: unknown) => {
        console.log(`${name}: ${await updateFailed()}`);
        throw error;
      });
      // Nothing was shown to the system, nothing is installed, nothing is kept.
      expect(focused(), name).toContain(PACKAGE);
      expect(installedVersion(), name).toBe(version);
      expect(shell(`ls /data/data/${PACKAGE}/cache/update 2>/dev/null || true`), name).toBe('');
    }
  });

  // @scenario client-apps > Updating the app from the server > Not allowed to install apps
  it('explains the permission to install, opens the setting and goes on after it', async () => {
    await signIn();
    const version = installedVersion();
    await quiet();
    await server.release(newer(), offered('newer'));
    await restartApp();
    await play(['Long FLAC']);
    await playsFrom(3);

    await page.click('[data-testid="update-install"]');
    await appears('[data-testid="update-permission"]');
    expect(focused()).toContain(PACKAGE);
    await page.click('[data-testid="update-allow"]');
    await until('the settings open', () => focused().includes('com.android.settings') || undefined);
    // A switch up to Android 16, then a choice.
    await tapText(/^(allow from this source|always allow)$/i);
    shell('input keyevent KEYCODE_BACK');
    await until('the app is in front', () => inFront() === PACKAGE || undefined);
    await attach();

    await page.click('[data-testid="update-install"]');
    await questionShown();
    // Declined: no failure, and the music plays on.
    await tapText(/^cancel$/i);
    await until('the app is in front', () => inFront() === PACKAGE || undefined);
    await appears('[data-testid="update-install"]');
    await sleep(2_000);
    expect(await updateFailed()).toBe('');
    expect(await there('[data-testid="update-progress"]')).toBe(false);
    expect(installedVersion()).toBe(version);
    expect(mediaSession().state).toBe('PLAYING');

    // Left with Home and opened again: the system drops its question without an answer.
    await page.click('[data-testid="update-install"]');
    await questionShown();
    shell('input keyevent KEYCODE_HOME');
    await until('the question is gone', () => inFront() !== PACKAGE || undefined);
    shell(`am start -n ${PACKAGE}/.MainActivity`);
    await until('the app is in front', () => inFront() === PACKAGE || undefined);
    await appears('[data-testid="update-install"]');
    expect(await updateFailed()).toBe('');
    expect(installedVersion()).toBe(version);
  });

  // @scenario client-apps > Playback in the background > Lock screen
  it('shows title, artist, cover and the controls on the lock screen', async () => {
    await quiet();
    await play(QUEUE);
    await playsFrom(2);
    // The image of Android 35 starts with no lock screen at all.
    shell('locksettings set-disabled false');
    screenOff();
    await sleep(2_000);
    shell('input keyevent KEYCODE_WAKEUP');
    // The lock screen is up: not dismissed.
    expect(shell('dumpsys window')).toMatch(/mDreamingLockscreen=true|KeyguardShowing=true/i);

    expect(mediaSession()).toMatchObject({ state: 'PLAYING', title: 'Queue 1' });
    expect(shell('dumpsys media_session')).toContain('description=Queue 1, Proof');
    await until('the cover is shown', () => notification().cover || undefined);
    const shown = notification();
    expect(shown.visibility).toBe('PUBLIC');
    expect(shown.actions.join()).toMatch(/previous.*pause.*next/i);
    screenOn();
  });

  // @scenario client-apps > Playback in the background > Call
  it('pauses for a call and goes on after it', async () => {
    await quiet();
    await play(['Long FLAC']);
    await playsFrom(3);
    // A call takes the audio focus without saying for how long, and gives it back. The emulator
    // on GitHub has no radio that could ring, so the timer of the system's clock does the same
    // (a real call: docs/acceptance/checklist.md).
    await ringClock();
    expect(focusOnTop()).toContain('gain: GAIN_TRANSIENT ');
    await until('the music pauses', () => mediaSession().state !== 'PLAYING' || undefined, 20_000);
    await sleep(2_000);
    const during = (await player()).position;
    await sleep(5_000);
    expect((await player()).position).toBeCloseTo(during, 0);
    // The wish stays: it is not the user who paused.
    expect((await player()).wanted).toBe(true);

    shell(`am force-stop ${CLOCK}`);
    await shows('PLAYING', 'Long FLAC', 20_000);
    await playsFrom(during + 3);
  });

  // @scenario client-apps > Playback in the background > Call
  it('stays silent through a call when the network comes back during it', async () => {
    await quiet();
    await play(['Long FLAC', 'Queue 1']);
    await playsFrom(3);
    await airplane(true);
    await ringClock();
    await until('the music pauses', () => mediaSession().state !== 'PLAYING' || undefined, 20_000);
    const during = (await player()).position;
    // Longer than the address of the track is valid: the app asks for a new one when it can.
    await sleep(75_000);
    await airplane(false);
    await sleep(15_000);
    // Neither sound, nor the audio focus taken back from the other app, nor the wish given up.
    expect(focusOnTop()).toContain(`pack: ${CLOCK}`);
    expect(mediaSession().state).not.toBe('PLAYING');
    expect((await player()).position).toBeCloseTo(during, 0);
    expect((await player()).wanted).toBe(true);

    shell(`am force-stop ${CLOCK}`);
    await shows('PLAYING', 'Long FLAC', 20_000);
    await playsFrom(during + 3);
  });

  // @scenario client-apps > Playback in the background > Headphones unplugged
  it('pauses when the headphones go, and stays paused', async () => {
    await quiet();
    await play(['Long FLAC']);
    await playsFrom(3);
    // What the system sends when headphones are unplugged or disconnected; only root may.
    shell('am broadcast -a android.media.AUDIO_BECOMING_NOISY');
    await shows('PAUSED', 'Long FLAC');
    const paused = (await player()).position;
    await sleep(8_000);
    expect(mediaSession().state).toBe('PAUSED');
    expect((await player()).position).toBeCloseTo(paused, 0);
    expect((await player()).wanted).toBe(false);
  });

  // @scenario client-apps > Playback in the background > App swiped away
  it('stops when the app is swiped away, and offers to go on where it was', async () => {
    await quiet();
    await play(['Long FLAC']);
    await playsFrom(12);
    page.close();
    swipeAway();
    await silent(10_000);
    // The notification goes when the service stops, a moment after the player is empty.
    await until(
      'the controls are gone',
      () => notification().actions.length === 0 || undefined,
      10_000,
    );
    await until('the server knows', () => !server.playing() || undefined, 10_000);
    await sleep(5_000);
    expect(mediaSession().state).not.toBe('PLAYING');

    shell(`am start -n ${PACKAGE}/.MainActivity`);
    await attach();
    await signIn();
    await until('the queue is shown', async () =>
      (await page.evaluate<string | null>('anthologyProof.player().current?.title ?? null')) ===
      'Long FLAC'
        ? true
        : undefined,
    );
    const shown = await page.evaluate<{ playing: boolean; position: number }>(
      '({ playing: anthologyProof.player().playing, position: anthologyProof.player().positionMs / 1000 })',
    );
    expect(shown.playing).toBe(false);
    expect(shown.position).toBeGreaterThan(10);
    await store('play()');
    await playsFrom(shown.position + 2);
  });

  // @scenario client-apps > Playback in the background > Zone controlled from the phone
  it('plays nothing itself while it controls a zone, which plays on', async () => {
    await quiet();
    await play(QUEUE);
    await playsFrom(2);
    await page.click('[data-testid="output-picker"]');
    await page.click('[data-testid="output-zone-Wohnzimmer"]');

    await until('the zone plays', () => server.zonePlaying() || undefined);
    await silent(10_000);
    await until('no notification', () => notification().actions.length === 0 || undefined, 10_000);
    shell('input keyevent KEYCODE_HOME');
    await sleep(10_000);
    expect(['PLAYING', 'BUFFERING']).not.toContain(mediaSession().state);
    expect(server.zonePlaying()).toBe(true);
    shell(`am start -n ${PACKAGE}/.MainActivity`);
    await attach();
    await store('pause()');
  });

  const back = () => shell('input keyevent KEYCODE_BACK');
  const shown = (selector: string) =>
    page.evaluate<boolean>(`!!document.querySelector('${selector}')`);
  const appears = (selector: string) =>
    until(`"${selector}" appears`, async () => (await shown(selector)) || undefined);
  const disappears = (selector: string) =>
    until(`"${selector}" goes`, async () => !(await shown(selector)) || undefined);
  const path = () => page.evaluate<string>('location.pathname + location.hash');

  /** What a browser does with a link to the app. */
  const openLink = (server: string, code: string) =>
    shell(
      `am start -a android.intent.action.VIEW -c android.intent.category.BROWSABLE ` +
        `-d 'anthology://connect?server=${encodeURIComponent(server)}&code=${code}'`,
    );

  /** A web server of its own, which counts who connects. */
  async function elsewhere(port: number) {
    let connections = 0;
    const listener = createServer((socket) => {
      connections += 1;
      socket.end('HTTP/1.1 200 OK\r\nContent-Length: 4\r\n\r\nhere');
    });
    await new Promise<void>((resolve) => listener.listen(port, '0.0.0.0', resolve));
    return {
      address: `http://10.0.2.2:${port}`,
      connections: () => connections,
      close: () => listener.close(),
    };
  }

  // @scenario client-apps > Android app > Back
  it('closes what is open on Back, and at the first page leaves with the music playing', async () => {
    await quiet();
    await restartApp();
    await play(['Long FLAC']);
    await playsFrom(2);
    const first = await path();
    await page.click('[data-testid="nav-more"]');
    await appears('[data-testid="nav-more-menu"]');
    back();
    await disappears('[data-testid="nav-more-menu"]');

    // A dialog: the question of a link.
    openLink('http://10.0.2.2:8499', 'abc');
    await appears('[data-testid="connect-dialog"]');
    back();
    await disappears('[data-testid="connect-dialog"]');
    expect(await path()).toBe(first);
    expect(inFront()).toBe(PACKAGE);

    // One page further, and Back returns to it.
    await page.click('a[href$="/works"]');
    await until('the works', async () => (await path()) !== first || undefined);
    back();
    await until('the first page', async () => (await path()) === first || undefined);

    back();
    await until('the app is left', () => (inFront() !== PACKAGE ? true : undefined));
    await sleep(3_000);
    expect(mediaSession().state).toBe('PLAYING');
    shell(`am start -n ${PACKAGE}/.MainActivity`);
  });

  // @scenario client-apps > Connecting the app from the browser > Link of a foreign website
  it('contacts nothing for a link of another website that is declined', async () => {
    const foreign = await elsewhere(8495);
    try {
      openLink(foreign.address, 'abc');
      await appears('[data-testid="connect-dialog"]');
      expect(
        await page.evaluate<string>(
          `document.querySelector('[data-testid="connect-server"]').textContent.trim()`,
        ),
      ).toBe(foreign.address);
      await page.click('[data-testid="connect-cancel"]');
      await disappears('[data-testid="connect-dialog"]');

      // The same when the link starts the app.
      await stopApp();
      openLink(foreign.address, 'abc');
      await attach();
      await appears('[data-testid="connect-dialog"]');
      await page.click('[data-testid="connect-cancel"]');
      await sleep(3_000);

      expect(foreign.connections()).toBe(0);
      expect(await signedIn()).toBe(true);
    } finally {
      foreign.close();
    }
  });

  it('respects the keyboard, and connects with the code of a link', async () => {
    await page.click('[data-testid="nav-more"]');
    await page.click('[data-testid="nav-logout"]');
    await appears('input[autocomplete="current-password"]');
    // The emulator has a keyboard of its own, which would keep the on-screen one away.
    shell('settings put secure show_ime_with_hard_keyboard 1');
    const height = () => page.evaluate<number>('innerHeight');
    // Between the status bar and the navigation bar.
    const whole = await height();
    expect(whole).toBeLessThan(await page.evaluate<number>('screen.height'));
    const at = await page.evaluate<{ x: number; y: number; top: number }>(
      `(() => { const box = document.querySelector('input[autocomplete="current-password"]')
           .getBoundingClientRect();
         return { x: (box.x + box.width / 2) * devicePixelRatio,
                  y: (box.y + box.height / 2) * devicePixelRatio,
                  top: (screen.height - innerHeight) * devicePixelRatio / 2 }; })()`,
    );
    shell(`input tap ${Math.round(at.x)} ${Math.round(at.y + at.top)}`);
    await until('the keyboard takes its room', async () =>
      (await height()) < whole - 100 ? true : undefined,
    );
    back();
    await until('the keyboard is gone', async () => (await height()) === whole || undefined);

    openLink(`http://${APP_ADDRESS}`, await server.signInCode());
    await appears('[data-testid="connect-confirm"]');
    await page.click('[data-testid="connect-confirm"]');
    await sleep(2_000);
    await attach();
    await until('signed in', async () => (await signedIn()) || undefined);
    await appears('[data-testid="connect-done"]');
    await page.click('[data-testid="connect-done-close"]');
  });

  it("opens a web address in the system's browser and keeps its view", async () => {
    const foreign = await elsewhere(8496);
    try {
      const before = await path();
      await page.evaluate(
        `(() => { const a = document.createElement('a'); a.href = '${foreign.address}/page';
           a.target = '_blank'; a.rel = 'noopener'; document.body.append(a); a.click(); a.remove(); })()`,
      );
      await until('another app is in front', () => (inFront() !== PACKAGE ? true : undefined));
      // Nothing but a web address leaves the app.
      await until('the browser asks', () => foreign.connections() || undefined);
      shell(`am start -n ${PACKAGE}/.MainActivity`);
      await attach();
      expect(await path()).toBe(before);
    } finally {
      foreign.close();
    }
  });

  const downloads = () => shell('ls /sdcard/Download').split('\n').filter(Boolean);

  async function openAlbum(title: string): Promise<void> {
    await page.evaluate(`void (location.hash = '#/local/releases/${server.releaseOf(title)}')`);
    await appears('[data-testid="download-release"]');
  }

  const notice = () =>
    page.evaluate<string>(
      `document.querySelector('[data-testid="download-notice"]')?.textContent ?? ''`,
    );

  // @scenario client-apps > Saving files > Album as zip
  it('saves an album as zip where the user chooses, under the suggested name', async () => {
    shell('rm -f /sdcard/Download/*');
    await openAlbum('Long FLAC');
    await page.click('[data-testid="download-release"]');
    await tapText(/^save$/i);

    await until('the app says it is saved', async () => (await notice()) || undefined, 60_000);
    const files = downloads();
    expect(files).toHaveLength(1);
    expect(files[0]).toMatch(/Long flac.*\.zip$/i);
    expect(shell(`unzip -l '/sdcard/Download/${files[0]}'`)).toContain('.flac');
  });

  // @scenario client-apps > Saving files > Dialog cancelled
  it('saves nothing and reports nothing when the dialog is cancelled', async () => {
    shell('rm -f /sdcard/Download/*');
    await openAlbum('Long FLAC');
    await page.click('[data-testid="download-release"]');
    await until('the dialog', () => (inFront() !== PACKAGE ? true : undefined));
    // The first Back may only close the keyboard of the name's field.
    await until('the app is back', () => {
      if (inFront() === PACKAGE) return true;
      back();
      return undefined;
    });
    await sleep(3_000);

    expect(downloads()).toEqual([]);
    expect(await notice()).toBe('');
  });

  // @scenario client-apps > Saving files > Connection lost during a download
  it('reports a download that breaks off and leaves no file', async () => {
    shell('rm -f /sdcard/Download/*');
    await openAlbum('Noise 1');
    const pid = appPid();
    server.proxy.cutDownload = true;
    await page.click('[data-testid="download-release"]');
    await tapText(/^save$/i);

    await until('the app says something', async () => (await notice()) || undefined, 60_000);
    expect(server.proxy.cutDownload).toBe(false);
    expect(await notice()).toMatch(/nicht gespeichert werden|could not be saved/i);
    expect(downloads()).toEqual([]);
    // Android's downloads crashed when the file went too early, and took the app with them.
    await sleep(2_000);
    expect(appPid()).toBe(pid);
  });

  it('shows its components and the license texts that come with it', async () => {
    await page.evaluate(`void (location.hash = '#/settings')`);
    await page.click('[data-testid="about-licenses"]');
    const text = (part: string) =>
      page.evaluate<string>(
        `document.querySelector('[data-testid="about-licenses-${part}"]')?.textContent ?? ''`,
      );
    await until('the texts are read', async () =>
      (await text('texts')).includes('Apache License') ? true : undefined,
    );
    expect(await text('texts')).toContain('Third-party notices of the Anthology Android app');
    expect(await text('texts')).toContain('Copyright (c) 2014-present Evan You');
    expect(await text('app')).toContain('com.squareup.okhttp3:okhttp');
    await until('the server lists its own', async () =>
      (await text('server')).includes('fastapi') ? true : undefined,
    );
    back();
  });

  /** What the app keeps of its downloads, read from its private storage. */
  const offline = `/data/data/${PACKAGE}/files/offline`;
  const kept = <T>(pattern: string): T | null =>
    JSON.parse(shell(`cat ${offline}/*/${pattern} 2>/dev/null || echo null`)) as T | null;
  const order = () =>
    kept<{
      id: number;
      ended?: string;
      files: unknown[];
      failed: Record<string, string>;
    }>('order.json');

  interface Listed {
    tracks: Record<string, { stored?: string; wanted?: string }>;
    covers: string[];
  }

  const storedTracks = () =>
    Object.values(kept<Listed>('*.list.json')?.tracks ?? {}).filter((keys) => keys.stored).length;

  const mark = (release: string) =>
    page.evaluate<number>(
      `anthologyProof.services().api.PUT('/api/v1/offline/marks/{target_type}/{target_id}',
         { params: { path: { target_type: 'release', target_id: '${release}' } } })
         .then((answer) => answer.response.status)`,
    );

  /**
   * Mark two albums, stop the interface while the first answers are held, and let the downloads
   * go on, one file breaking off in the middle. Then every file is there. With `notified`, the
   * user has allowed notifications; else a system that asks for it shows none.
   */
  async function downloadsWhileStopped({ notified }: { notified: boolean }): Promise<void> {
    if (notified && sdk >= 33) shell(`pm grant ${PACKAGE} android.permission.POST_NOTIFICATIONS`);
    await quiet();
    const held = server.proxy.holdFiles();
    server.proxy.files.length = 0;
    // The long noise track is several megabytes.
    server.proxy.cutFileAbove = 1_000_000;
    try {
      expect(await mark(server.releaseOf('Queue 1'))).toBe(204);
      expect(await mark(server.releaseOf('Noise 1'))).toBe(204);
      await until('the order names both albums', () => order()?.files.length === 6 || undefined);
      await held.reached;
      if (notified) {
        // Beside the notification of playback, which an earlier case may have left.
        await until('the notification shows the progress and offers to stop', () =>
          shell('dumpsys notification --noredact')
            .split('NotificationRecord(')
            .slice(1)
            .some(
              (record) =>
                record.includes(`pkg=${PACKAGE}`) &&
                /"Stop" ->/.test(record) &&
                /Files: \d+ of \d+/.test(record),
            )
            ? true
            : undefined,
        );
      }
      await sleeping();
    } finally {
      held.release();
    }
    await until('the order is done', () => order()?.ended === 'done' || undefined, 240_000).catch(
      (error: unknown) => {
        // All there is to go on when a run on GitHub fails.
        console.log(JSON.stringify(order()?.failed), shell(`ls -l ${offline}/*/`));
        console.log(
          shell('dumpsys connectivity | grep -E "Active default network|NetworkAgentInfo\\{"'),
        );
        console.log(shell(`dumpsys jobscheduler | grep -B3 -A45 "JOB .*${PACKAGE}" | head -90`));
        console.log(shell('logcat -d -v time -s Anthology:V JobScheduler:V | tail -40'));
        throw error;
      },
    );

    const done = order()!;
    expect(done.failed).toEqual({});
    const list = kept<Listed>('*.list.json')!;
    const tracks = Object.values(list.tracks);
    expect(tracks).toHaveLength(6);
    for (const keys of tracks) expect(keys.stored).toBe(keys.wanted);
    const files = shell(`ls ${offline}/*/`).split('\n');
    for (const keys of tracks) expect(files).toContain(keys.stored);
    expect(list.covers.length).toBeGreaterThan(0);
    for (const cover of list.covers) expect(files).toContain(cover);
    expect(files.filter((name) => name.endsWith('.part'))).toEqual([]);
    // The file that broke off went on where it stopped.
    expect(server.proxy.cutFileAbove).toBeNull();
    const resumed = server.proxy.files.filter((request) => request.status === 206);
    expect(resumed.map((request) => request.range)).toEqual([
      expect.stringMatching(/^bytes=\d+-$/),
    ]);

    // The interface, back again, takes the result and orders nothing that is there.
    continueRenderer();
    screenOn();
    await attach();
    await sleep(5_000);
    expect(order()!.files.length === 0 || order()!.id === done.id).toBe(true);
    // The web view gets a cover from the store and nothing else.
    const answered = (name: string) =>
      page.evaluate<number>(`fetch('/_offline/${name}').then((answer) => answer.status)`);
    expect(await answered(list.covers[0]!)).toBe(200);
    expect(await answered('order.json')).toBe(404);
  }

  // Forgotten with the app's data: offline content would change how the other cases behave.
  async function forgetDownloads(): Promise<void> {
    server.proxy.cutFileAbove = null;
    continueRenderer();
    screenOn();
    await airplane(false);
    await freshApp();
    await signIn();
  }

  // @scenario offline > Downloading in the background > Connection breaks
  it('downloads marked albums over HTTP while the interface is stopped', async () => {
    await signIn();
    try {
      await downloadsWhileStopped({ notified: true });
    } finally {
      await forgetDownloads();
    }
  });

  // @scenario offline > Downloading in the background > Notifications not allowed
  it('downloads marked albums over HTTPS with the authority of the operator', async () => {
    const authority = await server.serveTls();
    try {
      await freshApp();
      await stopApp();
      installAuthority(authority);
      await startApp();
      await appears(SERVER_FIELD);
      await enterServer(APP_TLS_ADDRESS);
      await appears(PASSWORD_FIELD);
      await typeSignIn();
      // Only a system with the permission can refuse it.
      await downloadsWhileStopped({ notified: sdk < 33 });
      expect(stored('server')).toContain('https:');
    } finally {
      removeAuthority(authority);
      await forgetDownloads();
    }
  });

  /** Mark the three albums of the queue and wait for their twelve tracks. */
  async function storeQueue(): Promise<void> {
    await signIn();
    await quiet();
    for (const title of ['Queue 1', 'Queue 2', 'Queue 3']) {
      expect(await mark(server.releaseOf(title))).toBe(204);
    }
    await until('the twelve tracks are stored', () => storedTracks() === 12 || undefined, 240_000);
    server.proxy.files.length = 0;
  }

  /** What the native store says of the current order. */
  const orderState = () =>
    page.evaluate<{
      state?: { active: boolean; waiting: boolean; stopped: boolean; ended: string | null };
    }>('Capacitor.Plugins.Offline.orderState()');

  const appAlone = () =>
    until('the player is alone', async () => (await snapshot()).alone || undefined, 60_000);

  const allowNotifications = () => {
    if (sdk >= 33) shell(`pm grant ${PACKAGE} android.permission.POST_NOTIFICATIONS`);
  };

  /** Two tracks between the stored ones are only on the server. */
  const MIXED = [...TWELVE.slice(0, 2), 'Long FLAC', ...TWELVE.slice(2)];

  const noticed = () => there('[data-testid="offline-notice"]');

  const untilOffline = () =>
    until('the interface is offline', async () => (await noticed()) || undefined, 60_000);

  const open = (path: string) => page.evaluate(`void (location.hash = '#${path}')`);

  /** The requests for music; the interface fetches covers of its own. */
  const audio = () => server.proxy.files.filter(({ path }) => !path.includes('/media/images'));

  const ownQueue = () =>
    page.evaluate<{ id: string; title: string }[]>(
      'anthologyProof.player().ownEntries.map(({ id, track }) => ({ id, title: track.title }))',
    );

  const shownTitles = () =>
    page.evaluate<string[]>(
      `[...document.querySelectorAll('.queue-panel__title')].map((e) => e.textContent.trim())`,
    );

  const queueShows = (titles: string[]) =>
    until(
      `the queue shows ${titles.join(', ')}`,
      async () => (await shownTitles()).join() === titles.join() || undefined,
    );

  // @scenario playback > Playback on this device > Stored and streamed tracks in one queue
  it('plays stored and streamed tracks in the order of the queue', async () => {
    try {
      await signIn();
      await quiet();
      // Four of the twelve: 1, 4, 7 and 10.
      expect(await mark(server.releaseOf('Queue 1'))).toBe(204);
      await until('the album is stored', () => storedTracks() === 4 || undefined, 120_000);
      server.proxy.files.length = 0;
      await queuePlays(undefined, ['Queue 1', 'Queue 2', 'Queue 4', 'Queue 3']);
      // Only the two others came from the server.
      expect(new Set(audio().map(({ path }) => path.split('?')[0])).size).toBe(2);
    } finally {
      await forgetDownloads();
    }
  });

  // @scenario offline > Playing without a connection > Album without a connection
  // @scenario offline > Return to the server > Connection returns while playing
  it('starts and changes a queue without a connection, and hands it over', async () => {
    try {
      await storeQueue();
      const before = server.plays().length;
      await airplane(true);
      await untilOffline();
      await play(['Queue 1', 'Queue 2', 'Queue 3', 'Queue 4']);
      await playsFrom(1);
      await page.click('[data-testid="player-queue"]');
      await queueShows(['Queue 1', 'Queue 2', 'Queue 3', 'Queue 4']);

      const entry = async (title: string) =>
        (await ownQueue()).find((found) => found.title === title)!.id;
      expect(await entry('Queue 1')).toMatch(/^local-/);
      await page.click(`[data-testid="queue-remove-${await entry('Queue 3')}"]`);
      await queueShows(['Queue 1', 'Queue 2', 'Queue 4']);
      await store(`enqueue('append', ${JSON.stringify([ids['Queue 7']])})`);
      await queueShows(['Queue 1', 'Queue 2', 'Queue 4', 'Queue 7']);
      await page.click(`[data-testid="queue-entry-${await entry('Queue 4')}"] .queue-panel__play`);
      await shows('PLAYING', 'Queue 4');
      await until('its play is counted', async () => (await snapshot()).unsentPlays || undefined);

      await airplane(false);
      await until(
        'the server has the queue of the app',
        () => server.queueAt() === 'Queue 4' || undefined,
        60_000,
      );
      expect(server.queueTitles()).toEqual(['Queue 1', 'Queue 2', 'Queue 4', 'Queue 7']);
      expect(server.plays().slice(before)).toEqual(['Queue 4']);
      // The panel is the server's again, and its entries can be chosen.
      await until(
        'the interface is connected',
        async () => !(await noticed()) || undefined,
        60_000,
      );
      await queueShows(['Queue 1', 'Queue 2', 'Queue 4', 'Queue 7']);
      expect(
        await page.evaluate<number>(
          `document.querySelectorAll('[data-testid^="queue-entry-local-"]').length`,
        ),
      ).toBe(0);
      await page.click('.queue-panel__play');
      await until('the server is at the chosen entry', () =>
        server.queueAt() === 'Queue 1' ? true : undefined,
      );
      await shows('PLAYING', 'Queue 1');
    } finally {
      await forgetDownloads();
    }
  });

  // @scenario offline > Playing without a connection > Restart without a connection
  it('shows the track at its position, paused, after a restart without a connection', async () => {
    try {
      await signIn();
      await quiet();
      expect(await mark(server.releaseOf('Long FLAC'))).toBe(204);
      await until('the track is stored', () => storedTracks() === 1 || undefined, 120_000);
      await play(['Long FLAC', 'Queue 2']);
      await playsFrom(2);
      await airplane(true);
      await appAlone();
      // The player keeps its position every fifteen seconds, and nobody tells it of this end.
      await playsFrom(22, 60_000);
      await stopApp();
      await startApp();
      await until(
        'the player bar shows the track',
        async () =>
          (await page.evaluate<boolean>(
            `document.querySelector('[data-testid="player-title"]')?.textContent === 'Long FLAC'`,
          )) || undefined,
        60_000,
      );
      const shown = await player();
      expect(shown.title).toBe('Long FLAC');
      expect(shown.wanted).toBe(false);
      expect(shown.position).toBeGreaterThan(5);
      await page.click('[data-testid="player-toggle"]');
      await playsFrom(shown.position + 1);
      await shows('PLAYING', 'Long FLAC');
    } finally {
      await forgetDownloads();
    }
  });

  // @scenario offline > Plays and favorites without a connection > Listening on a train
  // @scenario offline > Playing without a connection > Connection lost with the screen off
  // @scenario offline > Return to the server > Return with the screen off
  // @scenario offline > Return to the server > Queue with tracks that are not stored
  it('plays ten stored tracks alone in a mixed queue and hands everything back', async () => {
    try {
      await storeQueue();
      const { before, since } = await queueAsleep(MIXED);
      await airplane(true);
      // Past the track that is not stored: ten of the twelve stored ones without the server.
      await shows('PLAYING', 'Queue 11', 400_000);
      expect(server.plays().length).toBe(before);
      await airplane(false);
      await counted(before, TWELVE, since);
      // Stored tracks were never fetched for playing; covers may be.
      expect(audio()).toEqual([]);

      const times = server
        .history()
        .slice(before)
        .map((play) => play.playedAt);
      expect(times).toHaveLength(12);
      expect(times[0]).toBeGreaterThan(since);
      expect(times.at(-1)).toBeLessThan(Date.now());
      // Each at the time it was counted, not at the time of the return.
      for (let i = 1; i < 10; i += 1) expect(times[i]! - times[i - 1]!).toBeGreaterThan(10_000);
      expect(server.queueTitles()).toEqual(MIXED);
      await wake(since);
    } finally {
      await forgetDownloads();
    }
  });

  // @scenario offline > Plays and favorites without a connection > App ended by the system
  it('keeps plays and queue when the system ends the app without a connection', async () => {
    try {
      await storeQueue();
      const before = server.plays().length;
      await play(QUEUE);
      await playsFrom(2);
      await airplane(true);
      await appAlone();
      await shows('PLAYING', 'Queue 2', 60_000);
      await playsFrom(4);
      expect((await snapshot()).unsentPlays).toBe(1);
      const pid = appPid();
      await ending(() => shell(`kill -9 ${pid}`));
      expect(server.plays().length).toBe(before);

      await airplane(false);
      await startApp();
      await untilSignedIn();
      await until('the play of before arrives', () =>
        server.plays().length > before ? true : undefined,
      );
      await until('the queue of the app is on the server, paused', () =>
        server.queueAt() === 'Queue 2' && !server.playing() ? true : undefined,
      );
      expect(server.plays().slice(before)).toEqual(['Queue 1']);
      expect(server.positionMs()).toBeGreaterThan(0);
      expect(server.queueTitles()).toEqual(QUEUE);
    } finally {
      await forgetDownloads();
    }
  });

  // @scenario offline > Return to the server > Return after days
  it('plays on with a ticket that has expired, until the interface brings one', async () => {
    try {
      await storeQueue();
      const before = server.plays().length;
      await play(QUEUE);
      await playsFrom(2);
      await airplane(true);
      await appAlone();
      await sleeping();
      server.proxy.expireTickets();
      const refused = server.proxy.refusedTickets;
      await airplane(false);
      await until(
        'the return is refused',
        () => server.proxy.refusedTickets > refused || undefined,
        60_000,
      );
      await shows('PLAYING', 'Queue 2', 60_000);
      expect(server.plays().length).toBe(before);
      continueRenderer();
      screenOn();
      await attach();
      await until(
        'the plays arrive with a new ticket',
        () => server.plays().length > before || undefined,
        90_000,
      );
      expect(server.plays().slice(before, before + 1)).toEqual(['Queue 1']);
      expect((await snapshot()).needsTicket).toBe(false);
    } finally {
      await forgetDownloads();
    }
  });

  // @scenario offline > Metered connections > Hotspot
  it('waits with its downloads while the Wi-Fi is metered', async () => {
    try {
      await signIn();
      await quiet();
      server.proxy.files.length = 0;
      const held = server.proxy.holdFiles();
      let waiting: number;
      try {
        expect(await mark(server.releaseOf('Noise 1'))).toBe(204);
        await held.reached;
        metered(true);
        await until('the order waits', async () => {
          const { state } = await orderState();
          return (state?.waiting && !state.active) || undefined;
        });
        waiting = Date.now();
      } finally {
        held.release();
      }
      // Nothing is to happen: there is no state to wait for.
      await sleep(15_000);
      expect(audio().filter(({ at }) => at > waiting)).toEqual([]);
      expect(order()!.ended).toBeFalsy();
      metered(false);
      await until('the order is done', () => order()?.ended === 'done' || undefined, 240_000);
      expect(order()!.failed).toEqual({});
    } finally {
      metered(false);
      await forgetDownloads();
    }
  });

  // @scenario offline > Metered connections > Marked on the way
  // @scenario offline > Metered connections > Mobile data allowed
  it('says that an album waits for Wi-Fi, and loads it once that is not asked for', async () => {
    try {
      await signIn();
      await quiet();
      server.proxy.files.length = 0;
      // For the app the same as mobile data, which not every emulator has.
      metered(true);
      const album = server.releaseOf('Queue 1');
      await open(`/local/releases/${album}`);
      await page.click(`[data-testid="offline-toggle-${album}"]`);
      // The first mark asks whether the app may show notifications.
      if (sdk >= 33) await tapText(/^allow$/i);
      await until(
        'the album waits for Wi-Fi',
        async () =>
          /WLAN|Wi-Fi/.test(
            await page.evaluate<string>(
              `document.querySelector('[data-testid="offline-status-${album}"]')?.textContent ?? ''`,
            ),
          ) || undefined,
      );
      // Nothing is to happen: there is no state to wait for.
      await sleep(10_000);
      expect(audio()).toEqual([]);

      await open('/settings');
      await page.click('[data-testid="offline-wifi-only"]:not(:disabled)');
      await page.click('[data-testid="offline-save"]');
      await until('the order is done', () => order()?.ended === 'done' || undefined, 120_000);
      expect(order()!.failed).toEqual({});
      expect(audio().length).toBeGreaterThanOrEqual(4);
    } finally {
      metered(false);
      await forgetDownloads();
    }
  });

  // @scenario offline > Downloading in the background > Download stopped from the notification
  it('stops the download from the notification and goes on when asked or started anew', async () => {
    try {
      await signIn();
      await quiet();
      allowNotifications();
      const markAndStop = async (title: string, complete: number) => {
        const held = server.proxy.holdFiles();
        try {
          expect(await mark(server.releaseOf(title))).toBe(204);
          await held.reached;
          const marks = server.markCount();
          const stopped = async () => {
            const { state } = await orderState();
            return (state?.stopped && !state.active) || undefined;
          };
          // The notification may move between the look at the screen and the touch.
          await until(
            'the order is stopped',
            async () => {
              if (await stopped()) return true;
              shell('cmd statusbar expand-notifications');
              await tapText(/^stop$/i);
              return until('the touch stops the order', stopped, 5_000);
            },
            90_000,
          );
          // What was complete stays, and so do the marks.
          expect(storedTracks()).toBe(complete);
          expect(server.markCount()).toBe(marks);
        } finally {
          shell('cmd statusbar collapse');
          held.release();
        }
      };
      expect(await mark(server.releaseOf('Queue 1'))).toBe(204);
      await until('the first album is there', () => storedTracks() === 4 || undefined, 120_000);

      await markAndStop('Noise 1', 4);
      await open('/offline');
      await appears('[data-testid="offline-downloads"]');
      // The button waits while the app reads the marks.
      await until('the order goes on', async () => {
        await page.click('[data-testid="offline-sync-now"]');
        return (await orderState()).state?.stopped ? undefined : true;
      });
      await until('"Sync now" goes on', () => storedTracks() === 6 || undefined, 240_000);

      await markAndStop('Long FLAC', 6);
      await restartApp();
      await until('the next start goes on', () => storedTracks() === 7 || undefined, 240_000);
    } finally {
      await forgetDownloads();
    }
  });

  // @scenario offline > Downloading in the background > Screen off during a download
  it('goes on downloading a playlist with the screen off and shows how far it is', async () => {
    try {
      await signIn();
      await quiet();
      allowNotifications();
      const playlist = await server.playlist(['Queue 2', 'Queue 5', 'Noise 1']);
      const held = server.proxy.holdFiles();
      try {
        const status = await page.evaluate<number>(
          `anthologyProof.services().api.PUT('/api/v1/offline/marks/{target_type}/{target_id}',
             { params: { path: { target_type: 'playlist', target_id: '${playlist}' } } })
             .then((answer) => answer.response.status)`,
        );
        expect(status).toBe(204);
        await held.reached;
        await sleeping();
        await until('the notification shows the progress', () =>
          /Files: \d+ of \d+/.test(shell('dumpsys notification --noredact')) ? true : undefined,
        );
      } finally {
        held.release();
      }
      await until('the order is done', () => order()?.ended === 'done' || undefined, 240_000);
      expect(order()!.failed).toEqual({});
      const list = kept<Listed>('*.list.json')!;
      expect(Object.values(list.tracks).filter((keys) => keys.stored)).toHaveLength(3);
    } finally {
      await forgetDownloads();
    }
  });

  // Last: the app is signed out afterwards.
  // @scenario playback > Access of the app's player > Device signed out
  it('ends the music when the device is signed out elsewhere', async () => {
    const { before, since } = await queueAsleep(TWELVE);
    await sleep(10_000);
    const from = Date.now();
    await server.signAppOut();
    const signedOutAt = server.queueAt();
    // The playing track and the loaded next one at most, 25 s each.
    await silent(60_000);
    await sleep(30_000);
    expect(['PLAYING', 'BUFFERING']).not.toContain(mediaSession().state);
    console.log(`signed out at ${signedOutAt}; system: ${JSON.stringify(mediaSession())}`);
    expect(server.plays().length - before).toBeLessThanOrEqual(1);
    // The server rejects the player's access from then on.
    const asked = server.proxy.progress.filter((request) => request.at > from + 5_000);
    expect(asked.length).toBeGreaterThan(0);
    expect(asked.filter((request) => request.status !== 401)).toEqual([]);
    await wake(since, { stillSignedIn: false });
    // The interface learns it with its first request, which takes a moment after waking up.
    await until(
      'the interface is signed out',
      async () =>
        (await page.evaluate<boolean>('!anthologyProof.services().session.signedIn')) || undefined,
      60_000,
    );
  });
});
