/** Restoring, renewing and ending a session when the server or the storage is slow or gone. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { AuthSession, RETRY_MAX_MS, RETRY_MIN_MS } from '@/features/users/session';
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
    expect(auth.signedIn).toBe(true);
    expect(ended).toBe(0);

    write.release();
    await Promise.all(renewals);
    expect(ended).toBe(2);
    expect(server.calls).toEqual(['POST /api/v1/auth/refresh']);
    await auth.clear();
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
