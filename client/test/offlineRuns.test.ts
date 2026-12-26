/** When the sync runs, and what stops a running one (design of offline-sync, decision 4). */
import 'fake-indexeddb/auto';

import { flushPromises } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { SYNC_MS, useOffline } from '@/features/offline/controller';
import { OfflineIndex } from '@/features/offline/db';
import { useOfflineState } from '@/features/offline/state';

import { bridge } from './fakeApp';
import { markRow, trackRow } from './fakeOffline';
import { json } from './fakeServer';
import type { FakeSocket } from './fakeSocket';
import { cleanUp, connect, ME, SERVER, server, signedIn, start } from './offlineApp';

vi.mock('@tauri-apps/api/core', () => ({
  invoke: (command: string, args?: unknown, options?: unknown) =>
    bridge.native!.invoke(command, args, options),
}));
vi.mock('@tauri-apps/api/event', () => ({
  listen: (event: string, listener: (event: { payload: unknown }) => void) =>
    bridge.native!.listen(event, listener),
}));

afterEach(cleanUp);

/** The app, connected, with one marked album whose download does not finish. */
async function downloading() {
  const native = signedIn();
  native.offline.hold = new Promise(() => undefined);
  const tracks = (mark: string) => () =>
    json({
      revision: 'r1',
      version: 'v1',
      next_after: null,
      tracks: [{ ...trackRow(mark), file_key: `${mark}-original`, size_bytes: 100 }],
    });
  const net = server({
    ...Object.fromEntries(
      ['one', 'two'].map((mark) => [
        `GET ${SERVER}/api/v1/offline/marks/release/${mark}/tracks`,
        tracks(mark),
      ]),
    ),
    [`POST ${SERVER}/api/v1/offline/files`]: async (request: Request) => {
      const { track_ids } = (await request.json()) as { track_ids: string[] };
      return json(
        track_ids.map((id) => ({
          track_id: id,
          status: 'ready',
          file_key: `${id}-original`,
          url: `/api/v1/media/originals/${id}`,
        })),
      );
    },
  });
  await start(native, '/settings');
  const socket = await connect(net);
  const marks = await serveMarks(socket, ['one']);
  await vi.waitFor(() => expect(native.offline.cancellers.has('one-original')).toBe(true));
  const reads = () => net.requests.filter((request) => request.includes('/tracks')).length;
  return { native, net, socket, marks, reads };
}

async function serveMarks(socket: FakeSocket, albums: string[]) {
  const subscribed = () =>
    socket.sent.find((m) => m.type === 'subscribe' && m.data.stream === 'offline.marks');
  await vi.waitFor(() => expect(subscribed()).toBeDefined());
  const { sub } = subscribed() as unknown as { sub: string };
  let seq = 1;
  let total = albums.length;
  socket.receive({ type: 'snapshot_meta', sub, seq, data: { total, counters: {} } });
  const rows = albums.map((id) => markRow(id));
  socket.receive({ type: 'chunk', sub, data: { chunk: 0, start: 0, rows: rows as never } });
  await flushPromises();
  return {
    async upsert(album: string, extra: Parameters<typeof markRow>[1] = {}) {
      const row = markRow(album, extra);
      if (!albums.includes(album)) total += 1;
      seq += 1;
      socket.receive({
        type: 'delta',
        sub,
        seq,
        data: { op: 'upsert', id: row.id, key: [album], row: row as never, total },
      });
      await flushPromises();
      if (albums.includes(album)) return;
      // A new row: the app asks for its window again, as the server answers it.
      const all = [...albums, album].map((id) => markRow(id));
      await vi.waitFor(() =>
        expect(socket.sent.filter((m) => m.type === 'window').length).toBeGreaterThan(0),
      );
      socket.receive({ type: 'chunk', sub, data: { chunk: 1, start: 0, rows: all as never } });
      await flushPromises();
    },
  };
}

const indexed = async () => {
  const index = new OfflineIndex(SERVER);
  const marks = (await index.marksOf(ME)).map((mark) => mark.target_id).sort();
  index.close();
  return marks;
};

describe('a running sync', () => {
  it('is stopped and started again by a new mark', async () => {
    const world = await downloading();

    await world.marks.upsert('two');

    await vi.waitFor(async () => expect(await indexed()).toEqual(['one', 'two']));
    expect(world.native.offline.cancelled).toContain('one-original');
    expect(world.native.offline.removed).toEqual([]);
  });

  it('is stopped and started again by a change of the offline settings', async () => {
    const world = await downloading();
    const reads = world.reads();

    useOfflineState().settingsChanged();

    await vi.waitFor(() => expect(world.reads()).toBeGreaterThan(reads));
    expect(world.native.offline.cancelled).toContain('one-original');
  });

  it('goes on through the timer, "Sync now" and an unchanged mark', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
    const world = await downloading();
    const reads = world.reads();

    await vi.advanceTimersByTimeAsync(SYNC_MS);
    void useOffline().syncNow();
    await world.marks.upsert('one');
    await world.marks.upsert('one', { title: 'Renamed' });
    await flushPromises();

    expect(world.native.offline.cancelled).toEqual([]);
    expect(world.reads()).toBe(reads);
  });
});
