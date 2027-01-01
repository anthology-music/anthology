/**
 * The desktop app with offline content: the native side with its files, a server that knows
 * offline content, and the index as an earlier run has left it.
 */
import type { OfflineMarkRow } from '@anthology/api-types';
import { flushPromises } from '@vue/test-utils';
import Dexie from 'dexie';
import { expect, vi } from 'vitest';

import { markName, OfflineIndex } from '@/features/offline/db';
import { useOffline } from '@/features/offline/controller';
import { setServices, getServices } from '@/services';

import { bridge, network, startApp } from './fakeApp';
import { fakeNative, type FakeNative } from './fakeNative';
import { trackRow } from './fakeOffline';
import { json, tokens } from './fakeServer';
import { type FakeSocket, welcome } from './fakeSocket';

export const SERVER = 'https://music.example.org';
export const ME = 'user-1';
export const HEALTH = { status: 'ok', version: '0.1.1', release: false, features: ['offline'] };

export const signedIn = (): FakeNative =>
  fakeNative({
    server: { url: SERVER, deviceId: 'device-1', insecureConfirmed: false },
    token: 'device-1.stored',
  });

/** An album of this account, marked, downloaded and indexed earlier. */
export async function stored(
  native: FakeNative,
  album = 'polarnacht',
  tracks = ['a', 'b', 'c'],
  { account = ME, missing = [] as string[] } = {},
) {
  const index = new OfflineIndex(SERVER);
  await index.saveProfile({ id: account, display_name: 'Admin', role: 'admin' });
  const mark = markName('release', album);
  await index.marks.put({
    account,
    mark,
    target_type: 'release',
    target_id: album,
    title: `Album ${album}`,
    artist: 'Nordlicht',
    owner: null,
    cover: null,
    created_at: '2026-12-01T10:00:00+00:00',
    track_count: tracks.length,
    revision: 'r1',
    pages: [],
    missingBytes: 0,
    outdated: 0,
    unavailable: 0,
  });
  const list = (await native.offline.accountList(account)) ?? { tracks: {}, covers: [] };
  for (const [position, id] of tracks.entries()) {
    const key = `${id}-original`;
    const there = !missing.includes(id);
    await index.tracks.put({
      account,
      mark,
      position,
      page: 0,
      track_id: id,
      row: trackRow(id, { release_id: album, title: `Titel ${id}` }),
      wanted: key,
      size: 100,
      unavailable: null,
    });
    await index.keys.put({ account, track_id: id, stored: there ? key : null, wanted: key });
    if (there) native.offline.complete.set(key, 100);
    list.tracks[id] = { ...(there ? { stored: key } : {}), wanted: key };
  }
  await native.offline.setAccountList(account, list);
  index.close();
}

export function server(extra: Parameters<typeof network>[0] = {}) {
  return network({
    [`GET ${SERVER}/api/v1/health`]: () => json(HEALTH),
    [`POST ${SERVER}/api/v1/auth/refresh`]: () => json(tokens()),
    [`POST ${SERVER}/api/v1/auth/login`]: () => json(tokens()),
    [`POST ${SERVER}/api/v1/auth/logout`]: () => new Response(null, { status: 204 }),
    [`GET ${SERVER}/api/v1/setup`]: () => json({ required: false }),
    [`GET ${SERVER}/api/v1/me/device-settings`]: () => json({ offline_limit_bytes: null }),
    ...extra,
  });
}

/** The live connection the app opened, answered with `welcome`. */
export async function connect(net: ReturnType<typeof server>): Promise<FakeSocket> {
  await vi.waitFor(() => expect(net.sockets.at(-1)).toBeDefined());
  const socket = net.sockets.at(-1)!;
  socket.open();
  await vi.waitFor(() => expect(socket.last('hello')).toBeDefined());
  socket.receive(welcome());
  await flushPromises();
  return socket;
}

/** The lists the page shows, answered as the server streams them. */
export async function live(socket: FakeSocket) {
  const answered = new Map<string, { sub: string; seq: number; total: number }>();
  return {
    async serve(stream: string, rows: object[]) {
      const find = () =>
        socket.sent.find((m) => m.type === 'subscribe' && m.data.stream === stream);
      await vi.waitFor(() => expect(find()).toBeDefined());
      const { sub } = find() as unknown as { sub: string };
      answered.set(stream, { sub, seq: 1, total: rows.length });
      socket.receive({
        type: 'snapshot_meta',
        sub,
        seq: 1,
        data: { total: rows.length, counters: {} },
      });
      if (rows.length) {
        socket.receive({ type: 'chunk', sub, data: { chunk: 0, start: 0, rows: rows as never } });
      }
      await flushPromises();
    },
    async delta(stream: string, op: 'upsert' | 'remove', row: OfflineMarkRow, total: number) {
      const found = answered.get(stream)!;
      found.seq += 1;
      socket.receive({
        type: 'delta',
        sub: found.sub,
        seq: found.seq,
        data: {
          op,
          id: row.id,
          key: [],
          total,
          ...(op === 'upsert' ? { row: row as never } : {}),
        },
      });
      await flushPromises();
    },
  };
}

export async function start(native: FakeNative, path = '/') {
  const app = await startApp(native, { path });
  await flushPromises();
  return Object.assign(app, { route: () => app.router.currentRoute.value.name });
}

/** End the app; `keep`: its index stays, as for the next start. */
export async function cleanUp({ keep = false } = {}): Promise<void> {
  if (bridge.native) {
    useOffline().dispose();
    getServices().sync.connection.dispose();
  }
  setServices(null);
  bridge.native = null;
  vi.unstubAllGlobals();
  vi.useRealTimers();
  document.body.innerHTML = '';
  localStorage.clear();
  if (keep) return;
  for (const name of await Dexie.getDatabaseNames()) await Dexie.delete(name);
}
