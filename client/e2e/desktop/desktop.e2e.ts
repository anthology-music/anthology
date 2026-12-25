/**
 * The built desktop app, driven by WebDriver (tauri-driver and WebKitWebDriver), against the
 * real server on SQLite with generated media. The steps build on each other.
 */
import { type ChildProcess, execFileSync, spawn } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { networkInterfaces, tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout as sleep } from 'node:timers/promises';
import { fileURLToPath } from 'node:url';

import { Builder, By, Capabilities, type WebDriver, type WebElement } from 'selenium-webdriver';
import { afterAll, afterEach, beforeAll, describe, expect, it } from 'vitest';

const ROOT = fileURLToPath(new URL('../../../', import.meta.url));
const APP =
  process.env.ANTHOLOGY_DESKTOP_APP ?? join(ROOT, 'client/src-tauri/target/release/anthology');
const SERVER_PORT = Number(process.env.ANTHOLOGY_E2E_SERVER_PORT ?? 8490);
const DRIVER_PORT = 4444;
const ADMIN = { name: 'Lukas', username: 'lukas', password: 'correct horse battery' };
const WAIT_MS = 30_000;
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

/** The first displayed element of the selector, once there is one. */
function find(css: string): Promise<WebElement> {
  return until(`"${css}" is shown`, async () => {
    for (const element of await driver!.findElements(By.css(css))) {
      if (await element.isDisplayed()) return element;
    }
    return undefined;
  });
}

async function click(css: string): Promise<void> {
  await until(`"${css}" is clicked`, async () => {
    const element = await find(css);
    // To the middle: WebDriver scrolls only until the element shows, behind the player bar.
    await driver!.executeScript('arguments[0].scrollIntoView({ block: "center" })', element);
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

async function shown(css: string): Promise<boolean> {
  return (await driver!.findElements(By.css(css))).length > 0;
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
    tauriDriver = start('tauri-driver', ['--port', String(DRIVER_PORT)], folder, {
      ...process.env,
      XDG_CONFIG_HOME: join(folder, 'config'),
      XDG_CACHE_HOME: join(folder, 'cache'),
    });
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
    await click(ALBUM);
    await click('[data-testid="play-release"]');
    await find('[data-testid="player-title"]');
    // The web engine plays the original: the position moves.
    await text('[data-testid="player-position"]', /^0:0[1-9]$/);
  });

  // @scenario client-apps > Choosing the server > Server settings over HTTP
  it('shows in the settings that the connection is not encrypted', async () => {
    await click('a[href$="#/settings"]');
    await text('[data-testid="server-url"]', new RegExp(`^${serverUrl.replaceAll('.', '\\.')}$`));
    await text('[data-testid="server-encryption"]', /nicht verschlüsselt|not encrypted/i);
  });

  // @scenario client-apps > Safe storage of the sign-in > Restart
  it('is still signed in after quitting and starting again', async () => {
    await quit();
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
    await click('[data-testid="unreachable-retry"]');
    await find(ALBUM);
    expect(await shown(PASSWORD)).toBe(false);
  });

  // Last: it leaves the app signed out, at the same server under another address.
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
});
