/**
 * The native file store (`platform().offlineFiles`) as it behaves, in memory, and the server's
 * side of offline content: marks, their tracks and preparing files.
 */
import type { LibraryTrackRow, OfflineMarkRow } from '@anthology/api-types';

import type { OfflineAccountList, OfflineFailureCode, OfflineFiles } from '@/platform/platform';

export const ADDRESS = 'http://127.0.0.1:4000/secret/';

export function fakeFiles(): FakeFiles {
  const files: FakeFiles = {
    complete: new Map<string, number>(),
    lists: new Map<string, OfflineAccountList>(),
    outboxes: new Map<string, unknown>(),
    /** Size of a file that is downloaded, by name (default 100). */
    sizes: new Map<string, number>(),
    /** The next downloads of a name reject with these codes, one after the other. */
    failures: new Map<string, OfflineFailureCode[]>(),
    /** Names in the order they were downloaded. */
    downloads: [] as string[],
    removed: [] as string[],
    cancellers: new Map<string, () => void>(),
    cancelled: [] as string[],
    refreshes: 0,
    addresses: 0,
    free: 50 * 1024 ** 3,
    /** Awaited by every download before it completes. */
    hold: null as Promise<void> | null,

    address: () => {
      files.addresses += 1;
      return Promise.resolve(ADDRESS);
    },
    refresh: () => {
      files.refreshes += 1;
      return Promise.resolve();
    },
    list: () =>
      Promise.resolve({
        complete: [...files.complete].map(([name, size]) => ({ name, size })),
        partial: [],
      }),
    download: async (
      name: string,
      _path: string,
      progress?: (received: number, total: number) => void,
    ) => {
      if (files.complete.has(name)) return;
      const code = files.failures.get(name)?.shift();
      if (code) throw { code } as unknown as Error;
      const size = files.sizes.get(name) ?? 100;
      progress?.(0, size);
      const cancelled = new Promise<never>((_resolve, reject) =>
        files.cancellers.set(name, () => reject({ code: 'cancelled' } as unknown as Error)),
      );
      await Promise.race([files.hold, cancelled]);
      files.complete.set(name, size);
      files.downloads.push(name);
      progress?.(size, size);
    },
    cancel: (name: string) => {
      files.cancelled.push(name);
      files.cancellers.get(name)?.();
      return Promise.resolve();
    },
    remove: (playing: string[]) => {
      const used = new Set(playing);
      for (const list of files.lists.values()) {
        for (const keys of Object.values(list.tracks)) {
          if (keys.stored) used.add(keys.stored);
          if (keys.wanted) used.add(keys.wanted);
        }
        for (const cover of list.covers) used.add(cover);
      }
      for (const name of [...files.complete.keys()]) {
        if (used.has(name)) continue;
        files.complete.delete(name);
        files.removed.push(name);
      }
      return Promise.resolve();
    },
    freeSpace: () => Promise.resolve(files.free),
    clear: () => {
      files.complete.clear();
      files.lists.clear();
      files.outboxes.clear();
      return Promise.resolve();
    },
    accountList: (account: string) =>
      Promise.resolve(structuredClone(files.lists.get(account) ?? null)),
    setAccountList: (account: string, list: OfflineAccountList) => {
      files.lists.set(account, structuredClone(list));
      return Promise.resolve();
    },
    removeOtherLists: (account: string) => {
      for (const other of [...files.lists.keys()]) {
        if (other !== account) files.lists.delete(other);
      }
      return Promise.resolve();
    },
    outbox: (account: string) =>
      Promise.resolve(structuredClone(files.outboxes.get(account) ?? null)),
    setOutbox: (account: string, outbox: unknown) => {
      if (outbox === null) files.outboxes.delete(account);
      else files.outboxes.set(account, structuredClone(outbox));
      return Promise.resolve();
    },
  };
  return files;
}

export interface FakeFiles extends OfflineFiles {
  complete: Map<string, number>;
  lists: Map<string, OfflineAccountList>;
  outboxes: Map<string, unknown>;
  /** Size of a file that is downloaded, by name (default 100). */
  sizes: Map<string, number>;
  /** The next downloads of a name reject with these codes, one after the other. */
  failures: Map<string, OfflineFailureCode[]>;
  /** Names in the order they were downloaded. */
  downloads: string[];
  removed: string[];
  cancellers: Map<string, () => void>;
  /** Names of the downloads that were cancelled. */
  cancelled: string[];
  refreshes: number;
  addresses: number;
  free: number;
  /** Awaited by every download before it completes. */
  hold: Promise<void> | null;
}

export function trackRow(id: string, extra: Partial<LibraryTrackRow> = {}): LibraryTrackRow {
  return {
    id,
    key: [],
    title: `Titel ${id}`,
    artist: 'Nordlicht',
    album: 'Polarnacht',
    album_artist: 'Nordlicht',
    release_id: 'polarnacht',
    recording_id: `recording-${id}`,
    disc_number: 1,
    track_number: 1,
    duration_ms: 240_000,
    format: 'flac',
    sample_rate_hz: 44_100,
    bit_depth: 16,
    bitrate_kbps: null,
    effective_quality: null,
    quality_status: null,
    ...extra,
  };
}

export function markRow(
  id: string,
  extra: Partial<OfflineMarkRow> = {},
  tracks = 0,
): OfflineMarkRow {
  return {
    id: `mark-${id}`,
    key: [],
    target_type: 'release',
    target_id: id,
    title: `Album ${id}`,
    artist: 'Nordlicht',
    track_count: tracks,
    created_at: '2026-12-01T10:00:00+00:00',
    ...extra,
  };
}

/** What the server says about the content of the marks. */
export function offlineServer(pageSize = 500) {
  const server = {
    /** Track IDs of a mark in its order; a mark that is missing answers 404. */
    marks: new Map<string, string[]>(),
    rows: new Map<string, LibraryTrackRow>(),
    /** The file a track would be stored as, and its estimated size. */
    keys: new Map<string, string>(),
    sizes: new Map<string, number>(),
    /** Answers of `POST /offline/files` other than `ready`, by track, used once each. */
    preparing: new Map<string, number>(),
    unavailable: new Set<string>(),
    requests: [] as { path: string; body: unknown; query: Record<string, string> }[],

    mark(id: string, trackIds: string[]) {
      server.marks.set(id, trackIds);
      for (const track of trackIds) {
        if (!server.keys.has(track)) server.keys.set(track, `${track}-original`);
      }
    },

    async tracks(request: Request): Promise<Response> {
      const url = new URL(request.url);
      const id = url.pathname.split('/').at(-2)!;
      const query = Object.fromEntries(url.searchParams);
      server.requests.push({ path: url.pathname, body: null, query });
      const all = server.marks.get(id);
      if (!all) return reply({ detail: 'unknown_target' }, 404);
      const start = Number(query.after ?? 0);
      const rows = all.slice(start, start + pageSize).map((track) => ({
        ...(server.rows.get(track) ?? trackRow(track)),
        file_key: server.keys.get(track) ?? null,
        size_bytes: server.sizes.get(track) ?? 100,
      }));
      const version = JSON.stringify(rows);
      return reply({
        revision: JSON.stringify(all),
        version,
        tracks: query.known === version ? null : rows,
        next_after: start + pageSize < all.length ? String(start + pageSize) : null,
      });
    },

    async files(request: Request): Promise<Response> {
      const { track_ids } = (await request.json()) as { track_ids: string[] };
      server.requests.push({ path: '/api/v1/offline/files', body: { track_ids }, query: {} });
      return reply(
        track_ids.map((track_id) => {
          const waiting = server.preparing.get(track_id) ?? 0;
          if (waiting > 0) {
            server.preparing.set(track_id, waiting - 1);
            return { track_id, status: 'preparing' };
          }
          if (server.unavailable.has(track_id)) {
            return { track_id, status: 'unavailable', reason: 'transcode_failed' };
          }
          const file_key = server.keys.get(track_id)!;
          return {
            track_id,
            status: 'ready',
            file_key,
            url: `/api/v1/media/originals/${file_key}?sig=x`,
          };
        }),
      );
    },
  };
  return server;
}

export type OfflineServer = ReturnType<typeof offlineServer>;

function reply(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}
