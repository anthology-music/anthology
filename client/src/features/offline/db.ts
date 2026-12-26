/**
 * The index of offline content in IndexedDB (design of change offline-sync, decision 5): a
 * database of its own per server, apart from the cache of lists. Every row belongs to an
 * account. It can be lost; the next sync builds it again. What cannot be rebuilt (the lists of
 * keys and the outbox) is kept natively, next to the files.
 */
import type { LibraryTrackRow, OfflineMarkRow } from '@anthology/api-types';
import Dexie, { type Table } from 'dexie';

/** The account that was signed in last: what the offline mode shows. Never a token. */
export interface Profile {
  id: string;
  display_name: string;
  role: 'admin' | 'editor' | 'listener';
}

export type MarkType = OfflineMarkRow['target_type'];

/** One page of the tracks of a mark as the server answered it. */
export interface MarkPage {
  after: string | null;
  version: string;
  next: string | null;
}

export interface IndexedMark {
  account: string;
  /** `release:<id>` or `playlist:<id>`. */
  mark: string;
  target_type: MarkType;
  target_id: string;
  title: string;
  artist: string | null;
  owner: string | null;
  cover: string | null;
  created_at: string;
  track_count: number;
  revision: string;
  pages: MarkPage[];
  /** Bytes that do not fit into the limit. */
  missingBytes: number;
  /** Tracks whose stored copy is not the current one and cannot be renewed now. */
  outdated: number;
  /** Tracks the server cannot deliver. */
  unavailable: number;
}

export interface IndexedTrack {
  account: string;
  mark: string;
  /** Place in the order of the album or playlist. */
  position: number;
  /** Which page of the mark the row came with. */
  page: number;
  track_id: string;
  row: LibraryTrackRow;
  wanted: string | null;
  size: number | null;
  /** Why the server cannot deliver it. */
  unavailable: string | null;
}

/** What is on the disk for a track (`stored`) and what the server names now (`wanted`). */
export interface TrackKeys {
  account: string;
  track_id: string;
  stored: string | null;
  wanted: string | null;
}

export interface IndexedFavorite {
  account: string;
  /** `<type>:<id>`. */
  name: string;
}

export const markName = (type: MarkType, id: string): string => `${type}:${id}`;

/** The database of one server. */
export function offlineDatabaseName(serverBase: string): string {
  return `anthology-offline|${serverBase}`;
}

export interface IndexedQueue {
  account: string;
  current: number | null;
  positionMs: number;
  used: boolean;
  counted: boolean;
}

export class OfflineIndex extends Dexie {
  profile!: Table<Profile & { slot: string }, string>;
  marks!: Table<IndexedMark, [string, string]>;
  tracks!: Table<IndexedTrack, [string, string, number]>;
  keys!: Table<TrackKeys, [string, string]>;
  favorites!: Table<IndexedFavorite, [string, string]>;
  /** The local queue of an account (features/playback): where it is, written often ... */
  queues!: Table<IndexedQueue, string>;
  /** ... and its entries, up to 10,000, written only when they change. */
  queueEntries!: Table<{ account: string; entries: unknown[] }, string>;

  constructor(serverBase: string) {
    super(offlineDatabaseName(serverBase));
    this.version(1).stores({
      profile: 'slot',
      marks: '[account+mark], account',
      tracks: '[account+mark+position], [account+mark], account, [account+track_id]',
      keys: '[account+track_id], account',
      favorites: '[account+name], account',
      queues: 'account',
      queueEntries: 'account',
    });
  }

  async lastProfile(): Promise<Profile | null> {
    const found = await this.profile.get('last');
    if (!found) return null;
    return { id: found.id, display_name: found.display_name, role: found.role };
  }

  async saveProfile(profile: Profile): Promise<void> {
    const { id, display_name, role } = profile;
    await this.profile.put({ slot: 'last', id, display_name, role });
  }

  async removeProfile(): Promise<void> {
    await this.profile.delete('last');
  }

  /** The marks of an account in the order they were made. */
  async marksOf(account: string): Promise<IndexedMark[]> {
    const marks = await this.marks.where('account').equals(account).toArray();
    return marks.sort(
      (a, b) => a.created_at.localeCompare(b.created_at) || a.mark.localeCompare(b.mark),
    );
  }

  /** The tracks of a mark from position `start` up to `end`, in its order. */
  tracksOf(account: string, mark: string, start = 0, end = Infinity): Promise<IndexedTrack[]> {
    return this.tracks
      .where('[account+mark+position]')
      .between([account, mark, start], [account, mark, end], true, false)
      .toArray();
  }

  /** The IDs of the tracks of an account that have a file. */
  async storedTracks(account: string): Promise<Set<string>> {
    const keys = await this.keys.where('account').equals(account).toArray();
    return new Set(keys.filter((key) => key.stored !== null).map((key) => key.track_id));
  }
}
