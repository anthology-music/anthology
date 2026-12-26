/**
 * The built desktop app, driven by WebDriver (tauri-driver and WebKitWebDriver), against the
 * real server on SQLite with generated media. The steps build on each other. The window is
 * closed and looked at through the X server (window.py). Offline content is tested through a
 * proxy that can break off (breakableProxy.ts).
 */
import { type ChildProcess, execFileSync, spawn } from 'node:child_process';
import {
  cpSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  statfsSync,
  statSync,
  symlinkSync,
  writeFileSync,
} from 'node:fs';
import { networkInterfaces, tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';

import { Builder, By, Capabilities, type WebDriver, type WebElement } from 'selenium-webdriver';
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest';

import { breakableProxy } from './breakableProxy';

const ROOT = fileURLToPath(new URL('../../../', import.meta.url));
const APP =
  process.env.ANTHOLOGY_DESKTOP_APP ?? join(ROOT, 'client/src-tauri/target/release/anthology');
const SERVER_PORT = Number(process.env.ANTHOLOGY_E2E_SERVER_PORT ?? 8490);
const DRIVER_PORT = 4444;
const ADMIN = { name: 'Lukas', username: 'lukas', password: 'correct horse battery' };
const WAIT_MS = 30_000;
const WINDOW_TOOL = fileURLToPath(new URL('window.py', import.meta.url));
const RESULTS =
  process.env.ANTHOLOGY_E2E_DESKTOP_RESULTS ?? join(ROOT, 'client/test-results/desktop');

/** An address of this computer that is not loopback, as of a server in the home network. */
function lanAddress(): string {
  const found = Object.values(networkInterfaces())
    .flatMap((addresses) => addresses ?? [])
    .find((address) => address.family === 'IPv4' && !address.internal);
  if (!found) throw new Error('only loopback found: a server in the home network needs more');
  return found.address;
}

const folder = mkdtempSync(join(tmpdir(), 'anthology-desktop-e2e-'));
const host = `${lanAddress()}:${SERVER_PORT}`;
const serverUrl = `http://${host}`;
const loopback = `http://127.0.0.1:${SERVER_PORT}`;
/** Where the app keeps `server.json`. */
const configFile = join(folder, 'config', 'io.github.anthology-music.anthology', 'server.json');

const serverEnvironment = {
  ...process.env,
  ANTHOLOGY_DATA_DIR: join(folder, 'server'),
  ANTHOLOGY_IMPORT_ROOTS: join(folder, 'imports'),
  // Never reach the real MusicBrainz or search the network for speakers.
  ANTHOLOGY_MUSICBRAINZ_PUBLIC_URL: 'http://127.0.0.1:9',
  ANTHOLOGY_OUTPUT_DISCOVERY: 'false',
};

function inServer(args: string[]): void {
  execFileSync('uv', ['run', '--frozen', ...args], {
    cwd: join(ROOT, 'server'),
    env: serverEnvironment,
    stdio: 'inherit',
  });
}

/** Its own process group, so that stopping it also stops what `uv run` started. */
function start(command: string, args: string[], cwd: string, env: NodeJS.ProcessEnv): ChildProcess {
  return spawn(command, args, { cwd, env, stdio: 'inherit', detached: true });
}

/** Ends the whole group and waits for it: `uv run` may end before the server it started. */
async function stop(child: ChildProcess | undefined): Promise<void> {
  const group = child?.pid;
  if (!group) return;
  const signal = (name: NodeJS.Signals | 0): boolean => {
    try {
      process.kill(-group, name);
      return true;
    } catch {
      return false; // No process of the group is left.
    }
  };
  signal('SIGTERM');
  const hard = Date.now() + 10_000;
  // A group of zombies nobody reaps still counts: give up on it in the end.
  while (signal(0) && Date.now() < hard + 10_000) {
    if (Date.now() > hard) signal('SIGKILL');
    await sleep(100);
  }
}

async function until<T>(what: string, attempt: () => Promise<T | undefined>): Promise<T> {
  const deadline = Date.now() + WAIT_MS;
  let last: unknown;
  while (Date.now() < deadline) {
    try {
      const found = await attempt();
      if (found !== undefined) return found;
    } catch (error) {
      // The page is being loaded afresh, or the server is still starting.
      last = error;
    }
    await sleep(200);
  }
  throw new Error(`timed out: ${what} (last: ${String(last)})`, { cause: last });
}

let server: ChildProcess | undefined;

async function startServer(): Promise<void> {
  server = start(
    'uv',
    [
      'run',
      '--frozen',
      'uvicorn',
      'anthology.api.app:create_app',
      '--factory',
      '--host',
      '0.0.0.0',
      '--port',
      String(SERVER_PORT),
      '--log-level',
      'warning',
    ],
    join(ROOT, 'server'),
    serverEnvironment,
  );
  await until('the server is ready', async () =>
    (await fetch(`${loopback}/api/v1/ready`)).ok ? true : undefined,
  );
}

async function api<T>(path: string, body?: unknown, token?: string): Promise<T> {
  const headers: Record<string, string> = token ? { Authorization: `Bearer ${token}` } : {};
  const request: RequestInit = { headers };
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    request.method = 'POST';
    request.body = JSON.stringify(body);
  }
  const response = await fetch(`${loopback}/api/v1${path}`, request);
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return (await response.json()) as T;
}

/** The admin and one imported album of generated tones, through the API. */
async function seed(): Promise<void> {
  const { access_token: token } = await api<{ access_token: string }>('/setup', {
    username: ADMIN.username,
    display_name: ADMIN.name,
    password: ADMIN.password,
    device: { name: 'Seed', type: 'web', platform: 'test' },
  });
  const { folders } = await api<{ folders: { path: string }[] }>(
    '/library-import/folders',
    undefined,
    token,
  );
  const { import_id: id } = await api<{ import_id: string }>(
    '/library-imports',
    { path: folders[0]!.path },
    token,
  );
  // Confirmation is refused while the folder is still being scanned.
  await until('the scan is reported', async () => {
    await api(`/library-imports/${id}/confirm`, {}, token);
    return true;
  });
}

let driver: WebDriver | undefined;
let tauriDriver: ChildProcess | undefined;

async function launch(): Promise<void> {
  const capabilities = new Capabilities();
  capabilities.setBrowserName('wry');
  capabilities.set('tauri:options', { application: APP });
  driver = await new Builder()
    .usingServer(`http://127.0.0.1:${DRIVER_PORT}`)
    .withCapabilities(capabilities)
    .build();
}

async function quit(): Promise<void> {
  await driver?.quit();
  driver = undefined;
}

async function clickAlbum(title: string): Promise<void> {
  const album = By.xpath(
    `//a[starts-with(@data-testid, "release-")][.//span[normalize-space() = "${title}"]]`,
  );
  await until(`the album "${title}" is clicked`, async () => {
    await driver!.findElement(album).click();
    return true;
  });
}

/** The first displayed element of the selector, once there is one. */
function find(css: string): Promise<WebElement> {
  return until(`"${css}" is shown`, async () => {
    for (const element of await driver!.findElements(By.css(css))) {
      if (await element.isDisplayed()) return element;
    }
    return undefined;
  });
}

/**
 * Scroll to the element and wait until it stays in its place: sections that load later push it
 * away, and WebDriver would click where it was.
 */
async function standing(css: string, element: WebElement): Promise<void> {
  let before: string | undefined;
  await until(`"${css}" stands still`, async () => {
    // To the middle: WebDriver scrolls only until the element shows, behind the player bar.
    const place = await driver!.executeScript<string>(
      `arguments[0].scrollIntoView({ block: 'center' });
       const { x, y } = arguments[0].getBoundingClientRect();
       return [x, y, arguments[0].offsetTop, document.documentElement.scrollHeight].join();`,
      element,
    );
    if (place === before) return true;
    before = place;
    return undefined;
  });
}

async function click(css: string): Promise<void> {
  await until(`"${css}" is clicked`, async () => {
    const element = await find(css);
    await standing(css, element);
    await element.click();
    return true;
  });
}

async function type(css: string, text: string): Promise<void> {
  await (await find(css)).sendKeys(text);
}

function text(css: string, expected: RegExp): Promise<string> {
  let read = '';
  return until(`"${css}" reads ${expected}`, async () => {
    read = await (await find(css)).getText();
    return expected.test(read) ? read : undefined;
  }).catch((error: unknown) => {
    throw new Error(`it reads "${read}"`, { cause: error });
  });
}

/** The player's title, as the page holds it: WebDriver reads a shortened one as empty. */
function playing(title: string): Promise<true> {
  return until(`"${title}" is the track of the player`, async () => {
    const read = await driver!.executeScript<string>(
      `return document.querySelector('[data-testid="player-title"]')?.textContent?.trim() ?? ''`,
    );
    return read === title ? true : undefined;
  });
}

async function shown(css: string): Promise<boolean> {
  return (await driver!.findElements(By.css(css))).length > 0;
}

/** `"visible"`, `"hidden"` or `"none"`; several windows are listed. */
function windowState(): string {
  return execFileSync('python3', [WINDOW_TOOL, 'state'], { encoding: 'utf8' }).trim();
}

/** As the window's close button does it. */
function closeWindow(): void {
  execFileSync('python3', [WINDOW_TOOL, 'close'], { stdio: 'inherit' });
}

function windowBecomes(state: string): Promise<true> {
  return until(`the window is ${state}`, () =>
    Promise.resolve(windowState() === state ? true : undefined),
  );
}

/** The app as tauri-driver starts it, in the same folders and session. */
const appEnvironment = {
  ...process.env,
  XDG_CONFIG_HOME: join(folder, 'config'),
  XDG_CACHE_HOME: join(folder, 'cache'),
};

/** Starts the app once more; resolves with the exit code of that second process. */
function secondStart(...args: string[]): Promise<number | null> {
  return new Promise((resolve, reject) => {
    const second = spawn(APP, args, { env: appEnvironment, stdio: 'inherit' });
    const timer = setTimeout(() => {
      second.kill('SIGKILL');
      reject(new Error('the second app keeps running'));
    }, WAIT_MS);
    second.on('exit', (code) => {
      clearTimeout(timer);
      resolve(code);
    });
    second.on('error', reject);
  });
}

function storedServer(): string | undefined {
  if (!existsSync(configFile)) return undefined;
  return (JSON.parse(readFileSync(configFile, 'utf8')) as { server?: string }).server;
}

/** Signed in: the library with the imported album. */
const ALBUM = '[role="listitem"] [data-testid^="release-"]';
const PASSWORD = 'input[autocomplete="current-password"]';

describe('desktop app', () => {
  beforeAll(async () => {
    if (!existsSync(APP)) throw new Error(`no app at ${APP}: build it first (tauri build)`);
    mkdirSync(join(folder, 'imports'), { recursive: true });
    execFileSync('python3', [
      join(ROOT, 'client/e2e/import-folder.py'),
      join(folder, 'imports', 'album'),
    ]);
    inServer(['alembic', 'upgrade', 'head']);
    await startServer();
    await seed();
    // The app gets folders of its own; tauri-driver hands its environment on to it.
    tauriDriver = start('tauri-driver', ['--port', String(DRIVER_PORT)], folder, appEnvironment);
    await until('tauri-driver is ready', async () =>
      (await fetch(`http://127.0.0.1:${DRIVER_PORT}/status`)).ok ? true : undefined,
    );
  });

  // What the window showed when a step failed.
  afterEach(async ({ task }) => {
    if (task.result?.state !== 'fail' || !driver) return;
    const page = await driver
      .executeScript<string>("return location.hash + ' ' + document.body.innerText")
      .catch((error: unknown) => `the window does not answer: ${String(error)}`);
    console.log(`--- the window after "${task.name}"\n${page}`);
    mkdirSync(RESULTS, { recursive: true });
    const image = await driver.takeScreenshot().catch(() => undefined);
    if (image) writeFileSync(join(RESULTS, 'failure.png'), image, 'base64');
  });

  afterAll(async () => {
    await quit().catch(() => undefined);
    await stop(tauriDriver);
    await stop(server);
    rmSync(folder, { recursive: true, force: true });
  });

  // @scenario client-apps > Choosing the server > Server in the home network
  it('uses a server without encryption only after the confirmation', async () => {
    await launch();
    // Without a scheme, as a user types it: HTTPS is tried first.
    await type('[data-testid="server-address"]', host);
    await click('button[type="submit"]');
    await text('[data-testid="server-insecure"]', new RegExp(host.replaceAll('.', '\\.')));
    expect(storedServer()).toBeUndefined();
    expect(await shown(PASSWORD)).toBe(false);

    await click('[data-testid="server-confirm"]');
    await find(PASSWORD);
    expect(storedServer()).toBe(serverUrl);
  });

  // @scenario users > Origins of the apps > Desktop app
  it('signs in and reads the library', async () => {
    await type('input[autocomplete="username"]', ADMIN.username);
    await type(PASSWORD, ADMIN.password);
    await click('button[type="submit"]');
    await find(ALBUM);
  });

  it('plays an album', async () => {
    // The album with two tracks: the next test needs a following entry.
    await clickAlbum('Kassette 1985');
    await click('[data-testid="play-release"]');
    await find('[data-testid="player-title"]');
    // The web engine plays the original: the position moves.
    await text('[data-testid="player-position"]', /^0:0[1-9]$/);
  });

  // @scenario client-apps > Playback with a closed window > Closing during playback
  it('plays the following entry with a closed window', async () => {
    await playing('Frühling');
    closeWindow();
    await windowBecomes('hidden');
    // The end of a track, the next entry and its audio: all without a visible window.
    await playing('Sommer');
    await text('[data-testid="player-position"]', /^0:0[1-9]$/);
    expect(windowState()).toBe('hidden');
  });

  // @scenario client-apps > Playback with a closed window > Playback ends while the window is hidden
  // @scenario client-apps > One running app > Second start
  it('stays when the queue ends and is shown by a second start', async () => {
    await until('the queue ends', async () => {
      const button = await driver!.findElement(By.css('[data-testid="player-toggle"]'));
      return /^(Abspielen|Play)$/.test((await button.getAttribute('aria-label')) ?? '')
        ? true
        : undefined;
    });
    // Longer than a way out may take: the app does not end by itself.
    await sleep(3_000);
    expect(windowState()).toBe('hidden');

    expect(await secondStart()).toBe(0);
    await windowBecomes('visible');
  });

  // @scenario client-apps > Choosing the server > Server settings over HTTP
  it('shows in the settings that the connection is not encrypted', async () => {
    await click('a[href$="#/settings"]');
    await text('[data-testid="server-url"]', new RegExp(`^${serverUrl.replaceAll('.', '\\.')}$`));
    await text('[data-testid="server-encryption"]', /nicht verschlüsselt|not encrypted/i);
  });

  // @scenario client-apps > Safe storage of the sign-in > Restart
  it('quits when closed without playback and is still signed in at the next start', async () => {
    closeWindow();
    await windowBecomes('none');
    // The session of the ended app; WebDriver may complain that it is gone.
    await quit().catch(() => undefined);
    driver = undefined;
    await launch();
    await find(ALBUM);
    expect(await shown(PASSWORD)).toBe(false);
  });

  // @scenario client-apps > Desktop app > Start without a network
  // @scenario users > Server not reachable > Server restarts
  it('keeps the sign-in while the server cannot be reached', async () => {
    await quit();
    await stop(server);
    // Nothing answers any more.
    await expect(fetch(`${loopback}/api/v1/health`)).rejects.toThrow();
    await launch();
    await text('h1', /Server nicht erreichbar|Server not reachable/);
    await find('[data-testid="unreachable-retry"]');
    await find('[data-testid="unreachable-change"]');

    await startServer();
    // The app also tries by itself, and may be faster than the click (the button alone:
    // test/unreachable.test.ts).
    await until('retried or gone on', async () => {
      if (await shown(ALBUM)) return true;
      await (await driver!.findElement(By.css('[data-testid="unreachable-retry"]'))).click();
      return true;
    });
    await find(ALBUM);
    expect(await shown(PASSWORD)).toBe(false);
  });

  // It leaves the app signed out, at the same server under another address.
  // @scenario client-apps > Choosing the server > Signed out
  it('clears the web data at another address and names the server on the sign-in', async () => {
    const address = `127.0.0.1:${SERVER_PORT}`;
    // Something the web engine keeps and only `web_data_clear` removes.
    await driver!.executeScript("localStorage.setItem('anthology-e2e', 'kept')");
    await click('a[href$="#/settings"]');
    await click('[data-testid="server-change"]');
    await type('[data-testid="server-address"]', address);
    await click('.q-dialog button[type="submit"]');
    await click('[data-testid="server-confirm"]');

    await find(PASSWORD);
    await text(
      '[data-testid="current-server"]',
      new RegExp(`^${loopback.replaceAll('.', '\\.')}$`),
    );
    await find('[data-testid="current-server-change"]');
    expect(storedServer()).toBe(loopback);
    expect(await driver!.executeScript("return localStorage.getItem('anthology-e2e')")).toBeNull();
  });

  // Last: the app starts as newly installed, and the browser's link reaches it as the system
  // opens one: as the argument of a second start.
  // @scenario client-apps > Connecting the app from the browser > New app
  it('is connected and signed in by the link of the web client after confirming', async () => {
    await quit();
    rmSync(configFile);
    await launch();
    await find('[data-testid="server-address"]');

    // What "App verbinden" does in the browser of a signed-in user.
    const { access_token: token } = await api<{ access_token: string }>('/auth/login', {
      username: ADMIN.username,
      password: ADMIN.password,
      device: { name: 'Browser', type: 'web', platform: 'test' },
    });
    const { code } = await api<{ code: string }>('/auth/codes', {}, token);
    const link = `anthology://connect?${new URLSearchParams({ server: serverUrl, code })}`;
    expect(await secondStart(link)).toBe(0);

    await text('[data-testid="connect-server"]', new RegExp(host.replaceAll('.', '\\.')));
    await find('[data-testid="connect-insecure"]');
    expect(storedServer()).toBeUndefined();
    await click('[data-testid="connect-confirm"]');

    await text('[data-testid="connect-done"]', new RegExp(ADMIN.name));
    expect(storedServer()).toBe(serverUrl);
    await click('[data-testid="connect-done-close"]');
    await find(ALBUM);
    expect(await shown(PASSWORD)).toBe(false);
    const { items } = await api<{ items: { type: string }[] }>('/me/devices', undefined, token);
    expect(items.filter((device) => device.type === 'desktop')).not.toHaveLength(0);
  });

  // It leaves the app at the proxy's address. The steps build on each other.
  describe('offline content', () => {
    const PROXY_PORT = SERVER_PORT + 1;
    const proxyHost = `${lanAddress()}:${PROXY_PORT}`;
    /** One album of two tracks of eight seconds, and one of a single track. */
    const CASSETTE = 'Kassette 1985';
    const REMASTER = 'Remaster 1999';
    /** Where the app keeps offline files. */
    const offline = () =>
      join(process.env.XDG_DATA_HOME!, 'io.github.anthology-music.anthology', 'offline');
    let proxy: Awaited<ReturnType<typeof breakableProxy>>;
    let shm: string | undefined;

    beforeAll(async () => {
      proxy = await breakableProxy(PROXY_PORT, SERVER_PORT);
    });

    afterAll(async () => {
      await proxy?.close();
      if (shm) rmSync(shm, { recursive: true, force: true });
    });

    /** Rows of the server's database. */
    function database<T>(sql: string, ...values: string[]): T[] {
      const script = [
        'import json, sqlite3, sys',
        'db = sqlite3.connect(sys.argv[1])',
        'db.row_factory = sqlite3.Row',
        'print(json.dumps([dict(row) for row in db.execute(sys.argv[2], sys.argv[3:])]))',
      ].join('\n');
      const file = join(folder, 'server', 'anthology.db');
      const out = execFileSync('python3', ['-c', script, file, sql, ...values], {
        encoding: 'utf8',
      });
      return JSON.parse(out) as T[];
    }

    const releaseId = (title: string): string =>
      database<{ id: string }>('select id from releases where title = ?', title)[0]!.id;

    /** The original of the only track of an album: its ID and its file on the server. */
    function original(title: string): { id: string; file: string } {
      const [found] = database<{ id: string; path: string }>(
        `select a.id, a.path from audio_files a
           join tracks t on t.recording_id = a.recording_id
           join releases r on r.id = t.release_id
          where r.title = ? and a.original_status = 'active'`,
        title,
      );
      const file = [found!.path, join(folder, 'server', 'library', found!.path)].find(existsSync);
      if (!file) throw new Error(`no file at ${found!.path}`);
      // The database writes its IDs without hyphens.
      const id = found!.id.replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/, '$1-$2-$3-$4-$5');
      return { id, file };
    }

    /** Every offline file of the app with its size. */
    function stored(at = offline()): Map<string, { path: string; size: number }> {
      const found = new Map<string, { path: string; size: number }>();
      if (!existsSync(at)) return found;
      for (const entry of readdirSync(at, { withFileTypes: true })) {
        const path = join(at, entry.name);
        if (entry.isDirectory() || entry.isSymbolicLink()) {
          for (const [name, file] of stored(path)) found.set(name, file);
        } else {
          found.set(entry.name, { path, size: statSync(path).size });
        }
      }
      return found;
    }

    async function openAlbum(title: string): Promise<string> {
      const id = releaseId(title);
      const release = id.replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/, '$1-$2-$3-$4-$5');
      await driver!.executeScript(`location.hash = '#/local/releases/${release}'`);
      await find(`[data-testid="offline-toggle-${release}"]:not([disabled])`);
      return release;
    }

    async function toggleOffline(title: string): Promise<string> {
      const release = await openAlbum(title);
      await click(`[data-testid="offline-toggle-${release}"]`);
      return release;
    }

    const AVAILABLE = /Offline verfügbar|Available offline/;

    /** The file is there as a whole and is the server's. */
    async function complete(id: string, file: string): Promise<void> {
      const name = `${id}-original`;
      await until(`${name} is complete`, () => Promise.resolve(stored().has(name) || undefined));
      expect(readFileSync(stored().get(name)!.path).equals(readFileSync(file))).toBe(true);
      expect(stored().has(`${name}.part`)).toBe(false);
    }

    /** Starts the download of the second album and resolves when half of it is stored. */
    async function halfDownloaded(id: string, start: () => Promise<unknown>): Promise<number> {
      const held = new Promise<void>((resolve) => proxy.stopHalfway(resolve));
      proxy.downloads.length = 0;
      await start();
      await held;
      return until('a part is stored', () => {
        const size = stored().get(`${id}-original.part`)?.size ?? 0;
        const whole = statSync(original(REMASTER).file).size;
        return Promise.resolve(size === Math.floor(whole / 2) ? size : undefined);
      });
    }

    /** The mark is removed and its file with it, so that marking downloads it again. */
    async function unmark(id: string): Promise<void> {
      await toggleOffline(REMASTER);
      await until('the file is gone', () =>
        Promise.resolve(stored().has(`${id}-original`) ? undefined : true),
      );
    }

    // @scenario offline > Marking for offline use > Album marked
    it('downloads an album that the user marks', async () => {
      await quit();
      rmSync(configFile);
      await launch();
      await type('[data-testid="server-address"]', proxyHost);
      await click('button[type="submit"]');
      await click('[data-testid="server-confirm"]');
      await type('input[autocomplete="username"]', ADMIN.username);
      await type(PASSWORD, ADMIN.password);
      await click('button[type="submit"]');
      await find(ALBUM);

      const release = await toggleOffline(CASSETTE);
      await text(`[data-testid="offline-status-${release}"]`, AVAILABLE);
      expect([...stored().keys()].filter((name) => name.endsWith('-original'))).toHaveLength(2);
    });

    // @scenario offline > Using the app without a connection > Start without a connection
    // @scenario offline > Using the app without a connection > Connection returns
    it('plays it after a restart without the server and brings the plays back', async () => {
      const appPlays = () =>
        database<{ title: string }>(
          `select r.title from play_history h
             join tracks t on t.id = h.track_id join releases r on r.id = t.release_id
            where h.client_id is not null`,
        );
      const before = appPlays().length;
      await quit();
      await stop(server);
      await launch();
      await find('[data-testid="offline-notice"]');
      const release = await until('the album is listed', async () => {
        const row = await driver!.findElement(By.css('[data-testid^="offline-mark-"]'));
        return (await row.getAttribute('data-testid'))?.replace('offline-mark-', '');
      });
      await click(`[data-testid="offline-play-${release}"]`);
      await playing('Frühling');
      await text('[data-testid="player-position"]', /^0:0[1-9]$/);
      // Both tracks are heard and counted here.
      await playing('Sommer');
      await text('[data-testid="player-position"]', /^0:0[5-7]$/);
      expect(appPlays()).toHaveLength(before);

      await startServer();
      await until('the app is back', async () =>
        (await shown('[data-testid="offline-notice"]')) ? undefined : true,
      );
      await until('the plays are in the history', () =>
        Promise.resolve(appPlays().length === before + 2 ? true : undefined),
      );
      expect(appPlays().slice(before)).toEqual([{ title: CASSETTE }, { title: CASSETTE }]);
      const queue = await until('the queue is on the server', () => {
        const rows = database<{ release: string; playing: number }>(
          `select r.title as release, q.playing from play_queues q
             join devices d on d.id = q.device_id
             join play_queue_entries e on e.queue_id = q.id
             join tracks t on t.id = e.track_id join releases r on r.id = t.release_id
            where d.type = 'desktop' and q.id =
              (select id from play_queues order by updated_at desc limit 1)
            order by e.position`,
        );
        return Promise.resolve(rows.length ? rows : undefined);
      });
      expect(queue.map((row) => row.release)).toEqual([CASSETTE, CASSETTE]);
      await driver!.executeScript("location.hash = '#/local'");
      await find(ALBUM);
    });

    // @scenario offline > Storage space > Disk almost full
    it('stops downloading on a disk with less than 5 GB free', async () => {
      await quit();
      // A file system of the container that is small by itself.
      shm = mkdtempSync('/dev/shm/anthology-e2e-');
      const { bavail, bsize } = statfsSync(shm);
      expect(bavail * bsize).toBeLessThan(5 * 1024 ** 3);
      cpSync(offline(), shm, { recursive: true });
      rmSync(offline(), { recursive: true });
      symlinkSync(shm, offline());
      const before = [...stored().keys()].sort();
      proxy.downloads.length = 0;
      await launch();
      await find(ALBUM);

      await toggleOffline(REMASTER);
      await click('a[href$="#/offline"]');
      await text('[data-testid="offline-disk"]', /5 GB/);
      expect(proxy.downloads).toEqual([]);
      expect([...stored().keys()].filter((name) => name.endsWith('-original'))).toEqual(
        before.filter((name) => name.endsWith('-original')),
      );

      // Back onto the large disk.
      await quit();
      rmSync(offline());
      cpSync(shm, offline(), { recursive: true });
    });

    // @scenario offline > Downloading in the background > Connection breaks
    it('goes on with the missing part of a file after the connection broke', async () => {
      const { id, file } = original(REMASTER);
      // The album is marked: the next start downloads it.
      const part = await halfDownloaded(id, launch);
      proxy.breakOff();
      await sleep(5_000);
      proxy.mend();

      await complete(id, file);
      expect(proxy.downloads).toHaveLength(2);
      expect(proxy.downloads[1]).toMatchObject({ range: `bytes=${part}-`, status: 206 });
    });

    // @scenario offline > Downloading in the background > App closed
    it('goes on with a download after the app was quit', async () => {
      const { id, file } = original(REMASTER);
      await find(ALBUM);
      await unmark(id);
      const part = await halfDownloaded(id, () => toggleOffline(REMASTER));
      // Nothing plays: closing the window quits the app.
      closeWindow();
      await windowBecomes('none');
      await quit().catch(() => undefined);
      driver = undefined;
      proxy.drop();

      await launch();
      await complete(id, file);
      expect(proxy.downloads).toHaveLength(2);
      expect(proxy.downloads[1]).toMatchObject({ range: `bytes=${part}-`, status: 206 });
    });

    // @scenario offline > Downloading in the background > Server file changed in between
    it('starts again if the file on the server changed meanwhile', async () => {
      const { id, file } = original(REMASTER);
      await find(ALBUM);
      await unmark(id);
      await halfDownloaded(id, () => toggleOffline(REMASTER));
      proxy.breakOff();
      // One byte in each half, so that a mixture of both files would equal neither.
      const bytes = readFileSync(file);
      for (const at of [Math.floor(bytes.length / 4), Math.floor((bytes.length * 3) / 4)]) {
        bytes[at] = bytes[at]! ^ 0xff;
      }
      writeFileSync(file, bytes);
      await sleep(5_000);
      proxy.mend();

      await complete(id, file);
      expect(proxy.downloads).toHaveLength(2);
      expect(proxy.downloads[1]!.ifRange).toBeDefined();
      expect(proxy.downloads[1]!.status).toBe(200);
    });
  });
});
