/** Restoring, renewing and ending a session when the server or the storage is slow or gone. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { AuthSession, RETRY_MAX_MS, RETRY_MIN_MS, STORE_WAIT_MS } from '@/features/users/session';
import { type KeyValueStorage, memoryStorage } from '@/platform/storage';

import { fakeFetch, json, tokens } from './fakeServer';

const BASE = 'http://anthology.test';
const TOKEN = 'anthology.refreshToken';
const stored = { [TOKEN]: 'device-1.stored' };

function held<T>() {
  let release!: (value: T) => void;
  const promise = new Promise<T>((resolve) => (release = resolve));
  return { promise, release };
}

function session(fetch: typeof globalThis.fetch, storage: KeyValueStorage = memoryStorage(stored)) {
  return { auth: new AuthSession(storage, { baseUrl: BASE, fetch }), storage };
}

const lost = () => Promise.reject(new TypeError('Failed to fetch'));

describe('AuthSession without a definite answer', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('answers unreachable for a request without an answer and keeps the sign-in', async () => {
    const { auth, storage } = session(lost as typeof fetch);

    expect(await auth.restore()).toBe('unreachable');
    expect(storage.get(TOKEN)).toBe('device-1.stored');
    await expect(auth.login('admin', 'secret')).rejects.toMatchObject({
      code: 'server_unreachable',
    });
    await expect(auth.setupRequired()).rejects.toMatchObject({ code: 'server_unreachable' });
    await auth.clear();
  });

  it('answers signed-out without asking if nothing is stored', async () => {
    const { auth } = session(lost as typeof fetch, memoryStorage());

    expect(await auth.restore()).toBe('signed-out');
  });

  it('tries a failed renewal again, with growing pauses', async () => {
    const times: number[] = [];
    let up = false;
    const { auth } = session(((request: Request) => {
      times.push(Date.now());
      return up
        ? Promise.resolve(json(tokens()))
        : request.url.endsWith('/refresh')
          ? lost()
          : lost();
    }) as typeof fetch);
    await auth.restore();

    await vi.advanceTimersByTimeAsync(10 * RETRY_MAX_MS);
    const pauses = times.slice(1).map((time, index) => time - times[index]!);
    expect(pauses.slice(0, 4)).toEqual([1, 2, 4, 8].map((factor) => factor * RETRY_MIN_MS));
    expect(Math.max(...pauses)).toBe(RETRY_MAX_MS);

    up = true;
    await vi.advanceTimersByTimeAsync(RETRY_MAX_MS);
    expect(auth.signedIn).toBe(true);
    await auth.clear();
  });

  it('drops the answer of a renewal that a sign-out overtook', async () => {
    const answer = held<Response>();
    const server = fakeFetch({ 'POST /api/v1/auth/refresh': () => answer.promise });
    const { auth, storage } = session(server.fetch);

    const renewal = auth.refresh();
    await auth.logout();
    answer.release(json(tokens()));

    await expect(renewal).rejects.toMatchObject({ code: 'signed_out' });
    expect(auth.signedIn).toBe(false);
    expect(storage.get(TOKEN)).toBeNull();
  });

  it('drops the answer of a sign-in that a sign-out overtook', async () => {
    const answer = held<Response>();
    const server = fakeFetch({ 'POST /api/v1/auth/login': () => answer.promise });
    const { auth, storage } = session(server.fetch, memoryStorage());

    const signingIn = auth.login('admin', 'secret');
    await auth.clear();
    answer.release(json(tokens()));

    await expect(signingIn).rejects.toMatchObject({ code: 'signed_out' });
    expect(auth.signedIn).toBe(false);
    expect(storage.get(TOKEN)).toBeNull();
  });

  it('ends the shared renewal only when the new token is stored', async () => {
    const write = held<void>();
    const values = memoryStorage(stored);
    const storage: KeyValueStorage = {
      ...values,
      set: (key, value) => {
        values.set(key, value);
        return key === TOKEN ? write.promise : undefined;
      },
    };
    const server = fakeFetch({ 'POST /api/v1/auth/refresh': () => json(tokens()) });
    const { auth } = session(server.fetch, storage);
    let ended = 0;

    const renewals = [auth.refresh(), auth.refresh()].map((renewal) =>
      renewal.then(() => (ended += 1)),
    );
    await vi.advanceTimersByTimeAsync(0);
    expect(auth.signedIn).toBe(false);
    expect(ended).toBe(0);

    write.release();
    await Promise.all(renewals);
    expect(auth.signedIn).toBe(true);
    expect(ended).toBe(2);
    expect(server.calls).toEqual(['POST /api/v1/auth/refresh']);
    await auth.clear();
  });

  /** A storage that keeps the new refresh token only when the test says so. */
  function lateStorage() {
    const write = held<void>();
    const kept = memoryStorage(stored);
    const current = memoryStorage(stored);
    const storage: KeyValueStorage = {
      ...current,
      set: (key, value) => {
        current.set(key, value);
        return write.promise.then(() => kept.set(key, value));
      },
    };
    return { storage, kept, write };
  }

  /** What the server, the live connection and the interface get to see of a sign-in. */
  function uses(auth: AuthSession) {
    const seen: string[] = [];
    auth.onToken((token) => seen.push(`token ${token}`));
    auth.onChange(({ user }) => seen.push(`user ${user?.username ?? 'none'}`));
    return seen;
  }

  it('uses a renewed sign-in only once a late storage has stored it', async () => {
    const { storage, write } = lateStorage();
    const answer = tokens();
    const server = fakeFetch({ 'POST /api/v1/auth/refresh': () => json(answer) });
    const { auth } = session(server.fetch, storage);
    const seen = uses(auth);
    let token: string | null = null;

    void auth.accessToken().then((value) => (token = value));
    await vi.advanceTimersByTimeAsync(STORE_WAIT_MS - 1);
    expect([seen, token, auth.signedIn]).toEqual([[], null, false]);

    write.release();
    await vi.advanceTimersByTimeAsync(0);
    expect(seen).toEqual(['user admin', `token ${answer.access_token}`]);
    expect(token).toBe(answer.access_token);
    await auth.clear();
  });

  it('goes on after a few seconds if the storage does not answer', async () => {
    const { storage, kept } = lateStorage();
    const answer = tokens();
    const server = fakeFetch({ 'POST /api/v1/auth/refresh': () => json(answer) });
    const { auth } = session(server.fetch, storage);
    const seen = uses(auth);
    let restored: string | null = null;

    void auth.restore().then((result) => (restored = result));
    await vi.advanceTimersByTimeAsync(STORE_WAIT_MS - 1);
    expect(seen).toEqual([]);
    await vi.advanceTimersByTimeAsync(1);

    expect(restored).toBe('signed-in');
    expect(seen).toContain(`token ${answer.access_token}`);
    expect(kept.get(TOKEN)).toBe('device-1.stored');
    await auth.clear();
  });

  it('uses nothing of a renewed sign-in if signed out while it is being stored', async () => {
    const { storage, write } = lateStorage();
    const server = fakeFetch({ 'POST /api/v1/auth/refresh': () => json(tokens()) });
    const { auth } = session(server.fetch, storage);
    const seen = uses(auth);

    const renewal = auth.refresh();
    await vi.advanceTimersByTimeAsync(0);
    const removed = auth.clear();
    write.release();
    await Promise.all([renewal, removed, vi.advanceTimersByTimeAsync(STORE_WAIT_MS)]);

    expect(seen).toEqual(['user none']);
    expect(auth.signedIn).toBe(false);
    expect(storage.get(TOKEN)).toBeNull();
  });

  // The server of this test treats refresh tokens as Anthology's does: the replaced one is
  // accepted as long as nothing issued with its replacement was used (server tests).
  // @scenario users > Refresh token rotation > App ends while the new sign-in is being stored
  it('is still signed in at the next start if it ended while storing', async () => {
    let used = false;
    let answered = 0;
    const server = fakeFetch({
      'POST /api/v1/auth/refresh': async (request) => {
        const { refresh_token } = (await request.json()) as { refresh_token: string };
        if (refresh_token !== 'device-1.stored' || used) return json({}, 401);
        answered += 1;
        return json(tokens());
      },
    });
    const { storage, kept } = lateStorage();
    const first = session(server.fetch, storage).auth;
    // Any use of the new sign-in confirms it at the server.
    first.onToken(() => (used = true));
    first.onChange(({ user }) => (used ||= user !== null));
    void first.refresh();
    await vi.advanceTimersByTimeAsync(0);
    expect(answered).toBe(1);

    // The app ends here: all that is left is what the storage has kept.
    const next = session(server.fetch, memoryStorage({ [TOKEN]: kept.get(TOKEN)! })).auth;

    expect(await next.restore()).toBe('signed-in');
    await next.clear();
    await first.clear();
  });

  it('gives up signing out at a server that does not answer', async () => {
    const { auth, storage } = session((() => new Promise(() => undefined)) as typeof fetch);
    let left = false;

    void auth.signOutAtServer(3_000).then(() => (left = true));
    await vi.advanceTimersByTimeAsync(2_999);
    expect(left).toBe(false);
    await vi.advanceTimersByTimeAsync(1);

    expect(left).toBe(true);
    expect(storage.get(TOKEN)).toBe('device-1.stored');
  });
});
