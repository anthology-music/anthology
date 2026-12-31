/**
 * Connecting an installed app from the browser (spec: client-apps, Connecting the app from
 * the browser): the web client makes a link with a one-time code, the app redeems it. Neither
 * a link nor its code is ever logged, shown or written to the web engine's storage.
 */
import type { Schemas } from '@anthology/api-types';

import { webOrigin } from '@/platform/address';
import { detectSystem } from '@/platform/device';
import { DEVICE_ID, platform, REFRESH_TOKEN } from '@/platform/platform';
import { getServices } from '@/services';

import { type ChosenServer, chooseServer } from './server';

/** How long the app waits for the server to take the code. */
export const REDEEM_TIMEOUT_MS = 10_000;

/** Noted in the tab's storage so that the app says after its reload who is signed in. */
export const CONNECTED_MARKER = 'anthology.connected';

export function connectLink(server: string, code: string): string {
  return `anthology://connect?${new URLSearchParams({ server, code }).toString()}`;
}

/** The package name of the Android app (`appId` in src-capacitor/capacitor.config.json). */
export const ANDROID_PACKAGE = 'io.github.anthology_music.anthology';

/**
 * The same link for a browser on Android, which hands it to our app and to no other: any app
 * may register the scheme `anthology`.
 */
export function androidLink(server: string, code: string): string {
  const link = connectLink(server, code).replace(/^anthology:/, 'intent:');
  return `${link}#Intent;scheme=anthology;package=${ANDROID_PACKAGE};end`;
}

/**
 * The web client: ask for a code and hand it to the installed app. A browser cannot tell
 * whether an app took the link.
 */
export async function openInApp(): Promise<void> {
  const { data } = await getServices().api.POST('/api/v1/auth/codes');
  if (!data) throw new Error('no_code');
  const link = document.createElement('a');
  const build = detectSystem() === 'Android' ? androidLink : connectLink;
  link.href = build(webOrigin(), data.code);
  link.click();
}

/** `expired`: the server no longer takes the code. */
export class RedeemError extends Error {
  constructor(public readonly reason: 'expired' | 'failed') {
    super(reason);
  }
}

/**
 * The app: exchange the code for a sign-in at the confirmed server. A redirect is refused,
 * so the code goes to that address and no other.
 */
export async function redeemCode(
  server: string,
  code: string,
  deviceId: string | null,
): Promise<Schemas['TokenResponse']> {
  const body: Schemas['CodeRedeemRequest'] = {
    code,
    device: { ...platform().describeDevice(), id: deviceId },
  };
  let response: Response;
  let answer: Schemas['TokenResponse'];
  try {
    response = await fetch(`${server}/api/v1/auth/codes/redeem`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      redirect: 'error',
      credentials: 'omit',
      signal: AbortSignal.timeout(REDEEM_TIMEOUT_MS),
    });
    if (response.status === 401) throw new RedeemError('expired');
    if (!response.ok) throw new RedeemError('failed');
    answer = (await response.json()) as Schemas['TokenResponse'];
  } catch (error) {
    throw error instanceof RedeemError ? error : new RedeemError('failed');
  }
  if (!answer.refresh_token || !answer.device_id) throw new RedeemError('failed');
  return answer;
}

/**
 * Change to the server that signed the app in, and keep that sign-in. Rejects if the change
 * could not be finished; `untouched` says that the old connection and sign-in are still there.
 */
export async function takeOver(
  next: ChosenServer,
  tokens: Schemas['TokenResponse'],
): Promise<void> {
  const control = platform().server!;
  const previous = control.current();
  // Leaving a server cannot be undone: make sure first that the address can be written.
  if (previous && previous.url !== next.url) {
    await control.save(previous).catch(() => {
      throw new UntouchedError();
    });
  }
  await chooseServer(next, async () => {
    const storage = platform().sessionStorage;
    await storage.set(REFRESH_TOKEN, tokens.refresh_token);
    await storage.set(DEVICE_ID, tokens.device_id);
    sessionStorage.setItem(CONNECTED_MARKER, 'yes');
  });
}

export class UntouchedError extends Error {}
