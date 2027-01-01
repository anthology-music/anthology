/**
 * A sync where the native part downloads by itself (change android-offline, decision 3): the run
 * hands over an order and ends; what became of it is taken into the index later.
 */
import 'fake-indexeddb/auto';

import type { OfflineMarkRow, paths } from '@anthology/api-types';
import { flushPromises } from '@vue/test-utils';
import Dexie from 'dexie';
import createClient from 'openapi-fetch';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { watch } from 'vue';

import type { Api } from '@/api/client';
import { useOffline } from '@/features/offline/controller';
import { OfflineIndex } from '@/features/offline/db';
import { useOfflineState } from '@/features/offline/state';
import { runSync, type SyncDeps } from '@/features/offline/sync';
import { androidOffline, type OfflinePlugin } from '@/platform/androidOffline';
import { offlineFiles as desktopFiles } from '@/platform/desktopOffline';
import type { OfflineFiles, OfflineOrder, OfflineOrderState } from '@/platform/platform';

import { bridge } from './fakeApp';
import { fakeFiles, markRow, offlineServer } from './fakeOffline';
import { json } from './fakeServer';
import {
  cleanUp,
  connect,
  live,
  ME,
  server as network,
  signedIn,
  start,
  stored,
} from './offlineApp';

vi.mock('@tauri-apps/api/core', () => ({
  invoke: (command: string, args?: unknown, options?: unknown) =>
    bridge.native!.invoke(command, args, options),
}));
vi.mock('@tauri-apps/api/event', () => ({
  listen: (event: string, listener: (event: { payload: unknown }) => void) =>
    bridge.native!.listen(event, listener),
}));

const USER = 'user-1';

const state = (extra: Partial<OfflineOrderState> = {}): OfflineOrderState => ({
  id: 1,
  account: USER,
  total: 1,
  done: 1,
  received: 0,
  expected: 100,
  active: false,
  waiting: false,
  stopped: false,
  failed: [],
  ended: 'done',
  ...extra,
});

function world() {
  const server = offlineServer();
  const files = fakeFiles();
  const orders: { order: OfflineOrder; resume: boolean; listed: string[]; disk: string[] }[] = [];
  const native = { state: null as OfflineOrderState | null, ticket: 0, abortAt: '' };
  const withOrder: OfflineFiles = {
    ...files,
    order: (order, resume) => {
      orders.push({
        order,
        resume,
        listed: Object.keys(files.lists.get(order.account)?.tracks ?? {}),
        disk: [...files.complete.keys()],
      });
      return Promise.resolve();
    },
    orderState: () => Promise.resolve(native.state),
    onOrder: () => Promise.resolve(() => undefined),
  };
  const index = new OfflineIndex('https://music.example.org');
  const controller = new AbortController();
  const api = createClient<paths>({
    baseUrl: 'https://music.example.org',
    fetch: (request: Request) => {
      if (request.url.endsWith('/offline/ticket')) {
        if (native.abortAt === 'ticket') controller.abort();
        return Promise.resolve(json({ ticket: `ticket-${++native.ticket}` }));
      }
      if (native.abortAt === 'tracks') controller.abort();
      return request.method === 'GET' ? server.tracks(request) : server.files(request);
    },
  }) as Api;
  const sync = (marks: OfflineMarkRow[], extra: Partial<SyncDeps> = {}) =>
    runSync({
      account: USER,
      api,
      files: withOrder,
      index,
      marks,
      limit: null,
      coverPath: () => Promise.resolve(null),
      playing: () => [],
      signal: controller.signal,
      ...extra,
    });
  return { server, files, orders, native, index, sync };
}

const album = (id = 'polarnacht') => markRow(id, { cover: 'cover-1' });

afterEach(async () => {
  await flushPromises();
  await cleanUp();
  for (const member of ['order', 'orderState', 'onOrder'] as const) {
    Reflect.deleteProperty(desktopFiles, member);
  }
  for (const name of await Dexie.getDatabaseNames()) await Dexie.delete(name);
});

describe('the order', () => {
  it('names what is missing, after the list, and nothing is downloaded by the run', async () => {
    const { server, files, orders, sync } = world();
    server.mark('polarnacht', ['a', 'b']);
    files.complete.set('a-original', 100);

    await expect(sync([album()], { unmeteredOnly: false })).resolves.toMatchObject({
      completed: true,
    });

    expect(orders).toHaveLength(1);
    expect(orders[0]!.order).toEqual({
      account: USER,
      ticket: 'ticket-1',
      unmeteredOnly: false,
      files: [{ key: 'b-original', size: 100, trackIds: ['b'] }],
      covers: ['cover-1'],
    });
    expect(orders[0]!.listed).toEqual(['a', 'b']);
    expect(files.downloads).toEqual([]);
    expect(server.requests.some((r) => r.path.endsWith('/offline/files'))).toBe(false);
  });

  it('downloads over unmetered connections unless it is told otherwise', async () => {
    const { server, orders, sync } = world();
    server.mark('polarnacht', ['a']);

    await sync([album()], { asked: true });

    expect(orders[0]).toMatchObject({ resume: true, order: { unmeteredOnly: true } });
  });

  it('is replaced by an empty one when nothing is marked any more', async () => {
    const { server, orders, sync } = world();
    server.mark('polarnacht', ['a']);
    await sync([album()]);

    await sync([]);

    expect(orders.at(-1)!.order).toMatchObject({ files: [], covers: [] });
  });

  it('is not touched by a run that is aborted', async () => {
    for (const at of ['tracks', 'ticket']) {
      const { server, orders, native, sync } = world();
      server.mark('polarnacht', ['a']);
      native.abortAt = at;

      await expect(sync([album()])).resolves.toMatchObject({ completed: false });

      expect(orders).toEqual([]);
    }
  });

  it('keeps the old copy of a file that it orders anew', async () => {
    const { server, files, orders, sync } = world();
    server.mark('polarnacht', ['a']);
    files.complete.set('a-original', 100);
    await sync([album()]);
    server.keys.set('a', 'a-aac-256');

    await sync([album()]);

    expect(orders.at(-1)!.order.files).toEqual([{ key: 'a-aac-256', size: 100, trackIds: ['a'] }]);
    expect(files.complete.has('a-original')).toBe(true);
    expect(files.lists.get(USER)!.tracks.a).toEqual({
      stored: 'a-original',
      wanted: 'a-aac-256',
    });
  });

  it('has its failures taken into the index without ordering them again', async () => {
    const { server, orders, native, index, sync } = world();
    server.mark('polarnacht', ['a', 'b']);
    await sync([album()]);
    native.state = state({ failed: [{ key: 'b-original', reason: 'transcode_failed' }] });

    await sync([album()], { takeOnly: true });

    expect(orders).toHaveLength(1);
    const [mark] = await index.marksOf(USER);
    expect(mark).toMatchObject({ unavailable: 1 });
    const tracks = await index.tracksOf(USER, mark!.mark);
    expect(tracks.map((track) => track.unavailable)).toEqual([null, 'transcode_failed']);
  });

  it('names a full storage from its state, and nothing of another account', async () => {
    const { server, native, sync } = world();
    server.mark('polarnacht', ['a']);
    native.state = state({ ended: 'disk_full' });
    await expect(sync([album()], { takeOnly: true })).resolves.toMatchObject({
      problem: 'disk_full',
    });

    native.state = state({ ended: 'disk_full', account: 'another' });
    await expect(sync([album()], { takeOnly: true })).resolves.toMatchObject({ problem: null });
  });
});

describe('the app and the order', () => {
  async function app() {
    const native = signedIn();
    await stored(native, 'polarnacht', ['a', 'b'], { missing: ['b'] });
    const net = network({
      'GET https://music.example.org/api/v1/me/device-settings': () =>
        json({ offline_limit_bytes: null, wifi_only_sync: false }),
      'POST https://music.example.org/api/v1/offline/ticket': () => json({ ticket: 't' }),
      'GET https://music.example.org/api/v1/offline/marks/release/polarnacht/tracks': () =>
        json({
          revision: 'r',
          version: 'v',
          next_after: null,
          tracks: ['a', 'b'].map((id) => ({
            id,
            title: id,
            recording_id: id,
            file_key: `${id}-original`,
            size_bytes: 100,
          })),
        }),
      'POST https://music.example.org/api/v1/covers/grant': () => json({}, 500),
    });
    const orders: { order: OfflineOrder; resume: boolean }[] = [];
    let say: (state: OfflineOrderState) => void = () => undefined;
    let current: OfflineOrderState | null = null;
    Object.assign(desktopFiles, {
      order: (order: OfflineOrder, resume: boolean) => {
        orders.push({ order, resume });
        return Promise.resolve();
      },
      orderState: () => Promise.resolve(current),
      onOrder: (changed: typeof say) => {
        say = changed;
        return Promise.resolve(() => undefined);
      },
    });
    await start(native, '/');
    const lists = await live(await connect(net));
    await lists.serve('offline.marks', [markRow('polarnacht', { title: 'Album polarnacht' }, 2)]);
    await vi.waitFor(() => expect(orders).toHaveLength(1));
    const tell = async (next: Partial<OfflineOrderState>) => {
      current = state({ account: ME, ...next });
      say(current);
      await flushPromises();
    };
    const runs = () => net.requests.filter((r) => r.includes('/release/polarnacht/tracks')).length;
    return { orders, tell, runs };
  }

  it('shows the progress of the job', async () => {
    const { tell } = await app();

    await tell({ active: true, ended: null, done: 1, total: 2, received: 5, expected: 9 });

    expect(useOfflineState().progress).toEqual({ done: 1, total: 2, received: 5, expected: 9 });
    expect(useOfflineState().syncing).toBe(true);
  });

  it('takes the end of an order into the index once and hands over nothing', async () => {
    const { orders, tell, runs } = await app();
    const before = runs();

    await tell({ id: 4, ended: 'done', failed: [{ key: 'b-original', reason: 'no_original' }] });
    await vi.waitFor(() => expect(runs()).toBeGreaterThan(before));
    const after = runs();
    await tell({ id: 4, ended: 'done' });
    await flushPromises();

    expect(orders).toHaveLength(1);
    expect(runs()).toBe(after);
  });

  it('orders once more when the ticket was refused, and not again for the next', async () => {
    const { orders, tell } = await app();

    await tell({ id: 1, ended: 'refused' });
    await vi.waitFor(() => expect(orders).toHaveLength(2));
    await tell({ id: 2, ended: 'refused' });
    await flushPromises();

    expect(orders).toHaveLength(2);
  });

  it('asks for what "Stop" has ended only when the user presses "Sync now"', async () => {
    const { orders } = await app();

    await useOffline().syncNow();
    await useOffline().syncNow(true);
    await useOffline().syncNow();

    expect(orders.map((o) => o.resume)).toEqual([false, false, true, false]);
  });

  it('keeps a "Sync now" that is pressed while a run is on its way', async () => {
    const { orders } = await app();
    const state = useOfflineState();
    let pressed: Promise<void> | null = null;
    const end = watch(
      () => state.syncing,
      (syncing) => {
        if (syncing) pressed ??= useOffline().syncNow(true);
      },
      { flush: 'sync' },
    );

    await useOffline().syncNow();
    await pressed;
    end();

    expect(pressed).not.toBeNull();
    expect(orders.map((o) => o.resume)).toEqual([false, false, true]);
  });
});

describe('the bridge to the Android app', () => {
  function plugin() {
    const calls: unknown[] = [];
    const record =
      <T>(name: string, answer: T) =>
      (options?: unknown) => {
        calls.push([name, options]);
        return Promise.resolve(answer);
      };
    const fake: OfflinePlugin = {
      address: record('address', { address: 'https://localhost/_offline/' }),
      list: record('list', { complete: [], partial: [] }),
      remove: record('remove', undefined),
      freeSpace: record('freeSpace', { bytes: 7 }),
      clear: record('clear', undefined),
      accountList: record('accountList', { list: '{"tracks":{},"covers":[]}' }),
      setAccountList: record('setAccountList', undefined),
      removeOtherLists: record('removeOtherLists', undefined),
      outbox: record('outbox', {}),
      setOutbox: record('setOutbox', undefined),
      order: record('order', undefined),
      orderState: record('orderState', {}),
      setPreferStored: record('setPreferStored', undefined),
      askNotifications: record('askNotifications', { granted: true }),
      addListener: (_name, listener) => {
        listener({});
        listener({ state: state() });
        return Promise.resolve({ remove: () => Promise.resolve() });
      },
    };
    return { files: androidOffline(fake), calls };
  }

  it('carries lists and outboxes as text and has no download of its own', async () => {
    const { files, calls } = plugin();

    await expect(files.accountList('me')).resolves.toEqual({ tracks: {}, covers: [] });
    await files.setAccountList('me', { tracks: {}, covers: ['c'] });
    await expect(files.outbox('me')).resolves.toBeNull();
    await files.setOutbox('me', null);
    await files.setOutbox('me', { plays: [] });
    await expect(files.freeSpace()).resolves.toBe(7);
    await expect(files.orderState!()).resolves.toBeNull();
    await expect(files.download('a', '/x')).rejects.toMatchObject({ code: 'busy' });

    expect(calls).toContainEqual([
      'setAccountList',
      { account: 'me', list: '{"tracks":{},"covers":["c"]}' },
    ]);
    expect(calls).toContainEqual(['setOutbox', { account: 'me' }]);
    expect(calls).toContainEqual(['setOutbox', { account: 'me', outbox: '{"plays":[]}' }]);
  });

  it('passes on states of an order, not their absence', async () => {
    const { files } = plugin();
    const heard: OfflineOrderState[] = [];

    await files.onOrder!((found) => heard.push(found));

    expect(heard).toEqual([state()]);
  });
});
