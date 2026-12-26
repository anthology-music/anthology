/**
 * The queue the app keeps itself while it has no connection (spec: offline, Playing without a
 * connection). Values are never changed in place.
 */
import type { LibraryTrackRow } from '@anthology/api-types';

/** As many entries as the server's queue holds. */
export const MAX_ENTRIES = 10_000;

export interface LocalEntry {
  /** The server's entry ID where there is one. */
  id: string;
  serverId: string | null;
  track: LibraryTrackRow;
}

export interface LocalQueue {
  entries: LocalEntry[];
  /** Index of the current entry. */
  current: number | null;
  positionMs: number;
  /** Something was started or played on: the queue replaces the server's on the return. */
  used: boolean;
  /** The app has counted the play of the current entry. */
  counted: boolean;
}

export const emptyQueue = (): LocalQueue => ({
  entries: [],
  current: null,
  positionMs: 0,
  used: false,
  counted: false,
});

export const currentEntry = (queue: LocalQueue): LocalEntry | null =>
  queue.current === null ? null : (queue.entries[queue.current] ?? null);

let added = 0;

function entry(track: LibraryTrackRow): LocalEntry {
  added += 1;
  return { id: `local-${Date.now()}-${added}`, serverId: null, track };
}

/**
 * The next entry from the current one in the direction `by` whose track is stored, and the
 * entries passed over because theirs is not.
 */
export function neighbour(
  queue: LocalQueue,
  by: 1 | -1,
  stored: Set<string>,
): { index: number | null; skipped: string[] } {
  const skipped: string[] = [];
  let index = (queue.current ?? (by > 0 ? -1 : queue.entries.length)) + by;
  for (; index >= 0 && index < queue.entries.length; index += by) {
    const found = queue.entries[index]!;
    if (stored.has(found.track.id)) return { index, skipped };
    skipped.push(found.id);
  }
  return { index: null, skipped };
}

/** A new queue of these tracks, starting at the track `start`. */
export function replaced(tracks: LibraryTrackRow[], start?: string | null): LocalQueue {
  let first = Math.max(
    tracks.findIndex((track) => track.id === start),
    0,
  );
  let list = tracks;
  if (list.length > MAX_ENTRIES) {
    list = list.slice(first, first + MAX_ENTRIES);
    first = 0;
  }
  return {
    ...emptyQueue(),
    entries: list.map(entry),
    current: list.length ? first : null,
    used: true,
  };
}

/** The tracks added after the current entry (`next`) or at the end. */
export function inserted(
  queue: LocalQueue,
  mode: 'next' | 'append',
  tracks: LibraryTrackRow[],
): LocalQueue {
  const at = mode === 'next' && queue.current !== null ? queue.current + 1 : queue.entries.length;
  const entries = [...queue.entries];
  entries.splice(at, 0, ...tracks.map(entry));
  return {
    ...queue,
    entries: entries.slice(0, MAX_ENTRIES),
    current: queue.current ?? (entries.length ? 0 : null),
  };
}

/** Without the entry; removing the current one makes its successor current. */
export function removed(queue: LocalQueue, id: string): LocalQueue {
  const index = queue.entries.findIndex((found) => found.id === id);
  if (index < 0) return queue;
  const entries = queue.entries.filter((found) => found.id !== id);
  let { current, positionMs, counted } = queue;
  if (current !== null) {
    if (index < current) current -= 1;
    else if (index === current) {
      positionMs = 0;
      counted = false;
      if (current >= entries.length) current = null;
    }
  }
  return { ...queue, entries, current, positionMs, counted };
}

/** The share of a track after which it counts as played (spec: personal-data). */
export function countsAfter(durationMs: number): number {
  const threshold = 4 * 60 * 1000;
  return durationMs > 0 ? Math.min(Math.floor(durationMs / 2), threshold) : threshold;
}
