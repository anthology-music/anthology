/** The emulator through adb, and its web view through the debugging port. */
import { execFileSync } from 'node:child_process';
import { setTimeout as sleep } from 'node:timers/promises';

export const PACKAGE = 'io.github.anthology_music.anthology';
const DEVTOOLS_PORT = 9222;

export function adb(...args: string[]): string {
  const since = Date.now();
  try {
    return execFileSync('adb', args, { encoding: 'utf8', timeout: 60_000 }).replaceAll('\r', '');
  } finally {
    // Meanwhile the proxy of this process answers nothing: for the app the server is away.
    const took = Date.now() - since;
    if (took > 1_500) console.log(`adb took ${took} ms: ${args.join(' ').slice(0, 120)}`);
  }
}

/** Android 17 asks for the local network; older systems do not know the permission. */
export function grantLocalNetwork(): void {
  if (Number(shell('getprop ro.build.version.sdk')) >= 37) {
    shell(`pm grant ${PACKAGE} android.permission.ACCESS_LOCAL_NETWORK`);
  }
}

export const shell = (command: string): string => adb('shell', command).trim();

export async function until<T>(
  what: string,
  attempt: () => Promise<T | undefined> | T | undefined,
  waitMs = 30_000,
): Promise<T> {
  const deadline = Date.now() + waitMs;
  let last: unknown;
  while (Date.now() < deadline) {
    try {
      const found = await attempt();
      if (found !== undefined) return found;
    } catch (error) {
      last = error;
    }
    await sleep(250);
  }
  throw new Error(`timed out: ${what} (last: ${String(last)})`, { cause: last });
}

/** Restarts the device's side of adb as root; on a busy emulator it may hang up meanwhile. */
export async function becomeRoot(): Promise<void> {
  await until('adb runs as root', () => {
    adb('root');
    adb('wait-for-device');
    return shell('id -u') === '0' || undefined;
  });
}

/** Some emulators boot with a Wi-Fi that carries nothing: it is joined anew until it does. */
export async function reachServer(address: string): Promise<void> {
  const [host, port] = address.split(':');
  const reached = () => shell(`nc -z -w 3 ${host} ${port} && echo yes || echo no`).endsWith('yes');
  await until(
    'the emulator reaches the server',
    async () => {
      if (reached()) return true;
      console.log('the emulator does not reach the server: joining its Wi-Fi anew');
      shell('svc wifi disable');
      await sleep(2_000);
      shell('svc wifi enable');
      await until('the server answers', () => reached() || undefined, 45_000);
      return true;
    },
    180_000,
  );
}

/** What the system's media controls show of the app: its state, title and position. */
export function mediaSession(): { state: string; title: string; position: number } {
  const dump = shell('dumpsys media_session');
  const block = dump.split(/\bpackage=/).find((part) => part.startsWith(PACKAGE)) ?? '';
  return {
    state: /state=PlaybackState \{state=([A-Z_]+)/.exec(block)?.[1] ?? 'none',
    title: /description=([^,\n]*)/.exec(block)?.[1] ?? '',
    position: Number(/state=PlaybackState \{[^}]*?position=(\d+)/.exec(block)?.[1] ?? 0) / 1000,
  };
}

/** What the app's notification of playback shows; empty strings and no actions without one. */
export function notification(): { actions: string[]; cover: boolean; visibility: string } {
  const dump = shell('dumpsys notification --noredact');
  const block =
    dump
      .split('NotificationRecord(')
      .slice(1)
      .find((part) => part.includes(`pkg=${PACKAGE}`)) ?? '';
  return {
    actions: [...block.matchAll(/\[\d+\] "([^"]*)" ->/g)].map((found) => found[1]!),
    cover: /android\.largeIcon=Icon/.test(block),
    visibility: /vis=([A-Z]+)/.exec(block)?.[1] ?? '',
  };
}

/** The app's task, taken from the recent apps: what swiping it away does. */
export function swipeAway(): void {
  const task = new RegExp(`taskId=(\\d+): ${PACKAGE}/`).exec(shell('am stack list'))?.[1];
  if (!task) throw new Error('the app has no task');
  shell(`am stack remove ${task}`);
}

/** The package of the activity in front. */
export function inFront(): string {
  const found = /(?:topResumedActivity|mResumedActivity)[=:].*?\s([\w.]+)\//.exec(
    shell('dumpsys activity activities'),
  );
  return found?.[1] ?? '';
}

/**
 * What the screen shows, for the message of a failed case: the focused window and the texts of the
 * elements. All there is to go on when a run on GitHub fails.
 */
export function onTheScreen(): string {
  try {
    const window = /mCurrentFocus=(.*)/.exec(shell('dumpsys window'))?.[1] ?? 'unknown';
    shell('rm -f /sdcard/failed.xml; uiautomator dump /sdcard/failed.xml');
    const texts = [
      ...shell('cat /sdcard/failed.xml').matchAll(/ (?:text|content-desc)="([^"]+)"/g),
    ].map((found) => found[1]!);
    const all = texts.join(' | ');
    // A notice of the app comes last.
    const shown = all.length > 900 ? `${all.slice(0, 500)} ... ${all.slice(-400)}` : all;
    return `focused ${window}; texts: ${shown}`;
  } catch (error) {
    return `the screen cannot be read (${String(error).slice(0, 200)})`;
  }
}

/** Wait for an element of the system's screen; the error says what was there instead. */
export async function untilOnScreen<T>(what: string, find: () => T | undefined): Promise<T> {
  try {
    return await until(what, find);
  } catch (error) {
    throw new Error(`${(error as Error).message}; ${onTheScreen()}`, { cause: error });
  }
}

/** Tap the element of the system's screen that carries this text. */
export async function tapText(text: RegExp): Promise<void> {
  await untilOnScreen(`"${text.source}" is on the screen`, () => {
    shell('uiautomator dump /sdcard/screen.xml');
    for (const node of shell('cat /sdcard/screen.xml').split('<node ')) {
      const shown = / text="([^"]*)"/.exec(node)?.[1] ?? '';
      const at = /bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"/.exec(node);
      if (!at || !text.test(shown)) continue;
      const [left, top, right, bottom] = at.slice(1).map(Number) as [
        number,
        number,
        number,
        number,
      ];
      shell(`input tap ${Math.round((left + right) / 2)} ${Math.round((top + bottom) / 2)}`);
      return true;
    }
    return undefined;
  });
}

/** How many frames the app has drawn, the web view's included. */
export function framesDrawn(): string {
  return /Total frames rendered: (\d+)/.exec(shell(`dumpsys gfxinfo ${PACKAGE}`))?.[1] ?? '';
}

export function appPid(): number | undefined {
  try {
    return Number(shell(`pidof ${PACKAGE}`)) || undefined;
  } catch {
    return undefined;
  }
}

/** The processes of the web view's renderers, which run apart from the app. */
export function rendererPids(): number[] {
  return shell('ps -A -o PID,NAME')
    .split('\n')
    .filter((line) => line.includes('webview') && line.includes('sandboxed_process'))
    .map((line) => Number(line.trim().split(/\s+/)[0]));
}

interface Answer {
  id: number;
  result?: { result?: { value?: unknown }; exceptionDetails?: { exception?: unknown } };
  error?: { message: string };
}

/** The page of the app's web view, spoken to with the Chrome DevTools Protocol. */
export class Page {
  #socket: WebSocket;
  #next = 0;
  #waiting = new Map<number, (answer: Answer) => void>();

  private constructor(socket: WebSocket) {
    this.#socket = socket;
    socket.addEventListener('message', (event) => {
      const answer = JSON.parse(String(event.data)) as Answer;
      this.#waiting.get(answer.id)?.(answer);
      this.#waiting.delete(answer.id);
    });
  }

  static async attach(): Promise<Page> {
    return until('the web view answers on its debugging port', async () => {
      const pid = appPid();
      if (!pid) return undefined;
      adb('forward', `tcp:${DEVTOOLS_PORT}`, `localabstract:webview_devtools_remote_${pid}`);
      const targets = (await (await fetch(`http://127.0.0.1:${DEVTOOLS_PORT}/json`)).json()) as {
        type: string;
        webSocketDebuggerUrl?: string;
      }[];
      const url = targets.find((target) => target.type === 'page')?.webSocketDebuggerUrl;
      if (!url) return undefined;
      const socket = new WebSocket(url);
      await new Promise((resolve, reject) => {
        socket.addEventListener('open', resolve);
        socket.addEventListener('error', reject);
      });
      const page = new Page(socket);
      // The page may be on its way, or the one whose renderer was killed, which never answers:
      // look for it anew soon, so that one try does not take the whole time.
      try {
        await page.send('Runtime.evaluate', { expression: 'document.readyState' }, 3_000);
        return page;
      } catch (error) {
        page.close();
        throw error;
      }
    });
  }

  send(
    method: string,
    params: Record<string, unknown> = {},
    waitMs = 30_000,
  ): Promise<Answer['result']> {
    const id = ++this.#next;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error(`no answer to ${method}`)), waitMs);
      this.#waiting.set(id, (answer) => {
        clearTimeout(timer);
        if (answer.error) reject(new Error(answer.error.message));
        else resolve(answer.result);
      });
      this.#socket.send(JSON.stringify({ id, method, params }));
    });
  }

  async evaluate<T>(expression: string): Promise<T> {
    const result = await this.send('Runtime.evaluate', {
      expression,
      awaitPromise: true,
      returnByValue: true,
    });
    if (result?.exceptionDetails) {
      throw new Error(JSON.stringify(result.exceptionDetails.exception));
    }
    return result?.result?.value as T;
  }

  /** Type into the first field of the selector, as a user would. */
  async type(selector: string, text: string): Promise<void> {
    await until(`"${selector}" is there`, async () =>
      (await this.evaluate<boolean>(
        `(() => { const e = document.querySelector(${JSON.stringify(selector)});
                  e?.focus(); return !!e; })()`,
      ))
        ? true
        : undefined,
    );
    await this.send('Input.insertText', { text });
  }

  async click(selector: string): Promise<void> {
    await until(`"${selector}" is clicked`, async () =>
      (await this.evaluate<boolean>(
        `(() => { const e = document.querySelector(${JSON.stringify(selector)});
                  e?.click(); return !!e; })()`,
      ))
        ? true
        : undefined,
    );
  }

  close(): void {
    this.#socket.close();
  }
}
