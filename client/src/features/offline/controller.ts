/**
 * Offline content in an installed app (spec: offline): whether the server can be reached, the
 * offline mode, and when the sync runs. Loaded only where the native file store exists; the
 * rest of the client sees `state.ts`.
 */
import type { FavoriteRow, LibraryTrackRow, OfflineMarkRow } from '@anthology/api-types';
import { defineStore } from 'pinia';
import { reactive, watch } from 'vue';
import type { Router } from 'vue-router';

import { useVersionStore } from '@/features/client-apps/versionStore';
import { useImageGrant } from '@/features/covers/grant';
import { useFavoritesStore } from '@/features/personal-data/favorites';
import type { LocalQueue } from '@/features/playback/localQueue';
import type { OfflineSupport } from '@/features/playback/offlineSupport';
import { usePlayerStore } from '@/features/playback/store';
import type { RenewalWatch, User } from '@/features/users/session';
import { useAuthStore } from '@/features/users/store';
import { type OfflineFiles, type OfflineOrderState, platform } from '@/platform/platform';
import { getServices } from '@/services';
import type { ConnectionState } from '@/sync/connection';
import { type Mirror, mirrorRows } from '@/sync/mirror';

import { type IndexedMark, type IndexedTrack, markName, OfflineIndex, type Profile } from './db';
import { Outbox, playId } from './outbox';
import { Reachability } from './reachability';
import { useOfflineState } from './state';
import type { MarkStatus } from './status';
import { runSync } from './sync';

/** The live connection has to be down this long before the server is asked. */
export const LINK_DOWN_MS = 10_000;
/** How often the app asks while it is offline. */
export const RETURN_MS = 15_000;
/** A renewal that takes longer counts as no connection. */
export const RENEWAL_MS = 5_000;
/** A request of the player that takes longer makes the app ask the server. */
export const SLOW_MS = 5_000;
/** While files are downloaded, the interface hears of it this often. */
export const PUBLISH_MS = 1_000;
/** A sync run also starts this often. */
export const SYNC_MS = 15 * 60_000;

/** The index may be gone (another server, a full disk): then there is nothing in it. */
async function orElse<T>(read: PromiseLike<T>, fallback: T): Promise<T> {
  try {
    return await read;
  } catch {
    return fallback;
  }
}

export const useOffline = defineStore('offlineController', () => {
  const state = useOfflineState();

  let files: OfflineFiles | null = null;
  let index: OfflineIndex | null = null;
  let profile: Profile | null = null;
  let router: Router | null = null;
  let reach: Reachability | null = null;
  let outbox: Outbox | null = null;
  let favorites: Mirror | null = null;
  let begun: Promise<void> | null = null;
  let linkTimer: ReturnType<typeof setTimeout> | null = null;
  let retryTimer: ReturnType<typeof setTimeout> | null = null;
  let publishTimer: ReturnType<typeof setTimeout> | null = null;
  /** How often the server has said who is signed in, or that nobody is. */
  let signIns = 0;
  let returnTimer: ReturnType<typeof setInterval> | null = null;
  let syncTimer: ReturnType<typeof setInterval> | null = null;
  let entered: (() => void) | null = null;
  const cleanup: (() => void)[] = [];

  /** The entries of the local queue as they are stored, so that they are written once. */
  let savedEntries: { account: string; entries: LocalQueue['entries'] } | null = null;
  /** The track IDs of each mark, as the last full reading of the index found them. */
  let trackIds = new Map<string, string[]>();
  let marks: Mirror | null = null;
  let markRows: OfflineMarkRow[] | null = null;
  let marksKey: string | null = null;
  let run: Promise<void> | null = null;
  let again = false;
  /** What the next run has to do: hand over an order, and whether the user asked for it. */
  let ordering = false;
  let asked = false;
  /** With an order of the native part: the last one whose end was read. */
  let endedOrder: number | null = null;
  let refused = false;
  let abort: AbortController | null = null;
  /** The setting "Prefer stored music" of the signed-in account, once it is known. */
  let preferStored: boolean | null = null;
  let connecting: Promise<void> | null = null;
  let entering: Promise<void> | null = null;

  /** Once per start of the app: whether it starts online or with its offline content. */
  function begin(forRouter?: Router): Promise<void> {
    router = forRouter ?? router;
    return (begun ??= start());
  }

  async function start(): Promise<void> {
    const app = platform();
    files = app.offlineFiles;
    if (!files || !app.server?.current()) return;
    const { session, sync } = getServices();
    index = new OfflineIndex(app.serverBase());
    outbox = new Outbox(files);
    profile = await index.lastProfile();
    reach = new Reachability({
      base: app.serverBase(),
      refresh: () => files!.refresh(),
      health: (health) => available(health.features),
      lost: () => void enter().then(() => entered?.()),
    });
    cleanup.push(
      session.onChange(({ user }) => signIn(user)),
      sync.connection.onState(watchLink),
      sync.connection.onOpen(() => void connected()),
    );
    if (files.onOrder) cleanup.push(await files.onOrder(followOrder));
    if (files.orderState) {
      // Events only reach a visible app.
      const seen = () => {
        if (document.visibilityState === 'visible') void readOrder();
      };
      document.addEventListener('visibilitychange', seen);
      cleanup.push(() => document.removeEventListener('visibilitychange', seen));
    }
    const player = usePlayerStore();
    // Counted by the app's own player while it had no connection.
    cleanup.push(
      watch(
        () => player.unsentPlays,
        () => void countUnsent(),
      ),
    );
    session.aroundRefresh = renewal;
    // Asked by the version check whenever the connection opens.
    const versions = useVersionStore();
    cleanup.push(watch(() => versions.features, available));
    const back = () => void tryReturn();
    window.addEventListener('online', back);
    cleanup.push(() => window.removeEventListener('online', back));
    syncTimer = setInterval(() => void syncNow(), SYNC_MS);
    cleanup.push(
      watch(
        () => state.settings,
        () => {
          preferStored = null;
          void restartSync();
        },
      ),
    );
    void countUnsent();
    if (await hasContent()) player.useOffline(support);
    if (session.state.user) signIn(session.state.user);
    else if (await hasContent()) {
      // At the start one failed probe is enough: nothing waits for a second one.
      reach.needed = 1;
      // Read before a connection can write the server's queue over it.
      const kept = await keptQueue();
      const lost = new Promise<'lost'>((resolve) => (entered = () => resolve('lost')));
      if ((await Promise.race([session.restore(), lost])) === 'unreachable') await enter();
      entered = null;
      reach.needed = 2;
      // Played without a connection and closed: its queue goes to the server, paused.
      if (!state.offline && kept?.used) player.restore(kept, false);
    }
  }

  // --- the player ----------------------------------------------------------------------------

  async function keptQueue(): Promise<LocalQueue | null> {
    if (!index || !profile) return null;
    const row = await orElse(index.queues.get(profile.id), undefined);
    const list = await orElse(index.queueEntries.get(profile.id), undefined);
    if (!row || !list) return null;
    const { current, positionMs, used, counted } = row;
    const entries = list.entries as LocalQueue['entries'];
    return { entries, current, positionMs, used, counted };
  }

  const account = (): string | null => useAuthStore().account?.id ?? null;

  const support: OfflineSupport = {
    async fileUrl(trackId, key) {
      const user = account();
      if (!index || !files || !user) return null;
      const stored = (await orElse(index.keys.get([user, trackId]), undefined))?.stored;
      if (!stored || (key && stored !== key)) return null;
      try {
        // Asked before each track: the address and the proxy of the system may change.
        return `${await files.address()}${stored}`;
      } catch {
        return null;
      }
    },
    async preferStored() {
      if (preferStored !== null) return preferStored;
      // Not known without an answer: the setting is on by default.
      if (state.offline) return true;
      const request = getServices().api.GET('/api/v1/me/device-settings');
      const answer = await support.ask(request);
      if (!answer?.data) return true;
      return (preferStored = answer.data.prefer_offline ?? true);
    },
    async stored() {
      const user = account();
      return index && user ? orElse(index.storedTracks(user), new Set()) : new Set();
    },
    async tracks(selection) {
      const user = account();
      if (!index || !user) return [];
      const found = index;
      const rows: LibraryTrackRow[] = [];
      if ('ids' in selection) {
        for (const id of selection.ids) {
          const query = found.tracks.where('[account+track_id]').equals([user, id]);
          const track = await orElse(query.first(), undefined);
          if (track) rows.push(track.row);
        }
        return rows;
      }
      const { rule } = selection;
      const mark =
        rule.list === 'playlist'
          ? markName('playlist', rule.playlist_id)
          : rule.list === 'release_tracks' && rule.release_id
            ? markName('release', rule.release_id)
            : null;
      const marked = mark ? await orElse(found.tracksOf(user, mark), []) : [];
      return marked.map((track) => track.row);
    },
    async ask<T>(request: Promise<T>): Promise<T | null> {
      let timer: ReturnType<typeof setTimeout> | undefined;
      const slow = new Promise<null>((resolve) => {
        timer = setTimeout(() => resolve(null), SLOW_MS);
      });
      const answer = await Promise.race([request.catch(() => null), slow]);
      clearTimeout(timer);
      if (answer === null) void check();
      return answer;
    },
    connectionLost: check,
    reattach: () => {
      void check().then((lost) => (lost ? undefined : connected()));
    },
    save: (queue) => {
      const user = account();
      const found = index;
      if (!user || !found) return;
      const { entries, ...rest } = queue;
      const changed = savedEntries?.account !== user || savedEntries.entries !== entries;
      if (changed) savedEntries = { account: user, entries };
      void found
        .transaction('rw', found.queues, found.queueEntries, async () => {
          if (changed) await found.queueEntries.put({ account: user, entries });
          await found.queues.put({ account: user, ...rest });
        })
        .catch(() => (savedEntries = null));
    },
    counted: ({ track, entryId, playedAt }) => {
      const user = account();
      if (!user) return;
      void outbox
        ?.addPlay(user, {
          id: playId(),
          track_id: track.id,
          recording_id: track.recording_id,
          played_at: playedAt.toISOString(),
          entry_id: entryId,
        })
        .then(countUnsent)
        .catch(() => undefined);
    },
  };

  // --- favorites -------------------------------------------------------------------------------

  /** Without a connection the app holds the favorites itself (decision 10). */
  async function keepFavorites(user: string): Promise<void> {
    const marked = reactive(new Set<string>());
    const known = index
      ? await orElse(index.favorites.where('account').equals(user).toArray(), [])
      : [];
    for (const favorite of known) marked.add(favorite.name);
    const waiting = (await outbox!.read(user).catch(() => null))?.favorites ?? {};
    for (const [name, change] of Object.entries(waiting)) {
      if (change.favorite) marked.add(name);
      else marked.delete(name);
    }
    if (!state.offline) return;
    useFavoritesStore().keep({
      has: (name) => marked.has(name),
      async set(type, id, on) {
        const name = `${type}:${id}`;
        if (on) {
          marked.add(name);
          await index?.favorites.put({ account: user, name }).catch(() => undefined);
        } else {
          marked.delete(name);
          await index?.favorites.delete([user, name]).catch(() => undefined);
        }
        // The outbox is what counts: without the index the change is not lost.
        await outbox?.setFavorite(user, {
          target_type: type,
          target_id: id,
          favorite: on,
          changed_at: new Date().toISOString(),
        });
        await countUnsent();
      },
    });
  }

  function available(features: string[] | undefined): void {
    if (!features?.length) return;
    // The Android app also needs a server that knows how its player goes without it.
    state.available = features.includes(platform().player ? 'offline-player' : 'offline');
    if (!state.available) return;
    usePlayerStore().useOffline(support);
    void connected();
  }

  /** Whether this app has something to show without the server. */
  async function hasContent(): Promise<boolean> {
    if (!index || !profile || !getServices().session.stored) return false;
    const marks = index.marks.where('account').equals(profile.id);
    return (await orElse(marks.count(), 0)) > 0;
  }

  // --- the connection ------------------------------------------------------------------------

  const renewal: RenewalWatch = async (send) => {
    if (!(await hasContent())) return send();
    if (!(await reach!.probe())) {
      if (!state.offline && reach!.needed > 1) void reach!.confirm();
      return null;
    }
    const slow = setTimeout(() => reach!.lose(), RENEWAL_MS);
    const answer = await send().finally(() => clearTimeout(slow));
    if (answer && answer.response.status >= 500) reach!.lose();
    return answer;
  };

  function watchLink(connection: ConnectionState): void {
    if (connection !== 'connecting' && connection !== 'reconnecting') {
      if (linkTimer) clearTimeout(linkTimer);
      linkTimer = null;
    } else if (!linkTimer && !state.offline) {
      linkTimer = setTimeout(() => {
        linkTimer = null;
        void check();
      }, LINK_DOWN_MS);
    }
  }

  /** Ask until it is clear whether the connection is lost; true if it is. */
  async function check(): Promise<boolean> {
    if (state.offline) return true;
    if (!reach || !(await hasContent())) return false;
    const lost = await reach.confirm();
    if (lost) await enter();
    return state.offline;
  }

  function enter(): Promise<void> {
    entering ??= goOffline().finally(() => (entering = null));
    return entering;
  }

  async function goOffline(): Promise<void> {
    if (state.offline) return;
    const before = signIns;
    const kept = await keptQueue();
    if (!(await hasContent())) return;
    // Signed in or out while the index was asked: the server has answered after all.
    if (signIns !== before || !getServices().session.stored) return;
    state.offline = true;
    useAuthStore().offlineAccount = profile;
    abort?.abort();
    usePlayerStore().detach(true, kept);
    returnTimer = setInterval(() => void tryReturn(), RETURN_MS);
    await publish();
    // Signed out meanwhile.
    if (profile) await keepFavorites(profile.id);
  }

  /** The offline mode ends when a probe and the renewal of the session succeed. */
  async function tryReturn(): Promise<void> {
    if (!state.offline || !(await reach?.probe())) return;
    // Its answer arrives in `signIn`, also if the server refuses.
    await getServices()
      .session.refresh()
      .catch(() => undefined);
  }

  function leave(): void {
    state.offline = false;
    useAuthStore().offlineAccount = null;
    if (returnTimer) clearInterval(returnTimer);
    returnTimer = null;
  }

  function signIn(user: User | null): void {
    signIns += 1;
    if (user) {
      void remember(user);
      if (state.offline) {
        leave();
        void connected();
      }
      return;
    }
    if (getServices().session.stored) return;
    // Signed out: nothing of the offline content is shown.
    stopSync();
    useFavoritesStore().keep(null);
    profile = null;
    preferStored = null;
    state.waiting = state.stopped = false;
    void index?.removeProfile();
    state.content = false;
    state.status = {};
    if (state.offline) {
      leave();
      void router?.replace({ name: 'login' });
    }
  }

  async function remember(user: User): Promise<void> {
    const { id, display_name, role } = user;
    if (profile && profile.id !== id) {
      stopSync();
      preferStored = null;
    }
    profile = { id, display_name, role };
    await index?.saveProfile(profile).catch(() => undefined);
    await publish();
    await readOrder();
  }

  /** After a connection to the server: what has to happen then, one run at a time. */
  function connected(): Promise<void> {
    connecting ??= afterConnection().finally(() => (connecting = null));
    return connecting;
  }

  /** Order after a connection: what happened, then the queue, then the sync. */
  async function afterConnection(): Promise<void> {
    const { session } = getServices();
    if (state.offline || !session.signedIn) return;
    // The queue only after the plays: the takeover forgets what the server has counted.
    const sent = await send();
    // Lost again meanwhile (the app's queue and favorites stay), or disposed of.
    if (state.offline || !reach) return;
    if (!sent) {
      retry();
      return;
    }
    useFavoritesStore().keep(null);
    if (!(await usePlayerStore().rejoin())) retry();
    // Counted while the queue was on its way.
    else await send();
    if (state.available) {
      follow();
      void syncNow();
    }
  }

  /** The outbox of the signed-in account; the others wait for theirs. */
  async function send(): Promise<boolean> {
    const { session, api } = getServices();
    const user = session.state.user?.id;
    if (!outbox || !user) return false;
    const flushed = await outbox
      .flush(user, api, () => session.state.user?.id === user)
      .catch(() => false);
    await countUnsent();
    return flushed;
  }

  /** What is left of every account that has used offline content here: an outbox outlives it. */
  async function countUnsent(): Promise<void> {
    if (!index || !outbox) return;
    const accounts = new Set<string>(profile ? [profile.id] : []);
    const keys = await orElse(index.keys.toCollection().primaryKeys(), []);
    for (const [user] of keys) accounts.add(user);
    for (const user of await orElse(index.queues.toCollection().primaryKeys(), [])) {
      accounts.add(user);
    }
    const unsent = { plays: usePlayerStore().unsentPlays, favorites: 0 };
    for (const user of accounts) {
      const data = await outbox.read(user).catch(() => null);
      unsent.plays += data?.plays.length ?? 0;
      unsent.favorites += Object.keys(data?.favorites ?? {}).length;
    }
    state.unsent = unsent;
  }

  /** The server has not taken what was sent: try again. */
  function retry(): void {
    retryTimer ??= setTimeout(() => {
      retryTimer = null;
      void connected();
    }, RETURN_MS);
  }

  // --- the sync --------------------------------------------------------------------------------

  function follow(): void {
    followFavorites();
    marks ??= mirrorRows(getServices().sync, 'offline.marks', {}, (rows) => {
      markRows = rows as unknown as OfflineMarkRow[];
      const key = markRows
        .map((row) => `${row.target_type}:${row.target_id}:${row.track_count}`)
        .sort()
        .join();
      // Other marks or another number of tracks: what the running run stores is out of date.
      // Any other news of a mark is read by a run after it.
      const changed = marksKey !== null && key !== marksKey;
      marksKey = key;
      state.marked = markRows.map((row) => markName(row.target_type, row.target_id));
      void (changed ? restartSync() : syncNow());
    });
  }

  /** The index holds the favorites as they are, for the time without a connection. */
  function followFavorites(): void {
    const user = getServices().session.state.user?.id;
    if (!user) return;
    favorites ??= mirrorRows(getServices().sync, 'personal.favorites', {}, (rows) => {
      const found = (rows as unknown as FavoriteRow[]).map((row) => ({
        account: user,
        name: `${row.target_type}:${row.target_id}`,
      }));
      void index
        ?.transaction('rw', index.favorites, async () => {
          await index!.favorites.where('account').equals(user).delete();
          await index!.favorites.bulkPut(found);
        })
        .catch(() => undefined);
    });
  }

  async function readOrder(): Promise<void> {
    const order = await files?.orderState?.().catch(() => null);
    if (order) followOrder(order);
  }

  /** What the native part does with its order, as it says while the app is visible. */
  function followOrder(order: OfflineOrderState): void {
    if (order.account !== account()) return;
    const { active, done, total, received, expected, ended } = order;
    state.waiting = !ended && order.waiting;
    state.stopped = !ended && order.stopped;
    if (active) {
      state.syncing = true;
      state.progress = { done, total, received, expected };
    } else if (!run) {
      // A run that reads the marks shows for itself.
      state.syncing = false;
      state.progress = null;
    }
    // An empty order has nothing to tell.
    if (!ended || total === 0 || order.id === endedOrder) return;
    endedOrder = order.id;
    if (ended !== 'refused') {
      refused = false;
      void schedule();
    } else if (!refused) {
      // A new ticket and order, once: a server that refuses again waits for the next run.
      refused = true;
      void syncNow();
    }
  }

  function stopSync(): void {
    favorites?.close();
    favorites = null;
    abort?.abort();
    again = false;
    marks?.close();
    marks = null;
    markRows = null;
    marksKey = null;
    state.marked = null;
  }

  /** What the sync stores has changed: stop the running run, which removes nothing, and start
   * again. Its partial files go on where they were. */
  function restartSync(): Promise<void> {
    abort?.abort();
    return syncNow();
  }

  /** Run a sync now, or again after the one that runs, which is not disturbed. `byUser`: also
   * what "Stop" has ended goes on. */
  function syncNow(byUser = false): Promise<void> {
    ordering = true;
    asked ||= byUser;
    return schedule();
  }

  /** A run; without `syncNow` before it, one that only takes the result of an order. */
  function schedule(): Promise<void> {
    again = true;
    run ??= (async () => {
      while (again) {
        again = false;
        const order = ordering;
        ordering = false;
        await syncOnce(order).catch(() => undefined);
      }
    })().finally(() => (run = null));
    return run;
  }

  async function syncOnce(order: boolean): Promise<void> {
    const { session, api } = getServices();
    const user = session.state.user;
    if (!files || !index || !user || !markRows || !state.available || state.offline) return;
    const controller = (abort = new AbortController());
    const { data: settings } = await api.GET('/api/v1/me/device-settings');
    if (!settings || controller.signal.aborted) return;
    preferStored = settings.prefer_offline ?? true;
    const byUser = asked;
    state.syncing = true;
    try {
      const outcome = await runSync({
        account: user.id,
        api,
        files,
        index,
        marks: markRows,
        limit: settings.offline_limit_bytes ?? null,
        coverPath,
        playing,
        unmeteredOnly: settings.wifi_only_sync,
        preferStored,
        asked: byUser,
        takeOnly: !order,
        signal: controller.signal,
        progress: (progress) => {
          // The first report follows the writing of the index: the pages read it again.
          if (!state.progress) void publish();
          else if (progress.done !== state.progress.done) publishSoon();
          state.progress = progress;
        },
      });
      if (outcome.completed || outcome.problem) state.problem = outcome.problem;
      // Kept until an order was handed over with it, also if it came during this run.
      if (outcome.completed && order && byUser) asked = false;
    } finally {
      state.syncing = false;
      state.progress = null;
      await publish();
    }
  }

  /** How often the pages hear of a running download. */
  function publishSoon(): void {
    publishTimer ??= setTimeout(() => {
      publishTimer = null;
      // Only the status: the pages do not read all rows again for every file.
      void publish(false);
    }, PUBLISH_MS);
  }

  /** Tell the interface what the index holds for the account that is shown. */
  async function publish(rows = true): Promise<void> {
    const user = account();
    const found = index;
    const status: Record<string, MarkStatus> = {};
    // Downloads change what is stored, not which tracks there are.
    if (rows) trackIds = new Map();
    const listed = trackIds;
    if (found && user) {
      const marked = await orElse(found.marksOf(user), []);
      const stored = await orElse(found.storedTracks(user), new Set<string>());
      for (const mark of marked) {
        let ids = listed.get(mark.mark);
        if (!ids) {
          const tracks = await orElse(found.tracksOf(user, mark.mark), []);
          ids = tracks.map((track) => track.track_id);
          listed.set(mark.mark, ids);
        }
        status[mark.mark] = {
          total: ids.length,
          stored: ids.filter((id) => stored.has(id)).length,
          missingBytes: mark.missingBytes,
          outdated: mark.outdated,
          unavailable: mark.unavailable,
        };
      }
    }
    state.status = status;
    state.content = Object.keys(status).length > 0;
    if (rows) state.revision += 1;
  }

  /** The offline content of the account that is shown, as the index has it. */
  async function content(): Promise<{
    marks: IndexedMark[];
    tracks: Map<string, IndexedTrack[]>;
    stored: Set<string>;
  }> {
    const user = account();
    const tracks = new Map<string, IndexedTrack[]>();
    if (!index || !user) return { marks: [], tracks, stored: new Set() };
    const marked = await orElse(index.marksOf(user), []);
    marked.sort((a, b) => a.created_at.localeCompare(b.created_at));
    for (const mark of marked) {
      tracks.set(mark.mark, await orElse(index.tracksOf(user, mark.mark), []));
    }
    return { marks: marked, tracks, stored: await orElse(index.storedTracks(user), new Set()) };
  }

  /** The bytes all offline content of this computer takes, and what downloads may still use. */
  async function storage(): Promise<{ used: number; free: number }> {
    if (!files) return { used: 0, free: 0 };
    const list = await files.list();
    const used = [...list.complete, ...list.partial].reduce((sum, file) => sum + file.size, 0);
    return { used, free: await files.freeSpace() };
  }

  /**
   * End all marks of this account on this device and delete the files nobody else needs. The
   * outboxes and the content of other accounts stay. False if the server was not reached.
   */
  async function removeAll(): Promise<boolean> {
    const { api } = getServices();
    if (state.offline || !markRows) return false;
    for (const row of markRows) {
      const sent = await api
        .DELETE('/api/v1/offline/marks/{target_type}/{target_id}', {
          params: { path: { target_type: row.target_type, target_id: row.target_id } },
        })
        .catch(() => null);
      if (!sent || (!sent.response.ok && sent.response.status !== 404)) return false;
    }
    markRows = [];
    marksKey = '';
    state.marked = [];
    await restartSync();
    return true;
  }

  /** Delete the offline content of every other account of this computer; outboxes stay. */
  async function removeOthers(): Promise<void> {
    const user = account();
    if (!files || !index || !user) return;
    await files.removeOtherLists(user);
    await files.remove(playing());
    const found = index;
    await found.transaction('rw', found.marks, found.tracks, found.keys, async () => {
      for (const table of [found.marks, found.tracks, found.keys]) {
        await table.where('account').notEqual(user).delete();
      }
    });
  }

  const playing = (): string[] => [usePlayerStore().playingFile()].filter((name) => name !== null);

  async function coverPath(imageId: string): Promise<string | null> {
    const grant = useImageGrant();
    if (!grant.grant) await grant.refresh();
    return grant.url(imageId, 600)?.slice(platform().serverBase().length) ?? null;
  }

  /** Stop everything for good: the app leaves its server, or a test ends. */
  function dispose(): void {
    stopSync();
    usePlayerStore().useOffline(null);
    if (retryTimer) clearTimeout(retryTimer);
    retryTimer = null;
    if (publishTimer) clearTimeout(publishTimer);
    publishTimer = null;
    for (const undo of cleanup.splice(0)) undo();
    if (linkTimer) clearTimeout(linkTimer);
    if (returnTimer) clearInterval(returnTimer);
    if (syncTimer) clearInterval(syncTimer);
    linkTimer = returnTimer = syncTimer = null;
    if (reach) getServices().session.aroundRefresh = null;
    reach?.stop();
    reach = null;
    // Nothing of this run writes into the index any more.
    index?.close();
  }

  /** The app changes its server: the index goes with it (the native part deletes the files). */
  async function discard(): Promise<void> {
    dispose();
    await run?.catch(() => undefined);
    await index?.delete();
    index = null;
  }

  return {
    begin,
    check,
    tryReturn,
    syncNow,
    content,
    storage,
    removeAll,
    removeOthers,
    dispose,
    discard,
  };
});
