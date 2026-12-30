/**
 * The interface as remote control of the app's own player (change android-app, decision 5).
 * The player follows the queue of this device by itself: it loads, skips, reports and counts.
 * The interface changes the queue at the server, tells the player, and shows what the player
 * says. It sends no skip and no report for this queue and asks for no address.
 */
import type { LibraryTrackRow, PlayQueueStateRow } from '@anthology/api-types';
import { computed, type Ref, shallowRef } from 'vue';

import { webOrigin } from '@/platform/address';
import { type AppPlayer, platform, type PlayerSnapshot } from '@/platform/platform';
import { getServices } from '@/services';

/** How long signing out waits for the player's last report. */
export const LAST_REPORT_MS = 1_000;

/** What the player bar shows, filled from the player and from the server's state. */
export interface Shown {
  state: Ref<PlayQueueStateRow | null>;
  loaded: Ref<string | null>;
  playing: Ref<boolean>;
  intent: Ref<boolean>;
  positionMs: Ref<number>;
  durationMs: Ref<number>;
  seekable: Ref<boolean>;
  problems: Map<string, 'unplayable' | 'missing' | 'notStored'>;
  /** Whether the last change could not be made because the server does not answer. */
  unreachable(value: boolean): void;
}

type Held = NonNullable<PlayerSnapshot['entry']>;

/** A row for an entry of which only the player's description is known. */
function described(entry: Held): LibraryTrackRow {
  return {
    id: '',
    key: [],
    title: entry.title,
    artist: entry.artist,
    album: entry.album,
    album_artist: entry.artist,
    release_id: '',
    recording_id: '',
    disc_number: 0,
    track_number: 0,
    duration_ms: entry.durationMs,
    format: null,
    sample_rate_hz: null,
    bit_depth: null,
    bitrate_kbps: null,
    effective_quality: null,
    quality_status: null,
    cover: null,
  };
}

const serverOrigin = () => new URL(platform().serverBase() || webOrigin()).origin;

export function createRemoteControl(player: AppPlayer, shown: Shown) {
  const snapshot = shallowRef<PlayerSnapshot | null>(null);
  /** The first snapshot is read; before it nothing is said to the player. */
  let ready: Promise<void> | null = null;
  /** The account this run of the interface has brought a ticket for. */
  let broughtFor: string | null = null;
  let bringing: Promise<void> | null = null;
  /** The sign-in ends: no new ticket until it has. */
  let closing = false;
  /** While the interface changes the queue or catches up, rows lead to no `sync`. */
  let busy = 0;
  /** The current and next entry of the row that last led to a `sync`. */
  let synced: string | null = null;

  const track = computed<LibraryTrackRow | null>(() => {
    const row = shown.state.value;
    const entry = snapshot.value?.entry;
    // A zone's queue, and a queue of which the player holds nothing: as the server says.
    if (row?.output_zone_id || !entry) return row?.current ?? null;
    return row?.current && row.current_entry_id === entry.id ? row.current : described(entry);
  });

  const held = () => snapshot.value?.entry ?? null;

  /** Show what the player holds, or the server's queue paused if it holds nothing. */
  function show(): void {
    const row = shown.state.value;
    // While a zone is controlled, the store shows the zone.
    if (row?.output_zone_id) return;
    const now = snapshot.value;
    const entry = now?.entry ?? null;
    shown.loaded.value = entry?.id ?? row?.current_entry_id ?? null;
    shown.playing.value = shown.intent.value = entry ? now!.wanted : false;
    shown.positionMs.value = entry ? now!.positionMs : (row?.position_ms ?? 0);
    shown.durationMs.value = entry?.durationMs ?? row?.current?.duration_ms ?? 0;
    shown.seekable.value = entry ? now!.seekable : true;
    const missing = entry ? now!.missing : [];
    for (const id of shown.problems.keys()) {
      if (!missing.includes(id)) shown.problems.delete(id);
    }
    for (const id of missing) shown.problems.set(id, 'missing');
  }

  function changed(next: PlayerSnapshot): void {
    const before = snapshot.value;
    snapshot.value = next;
    show();
    // The player has lost its ticket, or the server has refused it.
    if (before?.ticket && !next.ticket) void settle();
  }

  async function read(): Promise<void> {
    changed(await player.snapshot());
  }

  async function fetchTicket(account: string): Promise<void> {
    const answer = await getServices()
      .api.POST('/api/v1/playback/player-ticket')
      .catch(() => null);
    const ticket = answer?.data?.ticket;
    if (!ticket || closing || getServices().session.state.user?.id !== account) return;
    await player.start(serverOrigin(), account, ticket);
    broughtFor = account;
    await read();
  }

  /** A ticket for the signed-in account, if the player needs one. */
  function bring(): Promise<void> {
    const account = getServices().session.state.user?.id;
    if (!account || closing) return Promise.resolve();
    if (broughtFor === account && snapshot.value?.ticket) return Promise.resolve();
    bringing ??= fetchTicket(account).finally(() => (bringing = null));
    return bringing;
  }

  /**
   * The player must not play on for nobody, for another account or for another server. While
   * the server cannot be reached and a sign-in is stored, it does.
   */
  async function settle(): Promise<void> {
    const { session } = getServices();
    const account = session.state.user?.id ?? null;
    const nobody = !account && !session.stored;
    if (!account) closing = false;
    const now = snapshot.value;
    if (
      now?.server &&
      (nobody || now.server !== serverOrigin() || (account && now.account !== account))
    ) {
      broughtFor = null;
      synced = null;
      await player.clear();
      await read();
    }
    if (nobody) broughtFor = null;
    await bring();
  }

  /** Called once: listen to the player and follow the sign-in. */
  function connect(): Promise<void> {
    ready ??= (async () => {
      await player.listen(changed);
      await read();
      const { session, sync } = getServices();
      session.onChange(() => void settle());
      sync.connection.onOpen(() => void settle());
      // The position is not sent to a hidden app, and the queue may have moved meanwhile.
      document.addEventListener('visibilitychange', () => {
        if (document.visibilityState !== 'visible') return;
        busy += 1;
        void read()
          .finally(() => (busy -= 1))
          .then(() => follow(shown.state.value));
      });
      // Not waited for: a server that does not answer must not hold up what is shown.
      void settle();
    })();
    return ready;
  }

  /**
   * A row of the server's state. It never starts a load: if the player holds another entry or
   * another next one than the row names, it is told once to ask the server.
   */
  function follow(row: PlayQueueStateRow | null): void {
    if (row?.output_zone_id) {
      // While a zone plays, the player plays nothing and shows no notification.
      synced = null;
      if (held()) void player.clear();
      return;
    }
    show();
    const now = snapshot.value;
    if (!row || !now?.entry || busy) return;
    if (row.current_entry_id === now.entry.id && row.next_entry_id === now.nextId) return;
    const pair = `${row.current_entry_id}/${row.next_entry_id}`;
    if (pair === synced) return;
    synced = pair;
    void player.sync(false);
  }

  /** Before a command: the player knows whom it plays for. One that has its access is not
   * kept waiting for the server. */
  async function prepared(): Promise<void> {
    await connect();
    if (!snapshot.value?.ticket) await bring();
  }

  /** A command of the interface. If the player holds nothing, it loads the current entry
   * paused first and then acts. */
  async function act(command: () => Promise<void>): Promise<void> {
    await prepared();
    if (!held()) await player.sync(false);
    await command();
  }

  async function play(): Promise<void> {
    await prepared();
    await (held() ? player.play() : player.sync(true));
  }

  /** Also while the player holds nothing: it wins over a `sync(true)` on its way. */
  async function pause(): Promise<void> {
    await connect();
    await player.pause();
  }

  /**
   * Change what is current (start a queue, choose an entry or an output): the player stays
   * still meanwhile, so that no skip of its own moves on from what was just chosen. `request`
   * answers whether the server made the change; `then` tells the player.
   */
  async function replace(
    request: () => Promise<boolean>,
    then: () => Promise<void>,
  ): Promise<boolean> {
    await prepared();
    busy += 1;
    try {
      shown.unreachable(false);
      try {
        await player.hold();
      } catch {
        shown.unreachable(true);
        return false;
      }
      const made = await request().catch(() => false);
      if (made) {
        synced = null;
        await then();
      } else await player.release();
      return made;
    } finally {
      busy -= 1;
    }
  }

  /** A queue was started or an entry chosen: the player takes it over and plays. */
  const start = (request: () => Promise<boolean>) => replace(request, () => player.sync(true));

  /** This device or a zone was chosen; a zone ends what the player does. */
  const choose = (zoneId: string | null, request: () => Promise<boolean>) =>
    replace(request, () => (zoneId === null ? player.release() : player.clear()));

  /** Entries were added, moved or removed: playing or paused stays. */
  async function edit(request: () => Promise<boolean>): Promise<void> {
    await prepared();
    busy += 1;
    try {
      if (await request()) await player.sync(false);
    } finally {
      busy -= 1;
    }
  }

  /** Signing out or leaving the server: the last report, then nothing is left in the player. */
  async function end(): Promise<void> {
    await connect();
    closing = true;
    broughtFor = null;
    if (held()) {
      // A server that is gone does not hold the app back.
      let timer: ReturnType<typeof setTimeout> | undefined;
      await Promise.race([
        player.hold().catch(() => undefined),
        new Promise<void>((resolve) => (timer = setTimeout(resolve, LAST_REPORT_MS))),
      ]);
      clearTimeout(timer);
    }
    await player.clear();
    await read();
  }

  return {
    track,
    connect,
    follow,
    play,
    pause,
    seek: (positionMs: number) => act(() => player.seek(positionMs)),
    next: () => act(() => player.next()),
    previous: () => act(() => player.previous()),
    start,
    choose,
    edit,
    end,
  };
}

export type RemoteControl = ReturnType<typeof createRemoteControl>;
