/**
 * The sync of offline content (spec: offline) against a faked server and the faked native file
 * store.
 */
import 'fake-indexeddb/auto';

import type { OfflineMarkRow } from '@anthology/api-types';
import Dexie from 'dexie';
import createClient from 'openapi-fetch';
import type { paths } from '@anthology/api-types';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { Api } from '@/api/client';
import { markName, OfflineIndex } from '@/features/offline/db';
import { PREPARING_MS, runSync, type SyncProgress } from '@/features/offline/sync';

import { type FakeFiles, fakeFiles, markRow, offlineServer, trackRow } from './fakeOffline';

const ME = 'user-1';
const OTHER = 'user-2';

function world(pageSize?: number) {
  const server = offlineServer(pageSize);
  const files = fakeFiles();
  const index = new OfflineIndex('https://music.example.org');
  const api = createClient<paths>({
    baseUrl: 'https://music.example.org',
    fetch: (request: Request) =>
      request.method === 'GET' ? server.tracks(request) : server.files(request),
  }) as Api;
  const sync = (
    marks: OfflineMarkRow[],
    {
      account = ME,
      limit = null as number | null,
      playing = [] as string[],
      signal = new AbortController().signal,
      progress = undefined as ((state: SyncProgress) => void) | undefined,
    } = {},
  ) =>
    runSync({
      account,
      api,
      files,
      index,
      marks,
      limit,
      coverPath: (id) => Promise.resolve(`/api/v1/media/images/${id}/600`),
      playing: () => playing,
      signal,
      ...(progress ? { progress } : {}),
    });
  return { server, files, index, api, sync };
}

const onDisk = (files: FakeFiles) => [...files.complete.keys()].sort();
const album = (id: string, created = '2026-12-01T10:00:00+00:00') =>
  markRow(id, { created_at: created });

afterEach(async () => {
  vi.useRealTimers();
  for (const name of await Dexie.getDatabaseNames()) await Dexie.delete(name);
});

describe('marks and their content', () => {
  it('downloads all tracks of a marked album, which is then there', async () => {
    const { server, files, index, sync } = world();
    server.mark('polarnacht', ['a', 'b', 'c', 'd']);

    await expect(sync([album('polarnacht')])).resolves.toEqual({
      completed: true,
      problem: null,
    });

    expect(onDisk(files)).toEqual(['a-original', 'b-original', 'c-original', 'd-original']);
    const [mark] = await index.marksOf(ME);
    expect(mark).toMatchObject({ missingBytes: 0, outdated: 0, unavailable: 0 });
    expect(await index.storedTracks(ME)).toEqual(new Set(['a', 'b', 'c', 'd']));
    // At most three tracks per request.
    const batches = server.requests.filter((request) => request.path === '/api/v1/offline/files');
    expect(batches.map((request) => request.body)).toEqual([
      { track_ids: ['a', 'b', 'c'] },
      { track_ids: ['d'] },
    ]);
  });

  // @scenario offline > Marking for offline use > Playlist changes
  it('stores an added track and removes a removed one that no mark needs', async () => {
    const { server, files, sync } = world();
    server.mark('list', ['a', 'b', 'c']);
    server.mark('polarnacht', ['c']);
    const marks = [markRow('list', { target_type: 'playlist' }), album('polarnacht')];
    await sync(marks);

    server.mark('list', ['b', 'new']);
    await sync(marks);

    expect(onDisk(files)).toEqual(['b-original', 'c-original', 'new-original']);
    server.mark('polarnacht', []);
    await sync(marks);
    expect(onDisk(files)).toEqual(['b-original', 'new-original']);
  });

  // @scenario offline > Marking for offline use > Mark removed
  it('deletes the files of a removed mark, except those another mark needs', async () => {
    const { server, files, index, sync } = world();
    server.mark('polarnacht', ['a', 'b']);
    server.mark('best-of', ['b', 'c']);
    await sync([album('polarnacht'), album('best-of')]);

    await sync([album('best-of')]);

    expect(onDisk(files)).toEqual(['b-original', 'c-original']);
    expect((await index.marksOf(ME)).map((mark) => mark.target_id)).toEqual(['best-of']);
    expect(await index.storedTracks(ME)).toEqual(new Set(['b', 'c']));
  });

  it('forgets a mark that the server no longer has when its tracks are asked for', async () => {
    const { server, files, index, sync } = world();
    server.mark('polarnacht', ['a']);
    await sync([album('polarnacht')]);

    server.marks.delete('polarnacht');
    await sync([album('polarnacht')]);

    expect(onDisk(files)).toEqual([]);
    expect(await index.marksOf(ME)).toEqual([]);
  });

  it('reads pages, asks with the known version and takes unchanged rows from the index', async () => {
    const { server, index, sync } = world(2);
    server.mark('polarnacht', ['a', 'b', 'c']);
    await sync([album('polarnacht')]);
    server.requests.length = 0;
    server.rows.set('c', trackRow('c', { title: 'Neu' }));

    await sync([album('polarnacht')]);

    expect(server.requests.map((request) => request.query.after ?? null)).toEqual([null, '2']);
    expect(server.requests.every((request) => request.query.known)).toBe(true);
    const tracks = await index.tracksOf(ME, markName('release', 'polarnacht'));
    expect(tracks.map((track) => [track.position, track.row.title])).toEqual([
      [0, 'Titel a'],
      [1, 'Titel b'],
      [2, 'Neu'],
    ]);
  });

  it('reads a mark again from the start if its order changes between two pages', async () => {
    const { server, index, sync } = world(2);
    server.mark('polarnacht', ['a', 'b', 'c']);
    const tracks = server.tracks.bind(server);
    let changed = false;
    server.tracks = async (request) => {
      const answer = await tracks(request);
      if (!changed) {
        changed = true;
        server.mark('polarnacht', ['c', 'b', 'a']);
      }
      return answer;
    };

    await sync([album('polarnacht')]);

    const read = await index.tracksOf(ME, markName('release', 'polarnacht'));
    expect(read.map((track) => track.track_id)).toEqual(['c', 'b', 'a']);
  });

  it('takes over a corrected album title without downloading audio again', async () => {
    const { server, files, index, sync } = world();
    server.mark('polarnacht', ['a']);
    await sync([album('polarnacht')]);

    server.rows.set('a', trackRow('a', { album: 'Polarnacht (Neu)' }));
    await sync([markRow('polarnacht', { title: 'Polarnacht (Neu)' })]);

    expect((await index.marksOf(ME))[0]!.title).toBe('Polarnacht (Neu)');
    const [track] = await index.tracksOf(ME, markName('release', 'polarnacht'));
    expect(track!.row.album).toBe('Polarnacht (Neu)');
    expect(files.downloads).toEqual(['a-original']);
  });
});

describe('renewing copies', () => {
  async function stored() {
    const made = world();
    made.server.mark('polarnacht', ['a']);
    await made.sync([album('polarnacht')]);
    return made;
  }

  // @scenario offline > Keeping copies current > Better original
  it('renews the copy of a replaced original with the next sync', async () => {
    const { server, files, index, sync } = await stored();

    server.keys.set('a', 'a2-original');
    await sync([album('polarnacht')]);

    expect(onDisk(files)).toEqual(['a2-original']);
    expect(await index.keys.get([ME, 'a'])).toMatchObject({ stored: 'a2-original' });
  });

  // @scenario offline > Offline quality > Quality changed
  it('keeps the old copy playable until the new one is complete', async () => {
    const { server, files, index, sync } = await stored();
    server.keys.set('a', 'a-aac-256');
    let finish!: () => void;
    files.hold = new Promise<void>((resolve) => (finish = resolve));

    const run = sync([album('polarnacht')]);
    await vi.waitFor(async () =>
      expect(await index.keys.get([ME, 'a'])).toMatchObject({ wanted: 'a-aac-256' }),
    );

    expect(await index.keys.get([ME, 'a'])).toMatchObject({ stored: 'a-original' });
    expect(files.lists.get(ME)!.tracks.a).toEqual({
      stored: 'a-original',
      wanted: 'a-aac-256',
    });
    expect(files.complete.has('a-original')).toBe(true);
    finish();
    await run;
    expect(onDisk(files)).toEqual(['a-aac-256']);
  });

  it('keeps the file that is being played although it was replaced', async () => {
    const { server, files, sync } = await stored();

    server.keys.set('a', 'a2-original');
    await sync([album('polarnacht')], { playing: ['a-original'] });

    expect(onDisk(files)).toEqual(['a-original', 'a2-original']);
  });

  it('leaves the old copy if the new one does not fit or cannot be delivered', async () => {
    const { server, files, index, sync } = await stored();
    server.keys.set('a', 'a2-original');
    server.sizes.set('a', 500);

    await sync([album('polarnacht')], { limit: 200 });

    expect(onDisk(files)).toEqual(['a-original']);
    expect(await index.storedTracks(ME)).toEqual(new Set(['a']));
    expect((await index.marksOf(ME))[0]).toMatchObject({ outdated: 1, missingBytes: 0 });

    server.unavailable.add('a');
    await sync([album('polarnacht')]);
    expect(onDisk(files)).toEqual(['a-original']);
    expect((await index.marksOf(ME))[0]).toMatchObject({ outdated: 1, unavailable: 0 });
  });
});

describe('storage space', () => {
  it('downloads only what fits and says how much is missing', async () => {
    const { server, files, index, sync } = world();
    server.mark('first', ['a']);
    server.mark('second', ['b', 'c', 'd']);
    for (const id of ['b', 'c', 'd']) server.sizes.set(id, 300);
    files.sizes.set('b-original', 300);
    await sync([album('first')]);

    await sync([album('first'), album('second', '2026-12-02T10:00:00+00:00')], { limit: 450 });

    expect(onDisk(files)).toEqual(['a-original', 'b-original']);
    const [first, second] = await index.marksOf(ME);
    expect(first!.missingBytes).toBe(0);
    expect(second!.missingBytes).toBe(600);
  });

  // @scenario offline > Storage space > Limit lowered
  it('deletes nothing and downloads nothing more below what is stored', async () => {
    const { server, files, sync } = world();
    server.mark('polarnacht', ['a', 'b']);
    await sync([album('polarnacht')]);

    server.mark('polarnacht', ['a', 'b', 'c']);
    await sync([album('polarnacht')], { limit: 50 });

    expect(onDisk(files)).toEqual(['a-original', 'b-original']);
    expect(files.downloads).toEqual(['a-original', 'b-original']);
  });

  it('stops at a full disk and names the reason', async () => {
    const { server, files, sync } = world();
    server.mark('polarnacht', ['a', 'b', 'c', 'd']);
    files.failures.set('a-original', ['disk_full']);

    await expect(sync([album('polarnacht')])).resolves.toEqual({
      completed: true,
      problem: 'disk_full',
    });

    expect(files.downloads).not.toContain('a-original');
    expect(files.downloads).not.toContain('d-original');
  });
});

describe('downloading in the background', () => {
  it('asks again for a file that is being prepared', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const { server, files, sync } = world();
    server.mark('polarnacht', ['a']);
    server.preparing.set('a', 1);

    const run = sync([album('polarnacht')]);
    await vi.waitFor(() => expect(server.preparing.get('a')).toBe(0));
    await vi.advanceTimersByTimeAsync(PREPARING_MS);
    await run;

    expect(onDisk(files)).toEqual(['a-original']);
  });

  it('stores the other tracks and says that one is missing', async () => {
    const { server, files, index, sync } = world();
    server.mark('polarnacht', ['a', 'b', 'c']);
    server.unavailable.add('b');

    await sync([album('polarnacht')]);

    expect(onDisk(files)).toEqual(['a-original', 'c-original']);
    expect((await index.marksOf(ME))[0]!.unavailable).toBe(1);
    const tracks = await index.tracksOf(ME, markName('release', 'polarnacht'));
    expect(tracks.find((track) => track.unavailable)).toMatchObject({
      track_id: 'b',
      unavailable: 'transcode_failed',
    });
  });

  it('shows the progress of the files', async () => {
    const { server, sync } = world();
    server.mark('polarnacht', ['a', 'b']);
    const states: SyncProgress[] = [];

    await sync([album('polarnacht')], { progress: (state) => states.push(state) });

    expect(states[0]).toMatchObject({ done: 0, total: 2 });
    expect(states.some((state) => state.expected === 100)).toBe(true);
    expect(states.at(-1)).toMatchObject({ done: 2, total: 2 });
  });

  it('tries a file again that was not ready, and gives up after a few times', async () => {
    const { server, files, sync } = world();
    server.mark('polarnacht', ['a', 'b']);
    files.failures.set('a-original', ['not_ready', 'changed']);
    files.failures.set('b-original', ['not_ready', 'not_ready', 'not_ready']);

    await sync([album('polarnacht')]);

    expect(onDisk(files)).toEqual(['a-original']);
  });

  it('removes nothing if it is interrupted', async () => {
    const { server, files, sync } = world();
    server.mark('polarnacht', ['a']);
    await sync([album('polarnacht')]);
    server.mark('polarnacht', ['b']);
    files.failures.set('b-original', ['connection_lost']);

    await expect(sync([album('polarnacht')])).resolves.toEqual({
      completed: false,
      problem: null,
    });

    expect(onDisk(files)).toEqual(['a-original']);
    expect(files.lists.get(ME)!.tracks.a).toEqual({
      stored: 'a-original',
      wanted: 'a-original',
    });
  });

  it('stops when it is told to', async () => {
    const { server, files, sync } = world();
    server.mark('polarnacht', ['a']);
    const stop = new AbortController();
    stop.abort();

    await expect(sync([album('polarnacht')], { signal: stop.signal })).resolves.toMatchObject({
      completed: false,
    });

    expect(files.downloads).toEqual([]);
  });

  it('downloads the covers of the content once', async () => {
    const { server, files, sync } = world();
    server.mark('polarnacht', ['a']);
    server.rows.set('a', trackRow('a', { cover: 'image-1' }));
    const mark = markRow('polarnacht', { cover: 'image-1' });

    await sync([mark]);
    await sync([mark]);

    expect(files.downloads.filter((name) => name === 'image-1')).toHaveLength(1);
    expect(files.lists.get(ME)!.covers).toEqual(['image-1']);
  });
});

describe('several accounts on one device', () => {
  // @scenario offline > Several accounts on one device > Same album for two accounts
  it('stores the files once and gives each account the album', async () => {
    const { server, files, index, sync } = world();
    server.mark('polarnacht', ['a', 'b']);

    await sync([album('polarnacht')]);
    await sync([album('polarnacht')], { account: OTHER });

    expect(files.downloads).toEqual(['a-original', 'b-original']);
    for (const account of [ME, OTHER]) {
      expect((await index.marksOf(account)).map((mark) => mark.target_id)).toEqual(['polarnacht']);
      expect(await index.storedTracks(account)).toEqual(new Set(['a', 'b']));
    }
  });

  // @scenario offline > Several accounts on one device > One of them removes the mark
  it('keeps the album for the other account', async () => {
    const { server, files, index, sync } = world();
    server.mark('polarnacht', ['a']);
    await sync([album('polarnacht')]);
    await sync([album('polarnacht')], { account: OTHER });

    await sync([]);

    expect(onDisk(files)).toEqual(['a-original']);
    expect(await index.storedTracks(OTHER)).toEqual(new Set(['a']));
    expect(await index.marksOf(ME)).toEqual([]);
  });

  it('builds a lost index again and keeps an old copy that waits for its renewal', async () => {
    const { server, files, index, sync } = world();
    server.mark('polarnacht', ['a']);
    await sync([album('polarnacht')]);
    server.keys.set('a', 'a2-original');
    server.sizes.set('a', 500);
    await index.delete();
    await index.open();

    await sync([album('polarnacht')], { limit: 200 });

    expect(onDisk(files)).toEqual(['a-original']);
    expect(await index.storedTracks(ME)).toEqual(new Set(['a']));
  });
});

describe('the index', () => {
  it('shows the first rows of a list of 10,000 tracks within 300 ms', async () => {
    const index = new OfflineIndex('https://music.example.org');
    const mark = markName('playlist', 'large');
    await index.tracks.bulkPut(
      Array.from({ length: 10_000 }, (_, position) => ({
        account: ME,
        mark,
        position,
        page: Math.floor(position / 500),
        track_id: `t${position}`,
        row: trackRow(`t${position}`),
        wanted: `t${position}-original`,
        size: 100,
        unavailable: null,
      })),
    );
    index.close();
    await index.open();

    const started = performance.now();
    const rows = await index.tracksOf(ME, mark, 0, 100);

    expect(performance.now() - started).toBeLessThan(300);
    expect(rows.map((row) => row.position)).toEqual([...Array(100).keys()]);
  });
});

describe('what a run asks and writes', () => {
  it('has the server prepare at most three files at a time', async () => {
    const { server, files, sync } = world();
    const tracks = Array.from({ length: 12 }, (_, i) => `t${i}`);
    server.mark('list', tracks);
    for (const track of tracks) server.preparing.set(track, 2);
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });

    const run = sync([album('list')]);
    let done = false;
    void run.then(() => (done = true));
    for (let i = 0; i < 100 && !done; i += 1) {
      await vi.advanceTimersByTimeAsync(PREPARING_MS);
      await new Promise((resolve) => setImmediate(resolve));
    }

    expect(onDisk(files)).toHaveLength(12);
    // Asked for and not delivered yet: the files the server is writing.
    const waiting = new Set<string>();
    const answered = new Map<string, number>();
    let most = 0;
    for (const request of server.requests) {
      if (request.path !== '/api/v1/offline/files') continue;
      for (const track of (request.body as { track_ids: string[] }).track_ids) {
        const times = (answered.get(track) ?? 0) + 1;
        answered.set(track, times);
        if (times <= 2) waiting.add(track);
        else waiting.delete(track);
      }
      most = Math.max(most, waiting.size);
    }
    expect(most).toBe(3);
  });

  /** How often the native list of the account is written. */
  function counted(files: FakeFiles): () => number {
    let writes = 0;
    const write = files.setAccountList.bind(files);
    files.setAccountList = (account, list) => {
      writes += 1;
      return write(account, list);
    };
    return () => writes;
  }

  it('writes the list at the start and the end, not after every file', async () => {
    const { server, files, sync } = world();
    server.mark('polarnacht', ['a', 'b', 'c', 'd', 'e']);
    const writes = counted(files);

    await sync([album('polarnacht')]);

    expect(onDisk(files)).toHaveLength(5);
    expect(writes()).toBe(2);
  });

  it('writes the list at once if the server delivers another file than listed', async () => {
    const { server, files, sync } = world();
    server.mark('polarnacht', ['a', 'b']);
    const answer = server.files.bind(server);
    // Changed between reading the tracks and asking for the file.
    server.files = (request) => {
      server.keys.set('b', 'b-new');
      return answer(request);
    };
    const writes = counted(files);

    await sync([album('polarnacht')]);

    expect(onDisk(files)).toEqual(['a-original', 'b-new']);
    expect(writes()).toBe(3);
  });
});
