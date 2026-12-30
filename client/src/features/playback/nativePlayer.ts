/**
 * What the player does only for a native player (change android-app, decision 5): the entry it
 * prepares, the changes of track it made by itself, the wait for the network and the limit of
 * that wait. The queue and what plays stay with the store.
 *
 * What the store relies on beyond `NativeAudio`:
 * - `play` and `pause` carry a `reason` only if the player itself or the system's controls
 *   changed what plays; a new `src` and an advance report no `pause`.
 * - `advances` lists every change that was not acknowledged, also before its event arrives.
 * - A new `src` drops the prepared entry.
 * - `takeCommand()` answers the command: the player no longer goes on by itself for it.
 */
import type { LibraryTrackRow } from '@anthology/api-types';

import { useImageGrant } from '@/features/covers/grant';
import { serverUrl, webOrigin } from '@/platform/address';
import { platform } from '@/platform/platform';
import { getServices } from '@/services';

import type { Advance, AudioSnapshot, NativeAudio, TrackDescription } from './audio';

/** After this long without sound for lack of the network, playback does not start by itself. */
export const GIVE_UP_MS = 10 * 60_000;
/** A request without an answer is sent again after these pauses, or when the connection opens. */
export const RETRY_MS = 5_000;
export const RETRY_MAX_MS = 60_000;
/** A prepared address that will not last is replaced this long before it expires. */
const RENEW_PREPARED_MS = 5 * 60_000;
/** ...but not more often than this, whatever the clock of the device says. */
const RENEW_PAUSE_MS = 60_000;

/** What the store wants prepared. */
export interface Upcoming {
  entry: string;
  track: LibraryTrackRow;
  /** How long the current track still plays. */
  remainingMs: number;
}

export interface NativeHost {
  /** The entry after the current one, or null while nothing is to be prepared. */
  upcoming(): Upcoming | null;
  /** A signed address of an entry; null without an answer. */
  address(entry: string): Promise<{ url: string | null; expires: number } | null>;
  /** The music stopped too long ago. */
  giveUp(): void;
}

interface Prepared {
  entry: string;
  url: string;
  expires: number;
  track: LibraryTrackRow;
  at: number;
}

const key = (advance: Advance) => `${advance.from}>${advance.to}`;

export function serverOrigin(): string {
  return new URL(platform().serverBase() || webOrigin()).origin;
}

export function describeTrack(track: LibraryTrackRow): TrackDescription {
  return {
    title: track.title,
    artist: track.artist,
    album: track.album,
    durationMs: track.duration_ms,
    coverUrl: track.cover ? useImageGrant().url(track.cover, 600, 'jpeg') : null,
  };
}

export function createNativePlayer(native: NativeAudio, host: NativeHost) {
  /** Null: nothing is prepared; undefined: it is not known what the player has. */
  let prepared: Prepared | null | undefined = null;
  let preparing = 0;
  /** The player was told to go on to `to`, has not reported it yet, and `more` presses. */
  let going: { to: string; more: number } | null = null;
  /** The entry whose address is being asked for. */
  let asking: string | null = null;
  /** The last entry that got none, and when. */
  let refused: { entry: string; at: number } | null = null;
  /** Changes of track the server does not know yet, in their order. */
  let pending: Advance[] = [];
  /** Changes taken up, so that the event and the list do not report one twice. */
  const seen = new Set<string>();
  /** Entries the server has left: rows of the state that name them are late. */
  const left = new Set<string>();
  const waiting = new Set<() => void>();
  let stalled: ReturnType<typeof setTimeout> | null = null;
  /** Counts `clear()`: what was on its way then is dropped. */
  let generation = 0;
  /** The player holds something: an entry, or what an earlier interface gave it. */
  let holding = false;

  function claim(): void {
    holding = true;
    native.owner(serverOrigin(), getServices().session.state.user?.id ?? '');
  }

  function drop(): void {
    preparing += 1;
    asking = null;
  }

  function prepareNothing(): void {
    drop();
    if (prepared === null) return;
    prepared = null;
    going = null;
    native.prepareNext(null);
  }

  /** Tell the player what comes next, if that has changed or its address does not last. */
  async function prepare(): Promise<void> {
    const next = host.upcoming();
    if (!next) {
      prepareNothing();
      return;
    }
    if (prepared?.entry === next.entry) {
      const lasts = prepared.expires - Date.now();
      const short = lasts < next.remainingMs && lasts < RENEW_PREPARED_MS;
      if (!short || Date.now() - prepared.at < RENEW_PAUSE_MS) return;
    }
    // The audio reports its position often: neither ask twice at once, nor at once again.
    if (asking === next.entry) return;
    if (refused?.entry === next.entry && Date.now() - refused.at < RENEW_PAUSE_MS) return;
    const turn = ++preparing;
    asking = next.entry;
    const address = await host.address(next.entry);
    if (turn !== preparing) return;
    asking = null;
    if (!address?.url) {
      prepareNothing();
      refused = { entry: next.entry, at: Date.now() };
      return;
    }
    const url = serverUrl(address.url);
    const unchanged = prepared?.entry === next.entry && prepared.url === url;
    prepared = {
      entry: next.entry,
      url,
      expires: address.expires,
      track: next.track,
      at: Date.now(),
    };
    if (unchanged) return;
    going = null;
    claim();
    native.prepareNext({ entry: next.entry, url, track: describeTrack(next.track) });
  }

  /** The player has a new source, or an interface starts anew: nothing of it is prepared. */
  function forgetPrepared(): void {
    drop();
    prepared = undefined;
    going = null;
  }

  /** "Next" while `to` is prepared; false if it is not. */
  function goOn(to: string): boolean {
    if (prepared?.entry !== to) return false;
    if (going?.to === to) going.more += 1;
    else {
      going = { to, more: 0 };
      native.goOn(to);
    }
    return true;
  }

  /** The player is at `entry`: how often "next" was pressed again while it went there. */
  function reached(entry: string): number {
    if (going?.to !== entry) return 0;
    const { more } = going;
    going = null;
    return more;
  }

  /** Changes of track that were not taken up yet. */
  function unseen(changes: readonly Advance[] = native.advances): Advance[] {
    const fresh = changes.filter((change) => !seen.has(key(change)));
    for (const change of fresh) {
      seen.add(key(change));
      pending.push(change);
    }
    return fresh;
  }

  /** The row of the track the player has gone on to, if the store prepared it. */
  function takePrepared(entry: string): LibraryTrackRow | null {
    const track = prepared?.entry === entry ? prepared.track : null;
    drop();
    prepared = undefined;
    return track;
  }

  function acknowledge(change: Advance): void {
    native.acknowledge(change);
    seen.delete(key(change));
    pending = pending.filter((found) => key(found) !== key(change));
    left.add(change.from);
  }

  /**
   * The server has answered the oldest change with `current`. True if the queue is as the
   * player left it; else it was changed, and every change is settled.
   */
  function answered(change: Advance, current: string | null): boolean {
    const reached = pending.findIndex((found) => found.to === current);
    if (current === change.to || reached >= 0) {
      for (const done of pending.slice(0, Math.max(reached, 0) + 1)) acknowledge(done);
      return true;
    }
    for (const done of [...pending]) {
      acknowledge(done);
      // The server is not there: a row that still names it is late.
      left.add(done.to);
    }
    if (current !== null) left.delete(current);
    return false;
  }

  /** A row of the state that names `entry` says nothing new. */
  function late(entry: string): boolean {
    return pending.some((change) => change.from === entry) || left.has(entry);
  }

  /** The user or a skip went back to `entry`: true if rows naming it were ignored. */
  function returned(entry: string): boolean {
    return left.delete(entry);
  }

  /** The stream or the user has gone past the entries that were left. */
  function moved(): void {
    left.clear();
  }

  /** No sound for lack of the network: the limit of ten minutes begins. */
  function stall(): void {
    stalled ??= setTimeout(() => {
      stalled = null;
      host.giveUp();
    }, GIVE_UP_MS);
  }

  function sound(): void {
    if (stalled) clearTimeout(stalled);
    stalled = null;
  }

  /** Until the connection opens again, or after `delayMs`. */
  function reopened(delayMs: number): Promise<void> {
    return new Promise((resolve) => {
      let stopListening: (() => void) | null = null;
      const done = () => {
        clearTimeout(timer);
        stopListening?.();
        waiting.delete(done);
        resolve();
      };
      const timer = setTimeout(done, delayMs);
      stopListening = getServices().sync.connection.onOpen(done);
      waiting.add(done);
    });
  }

  /** End playback: a zone was chosen, the account or the server is another one. */
  function clear(): void {
    generation += 1;
    holding = false;
    drop();
    refused = null;
    prepared = null;
    going = null;
    pending = [];
    seen.clear();
    left.clear();
    sound();
    native.clear();
    for (const done of [...waiting]) done();
  }

  return {
    claim,
    prepare,
    /** The connection is there again. */
    retryPrepare(): void {
      refused = null;
      void prepare();
    },
    forgetPrepared,
    takePrepared,
    goOn,
    reached,
    unseen,
    answered,
    acknowledge,
    late,
    moved,
    returned,
    stall,
    sound,
    reopened,
    clear,
    get pending() {
      return pending.length > 0;
    },
    isPending: (change: Advance) => pending.some((found) => key(found) === key(change)),
    get generation() {
      return generation;
    },
    get holding() {
      return holding;
    },
    /** An earlier interface left the player with something. */
    hold(snapshot: AudioSnapshot | null): void {
      holding = snapshot !== null;
      if (snapshot) forgetPrepared();
    },
  };
}

export type NativePlayer = ReturnType<typeof createNativePlayer>;
