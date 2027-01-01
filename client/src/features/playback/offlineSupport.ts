/**
 * What the player needs from offline content (spec: offline). The feature `offline` provides
 * it; without it, as in the web client, the player only knows the server's queue.
 */
import type { LibraryTrackRow } from '@anthology/api-types';

import type { LocalQueue } from './localQueue';
import type { PlayRule } from './store';

export interface CountedPlay {
  track: LibraryTrackRow;
  /** The server's entry, if the connection was lost while it played. */
  entryId: string | null;
  playedAt: Date;
}

export interface OfflineSupport {
  /** The address of the stored file of a track; `key`: only of exactly that file. */
  fileUrl(trackId: string, key?: string): Promise<string | null>;
  /** The setting "Prefer stored music" of this device. */
  preferStored(): Promise<boolean>;
  /** The IDs of the tracks that have a stored file. */
  stored(): Promise<Set<string>>;
  /** The tracks of the offline content that a selection names, in its order. */
  tracks(selection: { ids: string[] } | { rule: PlayRule }): Promise<LibraryTrackRow[]>;
  /**
   * The answer to a request of the player, or null without one in time: the app then asks
   * whether the server is still there.
   */
  ask<T>(request: Promise<T>): Promise<T | null>;
  /** True once it is clear that the connection is lost. */
  connectionLost(): Promise<boolean>;
  /** The player went on by itself: hand back to the server if it can still be reached. */
  reattach(): void;
  save(queue: LocalQueue): void;
  counted(play: CountedPlay): void;
}
