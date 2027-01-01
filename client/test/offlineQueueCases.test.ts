/** The rules of the queue without a connection, which the Android app has in Kotlin too. */
import { readFileSync } from 'node:fs';

import type { LibraryTrackRow } from '@anthology/api-types';
import { describe, expect, it } from 'vitest';

import {
  countsAfter,
  inserted,
  type LocalQueue,
  neighbour,
  removed,
  replaced,
} from '@/features/playback/localQueue';

interface Case {
  name: string;
  entries: [string, string][];
  current: number | null;
  positionMs: number;
  tracks: string[] | { count: number };
  start: string | null;
  mode: 'next' | 'append';
  id: string;
  by: 1 | -1;
  stored: string[];
  index: number | null;
  skipped: string[];
  expect: {
    tracks?: string[];
    current: number | null;
    positionMs?: number;
    length?: number;
    first?: string;
    last?: string;
  };
}

const table = JSON.parse(readFileSync('shared/offline-queue-cases.json', 'utf8')) as Record<
  'neighbour' | 'replaced' | 'inserted' | 'removed',
  Case[]
> & {
  countsAfter: { durationMs: number; afterMs: number }[];
};

const row = (id: string) => ({ id }) as LibraryTrackRow;

const rows = (tracks: Case['tracks']) =>
  (Array.isArray(tracks) ? tracks : Array.from({ length: tracks.count }, (_, i) => `t${i}`)).map(
    row,
  );

const queue = (test: Case): LocalQueue => ({
  entries: test.entries.map(([id, track]) => ({ id, serverId: null, track: row(track) })),
  current: test.current,
  positionMs: test.positionMs ?? 0,
  used: false,
  counted: false,
});

const shown = (found: LocalQueue) => ({
  tracks: found.entries.map((entry) => entry.track.id),
  current: found.current,
  positionMs: found.positionMs,
});

describe('the shared cases of the queue without a connection', () => {
  it.each(table.neighbour)('neighbour: $name', (test) => {
    expect(neighbour(queue(test), test.by, new Set(test.stored))).toEqual({
      index: test.index,
      skipped: test.skipped,
    });
  });

  it.each(table.replaced)('replaced: $name', (test) => {
    const found = shown(replaced(rows(test.tracks), test.start));
    expect(found.current).toBe(test.expect.current);
    if (test.expect.tracks) expect(found.tracks).toEqual(test.expect.tracks);
    else {
      expect(found.tracks).toHaveLength(test.expect.length!);
      expect([found.tracks[0], found.tracks.at(-1)]).toEqual([test.expect.first, test.expect.last]);
    }
  });

  it.each(table.inserted)('inserted: $name', (test) => {
    expect(shown(inserted(queue(test), test.mode, rows(test.tracks)))).toEqual(test.expect);
  });

  it.each(table.removed)('removed: $name', (test) => {
    expect(shown(removed(queue(test), test.id))).toEqual(test.expect);
  });

  it.each(table.countsAfter)('counts a track of $durationMs ms', ({ durationMs, afterMs }) => {
    expect(countsAfter(durationMs)).toBe(afterMs);
  });
});
