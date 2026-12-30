import type {
  LibraryTrackRow,
  PlayQueueEntryRow,
  PlayQueueStateRow,
  Schemas,
} from '@anthology/api-types';
import { defineStore } from 'pinia';
import { computed, reactive, ref, shallowRef } from 'vue';

import { serverUrl } from '@/platform/address';
import { getServices } from '@/services';
import { type Mirror, mirrorRows } from '@/sync/mirror';
import type { Subscription } from '@/sync/subscription';

import {
  type Advance,
  type AudioFailure,
  type AudioLike,
  type AudioSnapshot,
  createAudio,
  type NativeAudio,
  type PauseReason,
} from './audio';
import {
  countsAfter,
  currentEntry,
  emptyQueue,
  inserted,
  type LocalQueue,
  MAX_ENTRIES,
  neighbour,
  removed,
  replaced,
} from './localQueue';
import {
  createNativePlayer,
  describeTrack,
  GIVE_UP_MS,
  type NativePlayer,
  RETRY_MAX_MS,
  RETRY_MS,
  serverOrigin,
} from './nativePlayer';
import type { OfflineSupport } from './offlineSupport';

export type PlayRule = NonNullable<Schemas['StartIn']['rule']>;
export type Problem = 'unplayable' | 'missing' | 'notStored';

/** Report the position this often while playing (spec: playback, Resume). */
export const REPORT_MS = 15_000;
/** URLs are renewed when they expire within this time (spec: Short-lived client media URLs). */
export const RENEW_MS = 5 * 60_000;
/** "Previous" restarts the track after this much of it (spec: Player controls). */
export const RESTART_MS = 3_000;
/** While a zone plays, the shown position advances this often between server reports. */
export const REMOTE_TICK_MS = 500;
/** While playing, the app stores where it is this often (spec: offline). */
export const SAVE_MS = 15_000;

/** An answer that stays the same however often the request is sent. */
function refusedForGood(status: number): boolean {
  return status >= 400 && status < 500 && ![401, 403, 408, 429].includes(status);
}
/** A stream that ends this much before its track is over has broken off. */
const BROKEN_OFF_MS = 2_000;
/** The answers of a proxy that cannot reach the server: as good as none. */
const GATEWAY = [502, 503, 504];
/** `MediaError.MEDIA_ERR_NETWORK` of the HTML element. */
const MEDIA_ERR_NETWORK = 2;
/** Without a native player, a skip waits this long at most for the one before it. */
const SKIP_WAIT_MS = 5_000;

interface SignedUrl {
  url: string | null;
  expires: number;
  /** Names the audio, so that a stored file of the same can be played instead. */
  key: string | null;
}

/**
 * The player of this device: the queue lives on the server (`playback.state` with the
 * current entry), the audio plays here. Starting, skipping and reporting go over REST; the
 * state stream answers with the new current entry, which the player then loads.
 *
 * While the device controls an output zone (`output_zone_id`), it is a remote control (spec:
 * Remote control): no audio plays here, the state shows the zone's queue, and play, pause,
 * seek and skip change the zone's queue, which the server's zone player carries out.
 *
 * An installed app with offline content (`offlineSupport.ts`) has a second kind of queue: its
 * own (`local`), which it plays without a connection (spec: offline). While it does, the state
 * stream is ignored; on the return the queue is handed back to the server.
 */
export const usePlayerStore = defineStore('player', () => {
  const state = shallowRef<PlayQueueStateRow | null>(null);
  const loaded = ref<string | null>(null);
  const playing = ref(false);
  const positionMs = ref(0);
  const durationMs = ref(0);
  const volume = ref(1);
  const problems = reactive(new Map<string, Problem>());
  const message = ref<'shortened' | 'notStored' | 'output_offline' | 'output_failed' | null>(null);
  /** Whether the bar offers seeking; false only while a native player cannot. */
  const seekable = ref(true);

  let audio: AudioLike | null = null;
  let subscription: Subscription | null = null;
  let stopListening: (() => void) | null = null;
  let reportTimer: ReturnType<typeof setInterval> | null = null;
  // The user wants sound: play what gets loaded (false after a reload: resume paused).
  const intent = ref(false);
  let pendingSeek: number | null = null;
  const urls = new Map<string, SignedUrl>();
  const now = () => Date.now();
  // Remote control: the zone's position at the time it arrived.
  let remoteAt = 0;
  let remoteTimer: ReturnType<typeof setInterval> | null = null;

  // Offline content.
  let support: OfflineSupport | null = null;
  /** The app's own queue while it plays that one. */
  const local = shallowRef<LocalQueue | null>(null);
  /** The app's copy of the server's queue, from which its own starts. */
  let copy: LocalQueue['entries'] | null = null;
  let mirror: Mirror | null = null;
  let mirrored: string | null = null;
  /** The audio is streamed from the server and not read from a file. */
  let streaming = false;
  let savedAt = 0;
  /** The audio element was emptied on purpose; an error event it reports then says nothing. */
  let silenced = false;
  /** The stream has run out of data or failed. */
  let starved = false;
  /** The offline mode was entered since the app's queue was begun, or it was changed. */
  let takeOver = false;
  /** A takeover is on its way; `changed`: the queue changed since it was sent. */
  let handing = false;
  let changed = false;
  /** The entry that played when the connection was lost. */
  let lostEntry: string | null = null;
  /** After a takeover: rows of the old queue are still ignored. */
  let awaited: { generation: string; track: string | null } | null = null;
  /** The queue that was handed over last. */
  let handed: LocalQueue | null = null;
  /** The track that plays is gone from the queue: it is shown until it has ended. */
  const finishing = shallowRef<LibraryTrackRow | null>(null);

  // Failures (change android-app, decision 5).
  /** The source of the audio element is dead or missing: "play" loads anew. */
  let broken = false;
  /** The entry whose address was already renewed after a refusal. */
  let renewed: string | null = null;
  /** An entry to load once the state names it: a native player was on it before the store. */
  let rowAwaited: string | null = null;
  /** Counts loads: an older one is dropped. */
  let loads = 0;

  // Skips. They are sent one after the other, so that each names the entry it starts from.
  let skipping: Promise<unknown> = Promise.resolve();
  let skipsOnTheirWay = 0;
  /** Those of them that `step` asked for. */
  let skipsAsked = 0;
  /** A skip was answered and the state does not name its entry yet. */
  let ahead: { from: string; to: string | null } | null = null;

  // Native player.
  let native: NativePlayer | null = null;
  /** Until the snapshot is read, events of the player wait. */
  let resuming: symbol | null = null;
  /** The track the player has gone on to, until the state names it. */
  const arrived = shallowRef<LibraryTrackRow | null>(null);
  let reportedAt = 0;
  /** A report waits for the skips, or got no answer. */
  let reportDue = false;
  let unreported = false;
  let stopOpening: (() => void) | null = null;
  let stopWatching: (() => void) | null = null;

  const current = computed(() => {
    if (local.value) return currentEntry(local.value)?.track ?? null;
    return finishing.value ?? arrived.value ?? state.value?.current ?? null;
  });
  /** The zone this device controls; null: it plays itself. */
  const outputZone = computed(() => (local.value ? null : (state.value?.output_zone_id ?? null)));
  /**
   * The user wants to hear sound from this device: also between two tracks, not when paused
   * and not while a zone plays (spec: client-apps, Playback with a closed window).
   */
  const wanted = computed(() => intent.value && outputZone.value === null);

  function api() {
    return getServices().api;
  }

  // --- audio ------------------------------------------------------------------------------

  function attach(): AudioLike {
    if (audio) return audio;
    const element = createAudio();
    element.volume = volume.value;
    if (element.native) bindNative(element, element.native);
    // While a zone plays, the state comes from the zone queue: events of the silenced local
    // audio (a late `pause` after the handover) must not change it.
    const here = () => outputZone.value === null;
    element.addEventListener('timeupdate', () => {
      if (!here()) return;
      positionMs.value = Math.round(element.currentTime * 1000);
      starved = false;
      native?.sound();
      countIfPlayed();
      // A crash costs no more than this.
      if (support && now() - savedAt >= SAVE_MS) persist();
      if (!native) return;
      // Timers slow down on a hidden page.
      if (playing.value && now() - reportedAt >= REPORT_MS) void report();
      void native.prepare();
    });
    element.addEventListener('waiting', () => {
      starved = true;
      if (local.value && streaming) void fromStored();
    });
    element.addEventListener('playing', () => {
      starved = false;
      broken = false;
      renewed = null;
      native?.sound();
    });
    element.addEventListener('durationchange', () => {
      // A native player does not know the length of every file.
      durationMs.value = Number.isFinite(element.duration)
        ? Math.round(element.duration * 1000)
        : native
          ? (current.value?.duration_ms ?? 0)
          : 0;
    });
    element.addEventListener('loadedmetadata', () => {
      if (pendingSeek !== null) element.currentTime = pendingSeek / 1000;
      pendingSeek = null;
    });
    element.addEventListener('play', () => {
      if (!here()) return;
      playing.value = true;
      if (element.native?.reason === 'user') startedByControls();
    });
    element.addEventListener('pause', () => {
      if (!here()) return;
      playing.value = false;
      if (element.native?.reason) pausedByPlayer(element.native.reason);
    });
    element.addEventListener('ended', () => {
      if (!here()) return;
      const cut = element.currentTime * 1000 < durationMs.value - BROKEN_OFF_MS;
      // The player may have gone on before the store heard of it.
      takeAdvances();
      if (local.value && streaming && cut) void fromStored();
      else void step(1, loaded.value ?? undefined);
    });
    element.addEventListener('error', () => void failed());
    audio = element;
    // A native player has the system's controls itself.
    if (!element.native) mediaSession();
    return element;
  }

  // --- state from the server ------------------------------------------------------------

  function start(): void {
    if (subscription || resuming) return;
    const element = attach();
    if (!element.native) {
      subscribe();
      return;
    }
    // What the player holds is read before the state of the server can replace it.
    const mine = (resuming = Symbol());
    void element.native
      .snapshot()
      .catch(() => null)
      .then((snapshot) => {
        if (resuming !== mine) return;
        resuming = null;
        takeUp(element, snapshot);
        subscribe();
      });
  }

  function subscribe(): void {
    if (native) {
      stopOpening = getServices().sync.connection.onOpen(() => {
        if (unreported) void report();
        native?.retryPrepare();
      });
    }
    subscription = getServices().sync.subscribe('playback.state', {}, [0, 1], { cache: false });
    stopListening = subscription.onChange(() => onState());
    reportTimer = setInterval(() => {
      if (playing.value && !outputZone.value) void report();
    }, REPORT_MS);
    remoteTimer = setInterval(() => {
      if (outputZone.value && playing.value) {
        positionMs.value = Math.min(
          (state.value?.position_ms ?? 0) + (now() - remoteAt),
          durationMs.value || Number.MAX_SAFE_INTEGER,
        );
      }
    }, REMOTE_TICK_MS);
  }

  function stop(): void {
    resuming = null;
    loads += 1;
    stopOpening?.();
    stopOpening = null;
    native?.forgetPrepared();
    native?.sound();
    closeMirror();
    local.value = null;
    awaited = null;
    finishing.value = null;
    takeOver = false;
    lostEntry = null;
    stopListening?.();
    if (subscription) getServices().sync.unsubscribe(subscription);
    subscription = null;
    if (reportTimer) clearInterval(reportTimer);
    reportTimer = null;
    if (remoteTimer) clearInterval(remoteTimer);
    remoteTimer = null;
    intent.value = false;
    halt();
  }

  /** Before the client ends: silence this device and tell the server where it stopped. */
  async function leave(): Promise<void> {
    // A zone's queue is left as it is: the zone plays on.
    const here = outputZone.value === null && loaded.value !== null && Boolean(audio?.src);
    // The app's own queue is kept here.
    if (local.value) persist();
    const own = local.value !== null;
    const position = positionNow();
    stop();
    if (here && !own) await report(position);
  }

  /** The app leaves its server: a native player is silenced for good. */
  async function release(): Promise<void> {
    if (!native) {
      stop();
      return;
    }
    // The position first; a server that is gone does not hold the app back.
    let timer: ReturnType<typeof setTimeout> | undefined;
    await Promise.race([
      leave().catch(() => undefined),
      new Promise<void>((resolve) => (timer = setTimeout(resolve, 1_000))),
    ]);
    clearTimeout(timer);
    forgetPlayer();
  }

  function onState(): void {
    // The stream still names the queue of before the connection was lost.
    if (local.value) return;
    const row = (subscription?.rows.get(0) as PlayQueueStateRow | undefined) ?? null;
    if (native && row && !row.output_zone_id && row.current_entry_id) {
      // Changes of track on their way: the server does not know them all yet.
      if (native.late(row.current_entry_id)) return;
      native.moved();
    }
    // The subscription has not delivered its row yet: a player that was taken over plays on.
    if (native && !row && subscription?.total !== 0) return;
    if (awaited) {
      if (row?.generation !== awaited.generation) return;
      adopted(row);
      return;
    }
    const wasRemote = outputZone.value !== null;
    state.value = subscription?.total === 0 ? null : row;
    arrived.value = null;
    keepCopy();
    persist();
    if (finishing.value) {
      void native?.prepare();
      return;
    }
    if (row?.output_zone_id) {
      remote(row);
      return;
    }
    if (wasRemote) {
      // Playback came back to this device: load where the zone stopped, paused.
      loaded.value = null;
      intent.value = false;
      // A native player was cleared when the zone took over.
      if (!native) silence();
    }
    const entry = row?.current_entry_id ?? null;
    if (entry === null) {
      // The queue was emptied: there is nothing left to hear.
      if (loaded.value !== null) {
        intent.value = false;
        halt();
        loaded.value = null;
      }
      void native?.prepare();
      return;
    }
    if (entry !== loaded.value) {
      ahead = null;
      void load(entry, loaded.value === null ? row!.position_ms : 0);
    } else if (rowAwaited === entry) void load(entry, positionMs.value);
    else void native?.prepare();
  }

  /** Show the zone's state; the audio of this device stays silent. */
  function remote(row: PlayQueueStateRow): void {
    // While a zone plays, a native player plays nothing and shows nothing.
    if (native?.holding) {
      halt();
      native.clear();
      urls.clear();
      loads += 1;
    } else if (audio && !audio.paused) audio.pause();
    intent.value = false;
    seekable.value = true;
    loaded.value = row.current_entry_id;
    playing.value = row.playing;
    positionMs.value = row.position_ms;
    durationMs.value = row.current?.duration_ms ?? 0;
    remoteAt = now();
    updateMetadata();
  }

  /** Commands of the remote control: the zone queue's new state. */
  async function command(change: { positionMs?: number; playing?: boolean }): Promise<void> {
    const row = state.value;
    if (!row?.current_entry_id) return;
    const position = change.positionMs ?? positionMs.value;
    const wantPlaying = change.playing ?? playing.value;
    positionMs.value = position;
    playing.value = wantPlaying;
    await api().PUT('/api/v1/playback/state', {
      body: { current_entry_id: row.current_entry_id, position_ms: position, playing: wantPlaying },
    });
  }

  async function signed(ids: string[]): Promise<Map<string, SignedUrl>> {
    const missing = ids.filter((id) => {
      const known = urls.get(id);
      return !known || known.expires - now() < RENEW_MS;
    });
    if (missing.length) {
      const { data, response } = await api().POST('/api/v1/playback/urls', {
        body: { entry_ids: missing },
      });
      // No answer of the server itself: the app goes on with its own files.
      if (GATEWAY.includes(response.status) || (support && response.status >= 500)) {
        throw new Error('unreachable');
      }
      for (const item of data ?? []) {
        urls.set(item.entry_id, {
          url: item.url,
          expires: item.expires_at ? Date.parse(item.expires_at) : now(),
          key: item.file_key ?? null,
        });
      }
    }
    return urls;
  }

  async function load(entry: string, fromMs: number): Promise<void> {
    const element = attach();
    const turn = ++loads;
    const stale = () => turn !== loads || loaded.value !== entry || Boolean(local.value);
    broken = false;
    rowAwaited = null;
    // What is prepared follows the entry that is left: "next" must not lead there.
    native?.forgetPrepared();
    loaded.value = entry;
    positionMs.value = fromMs;
    // Without its row nothing is known about the track yet, so nothing is marked.
    if (native && !arrived.value && state.value?.current_entry_id !== entry) {
      broken = true;
      rowAwaited = entry;
      return;
    }
    durationMs.value = current.value?.duration_ms ?? 0;
    updateMetadata();
    if ((current.value?.format ?? null) === null) {
      problems.set(entry, 'missing');
      halt();
      await advance();
      return;
    }
    const next = state.value?.next_entry_id;
    const wanted = signed(next ? [entry, next] : [entry]);
    const known = support ? await support.ask(wanted) : await wanted.catch(() => null);
    if (stale()) return;
    if (!known) {
      if (support) await goOn();
      // Not waited for: "play" must not hang while the connection is gone.
      else void unanswered(entry, stale);
      return;
    }
    const url = known.get(entry)?.url ?? null;
    if (url === null) {
      // The server found no delivery: its transcode failed (spec: Formats the device cannot
      // play).
      problems.set(entry, 'unplayable');
      halt();
      await advance();
      return;
    }
    // The same audio may be stored here (spec: playback, Playback on this device).
    const key = known.get(entry)?.key;
    const track = current.value?.id;
    const own = support && key && track ? await support.fileUrl(track, key) : null;
    if (stale()) return;
    if (native && current.value) {
      native.claim();
      element.native!.describe(entry, describeTrack(current.value));
    }
    await startAudio(own ?? serverUrl(url), fromMs, own === null);
    if (stale()) return;
    native?.sound();
    seekable.value = element.native?.seekable ?? true;
    void native?.prepare();
  }

  /** The addresses got no answer: nothing is marked, entry and position stay. */
  async function unanswered(entry: string, stale: () => boolean): Promise<void> {
    halt();
    broken = true;
    if (!native) {
      // The browser does not start it by itself.
      intent.value = false;
      playing.value = false;
      return;
    }
    if (intent.value) native.stall();
    await native.reopened(RETRY_MS);
    if (!stale()) await load(entry, positionMs.value);
  }

  /** Put a file or a stream into the audio element, and play it if the user wants sound. */
  async function startAudio(url: string, fromMs: number, stream: boolean): Promise<void> {
    const element = attach();
    pendingSeek = fromMs > 0 ? fromMs : null;
    streaming = stream;
    starved = silenced = broken = false;
    element.src = url;
    // A new source drops what was prepared behind the old one.
    native?.forgetPrepared();
    if (intent.value) await element.play().catch(() => undefined);
  }

  /** Past an entry that cannot play: on to the next one while the user wants sound. */
  async function advance(): Promise<void> {
    if (intent.value) await step(1, loaded.value ?? undefined);
  }

  /** `from`: the entry that ended or failed; without it, the one that plays now. */
  async function step(by: 1 | -1, from?: string): Promise<void> {
    if (local.value) {
      await localStep(by);
      return;
    }
    if (finishing.value) {
      finishing.value = null;
      // The new current entry is the next one.
      if (loaded.value) await load(loaded.value, 0);
      else halt();
      return;
    }
    if (outputZone.value) {
      const skip = api().POST('/api/v1/playback/skip', { body: { by, playing: playing.value } });
      await (support ? support.ask(skip) : skip);
      return;
    }
    takeAdvances();
    skipsAsked += 1;
    try {
      await inTurn(() => skip(by, from));
    } finally {
      skipsAsked -= 1;
    }
  }

  /** Run one skip after the other. */
  function inTurn(work: () => Promise<void>): Promise<void> {
    let before: Promise<unknown> | null = skipsOnTheirWay ? skipping : null;
    // A connection that hangs must not hold the button for ever. A native player repeats its
    // skips, so their order counts.
    if (before && !native) {
      before = Promise.race([before, new Promise((resolve) => setTimeout(resolve, SKIP_WAIT_MS))]);
    }
    skipsOnTheirWay += 1;
    const run = (before ? before.then(work) : work()).finally(() => (skipsOnTheirWay -= 1));
    skipping = run.catch(() => undefined);
    return run;
  }

  async function skip(by: 1 | -1, from?: string): Promise<void> {
    if (local.value) {
      await localStep(by);
      return;
    }
    // The entry that ended was left meanwhile.
    if (from !== undefined && from !== loaded.value) return;
    const behind = from === undefined && ahead !== null && ahead.from === loaded.value;
    const origin = from ?? (behind ? ahead!.to : loaded.value);
    // Where the current entry was left: it may complete a play (spec: personal-data).
    const position = behind ? 0 : Math.round((audio?.currentTime ?? 0) * 1000);
    const answer = await sendSkip(() => ({
      by,
      playing: intent.value,
      position_ms: position,
      ...(origin ? { from_entry_id: origin } : {}),
    }));
    if (support && (!answer || answer.response.status >= 500)) {
      await skipAlone(by);
      return;
    }
    const data = answer?.data;
    if (!data) return;
    // "Previous" leads back to an entry that was left: its row is news again.
    if (data.current_entry_id && native?.returned(data.current_entry_id)) onState();
    const here = loaded.value === origin || behind;
    if (here && loaded.value && data.current_entry_id !== loaded.value) {
      ahead = { from: loaded.value, to: data.current_entry_id };
    }
    // At the end of the queue the server keeps the last entry and stops.
    if (by === 1 && here && data.current_entry_id === origin) {
      intent.value = false;
      halt();
      if (audio) audio.currentTime = 0;
    }
  }

  /**
   * Send a skip. It names its entry, so a native player sends it again until there is an
   * answer; null if it was given up.
   */
  async function sendSkip(body: () => Schemas['SkipIn']) {
    const mine = native?.generation;
    for (let delay = RETRY_MS; ; delay = Math.min(delay * 2, RETRY_MAX_MS)) {
      const sent = api().POST('/api/v1/playback/skip', { body: body() });
      const answer = support ? await support.ask(sent) : await sent.catch(() => null);
      if (!native || (answer && !GATEWAY.includes(answer.response.status))) return answer;
      if (intent.value && !playing.value) native.stall();
      // Playback was ended meanwhile: the skip belongs to what is gone.
      if (mine !== native.generation) return null;
      await native.reopened(delay);
      if (mine !== native.generation) return null;
    }
  }

  async function report(at?: number): Promise<void> {
    if (local.value) {
      persist();
      return;
    }
    // After a takeover the server's row says first which track the entry is.
    if (!loaded.value || awaited || finishing.value) return;
    // The server does not know the entry yet: the report waits for the skip.
    if (native?.pending) {
      reportDue = true;
      return;
    }
    reportedAt = now();
    unreported = false;
    const sent = api().PUT('/api/v1/playback/state', {
      body: {
        current_entry_id: loaded.value,
        position_ms: at ?? positionNow(),
        playing: intent.value,
      },
    });
    const answer = support ? await support.ask(sent) : await sent.catch(() => null);
    if (!answer || GATEWAY.includes(answer.response.status)) unreported = true;
  }

  /** Before the file is loaded, the position to resume at is still pending. */
  function positionNow(): number {
    // Without a usable source only the store knows where the entry was.
    if (broken) return positionMs.value;
    return pendingSeek ?? Math.round((audio?.currentTime ?? 0) * 1000);
  }

  // --- controls ---------------------------------------------------------------------------

  async function play(): Promise<void> {
    if (outputZone.value) {
      await command({ playing: true });
      return;
    }
    intent.value = true;
    const element = attach();
    markUsed();
    if (loaded.value && problems.has(loaded.value)) {
      await advance();
      return;
    }
    if (!element.src && loaded.value && local.value) await localLoad(positionMs.value);
    else if (!element.src && loaded.value) await load(loaded.value, positionMs.value);
    else if (loaded.value && !local.value && (broken || expired(loaded.value))) {
      await load(loaded.value, broken ? positionMs.value : positionNow());
    } else await element.play().catch(() => undefined);
    await report();
  }

  async function pause(): Promise<void> {
    if (outputZone.value) {
      await command({ playing: false });
      return;
    }
    intent.value = false;
    native?.sound();
    halt();
    await report();
  }

  async function toggle(): Promise<void> {
    await (playing.value ? pause() : play());
  }

  async function next(): Promise<void> {
    if (!goOnNow()) await step(1);
  }

  async function previous(): Promise<void> {
    const at = outputZone.value ? positionMs.value : (audio?.currentTime ?? 0) * 1000;
    if (at > RESTART_MS) {
      await seek(0);
      return;
    }
    await step(-1);
  }

  async function seek(ms: number): Promise<void> {
    if (outputZone.value) {
      await command({ positionMs: ms });
      return;
    }
    // A transcode that is still being written offers no seeking, only its start.
    if (!seekable.value && ms > 0) return;
    if (audio) audio.currentTime = ms / 1000;
    positionMs.value = ms;
    changed = true;
    await report();
  }

  function setVolume(value: number): void {
    volume.value = value;
    if (audio) audio.volume = value;
  }

  // --- starting playback -------------------------------------------------------------------

  /** Hand this device's queue to a zone, or take it back (null; spec: Output picker). */
  async function selectOutput(zoneId: string | null): Promise<boolean> {
    // Without a connection the music plays on this computer.
    if (local.value) return false;
    // The queue that is handed over must be where the player is.
    if (!(await settled())) return false;
    if (zoneId === null) intent.value = false;
    else if (native && !outputZone.value) await report();
    native?.moved();
    const { error, response } = await api().PUT('/api/v1/playback/output', {
      body: { zone_id: zoneId },
    });
    if (response.ok) {
      message.value = null;
      return true;
    }
    const detail = (error as { detail?: unknown } | undefined)?.detail;
    message.value = detail === 'output_offline' ? 'output_offline' : 'output_failed';
    return false;
  }

  async function startQueue(body: Schemas['StartIn']): Promise<void> {
    attach();
    if (!(await settled())) return;
    native?.moved();
    ahead = null;
    if (body.mode === undefined || body.mode === 'replace') intent.value = true;
    if (local.value) {
      await localStart(body);
      return;
    }
    // The queue the server answers with is a new one.
    awaited = null;
    finishing.value = null;
    const { data } = await api().POST('/api/v1/playback/queue', { body });
    message.value = data?.shortened ? 'shortened' : null;
  }

  const playList = (rule: PlayRule, start?: string) =>
    startQueue({ mode: 'replace', rule, start: start ?? null });
  const playTracks = (ids: string[], start?: string) =>
    startQueue({ mode: 'replace', ids, start: start ?? null });
  const enqueue = (mode: 'next' | 'append', ids: string[]) => startQueue({ mode, ids });

  async function playEntry(entry: string): Promise<void> {
    if (!(await settled())) return;
    native?.returned(entry);
    ahead = null;
    intent.value = true;
    finishing.value = null;
    if (local.value) {
      await localPlay(entry);
      return;
    }
    const sent = api().PUT('/api/v1/playback/state', {
      body: { current_entry_id: entry, position_ms: 0, playing: true },
    });
    if (!support) {
      await sent;
      return;
    }
    const answer = await support.ask(sent);
    if ((!answer || answer.response.status >= 500) && !outputZone.value) {
      detach(false);
      await localPlay(entry);
      support.reattach();
    }
  }

  async function removeEntry(entry: string): Promise<void> {
    if (local.value) {
      const wasCurrent = loaded.value === entry;
      if (wasCurrent) leaveEntry();
      change(removed(local.value, entry), true);
      if (wasCurrent) await localLoad(0);
      return;
    }
    await api().DELETE('/api/v1/playback/queue/entries/{entry_id}', {
      params: { path: { entry_id: entry } },
    });
  }

  // --- offline content ---------------------------------------------------------------------

  /** Pause the audio because the store wants it, not the user. */
  function halt(): void {
    if (audio && !audio.paused) audio.pause();
  }

  function silence(): void {
    if (!audio) return;
    silenced = true;
    audio.src = '';
  }

  function useOffline(value: OfflineSupport | null): void {
    support = value;
    if (value) keepCopy();
    else closeMirror();
  }

  function closeMirror(): void {
    mirror?.close();
    mirror = null;
    mirrored = null;
    copy = null;
  }

  /** While connected, keep the whole queue of the server (decision 9). */
  function keepCopy(): void {
    const generation = state.value?.generation ?? null;
    if (!support || generation === mirrored) return;
    closeMirror();
    mirrored = generation;
    if (generation === null) return;
    mirror = mirrorRows(getServices().sync, 'playback.queue', { generation }, (rows) => {
      const entries = rows as unknown as PlayQueueEntryRow[];
      entries.sort((a, b) => a.position - b.position || Number(a.id) - Number(b.id));
      copy = entries.slice(0, MAX_ENTRIES).map((row) => ({
        id: row.id,
        serverId: row.id,
        track: row.track,
      }));
      persist();
    });
  }

  /** The app's queue as it would start now: the copy, at what plays or is shown. */
  function fromCopy(): LocalQueue | null {
    const row = state.value;
    if (!row?.current_entry_id || !row.current) return null;
    const id = row.current_entry_id;
    let entries = copy ?? [];
    let index = entries.findIndex((entry) => entry.serverId === id);
    if (index < 0) {
      // The copy is not there yet: only the current entry is known.
      entries = [{ id, serverId: id, track: row.current }];
      index = 0;
    }
    const here = row.output_zone_id === null && loaded.value === id && Boolean(audio?.src);
    return {
      ...emptyQueue(),
      entries,
      current: index,
      positionMs: here ? positionMs.value : row.position_ms,
    };
  }

  function persist(): void {
    if (!support) return;
    savedAt = now();
    if (local.value) support.save({ ...local.value, positionMs: positionMs.value });
    else if (copy && !awaited) {
      const queue = fromCopy();
      if (queue) support.save(queue);
    }
  }

  function change(queue: LocalQueue, edited = false): void {
    local.value = queue;
    changed = true;
    if (edited) takeOver = true;
    persist();
  }

  function markUsed(): void {
    if (local.value && !local.value.used) change({ ...local.value, used: true });
  }

  /**
   * Go on with the app's own queue. `offline`: the offline mode was entered; else a single
   * request got no answer. `kept` is what an earlier run of the app stored.
   */
  function detach(offline: boolean, kept: LocalQueue | null = null): void {
    takeOver ||= offline;
    if (local.value) return;
    const zone = outputZone.value;
    const queue = (awaited ? handedOver() : fromCopy()) ?? kept ?? emptyQueue();
    const entry = currentEntry(queue);
    const playsOn = !zone && entry !== null && entry.id === loaded.value;
    local.value = { ...queue, used: queue.used || (playsOn && intent.value) };
    awaited = null;
    finishing.value = null;
    lostEntry = playsOn ? entry.serverId : null;
    // Of its own queue the app prepares nothing.
    void native?.prepare();
    if (playsOn) {
      persist();
      // A stream that still has data plays on.
      if (streaming && starved) void fromStored();
      return;
    }
    // Nothing of it plays here: a zone's queue is shown, or a queue is restored.
    intent.value = false;
    playing.value = false;
    loaded.value = null;
    silence();
    void localLoad(queue.positionMs);
  }

  /** Lost again before the server's queue was seen: the one just handed over. */
  function handedOver(): LocalQueue | null {
    if (!handed || handed.current === null) return handed;
    const entries = [...handed.entries];
    const id = loaded.value;
    if (id) entries[handed.current] = { ...entries[handed.current]!, id, serverId: id };
    return { ...handed, entries, positionMs: positionMs.value, used: false };
  }

  /** At a start of the app: the queue it kept, paused. */
  function restore(queue: LocalQueue, offline: boolean): void {
    attach();
    takeOver = true;
    if (local.value) return;
    local.value = queue;
    intent.value = false;
    if (!offline) lostEntry = null;
    void localLoad(queue.positionMs);
  }

  /** The stored file of the current track takes over from the stream. */
  async function fromStored(): Promise<void> {
    const queue = local.value;
    const entry = queue && currentEntry(queue);
    if (!entry || !support || !streaming) return;
    streaming = false;
    const at = positionMs.value;
    const url = await support.fileUrl(entry.track.id);
    if (loaded.value !== entry.id) return;
    if (url) await startAudio(url, at, false);
    else {
      problems.set(entry.id, 'notStored');
      if (intent.value) await localStep(1);
    }
  }

  /** Load the current entry of the app's queue from its file. */
  async function localLoad(fromMs: number): Promise<void> {
    const queue = local.value;
    const entry = queue && currentEntry(queue);
    const element = attach();
    if (!entry || !support) {
      loaded.value = null;
      element.pause();
      return;
    }
    loaded.value = entry.id;
    positionMs.value = fromMs;
    durationMs.value = entry.track.duration_ms;
    updateMetadata();
    const url = await support.fileUrl(entry.track.id);
    if (loaded.value !== entry.id || !local.value) return;
    if (url === null) {
      problems.set(entry.id, 'notStored');
      element.pause();
      if (intent.value) await localStep(1);
      return;
    }
    problems.delete(entry.id);
    await startAudio(url, fromMs, false);
  }

  /** The current entry is left: it may have been played (spec: personal-data). */
  function leaveEntry(): void {
    countIfPlayed(true);
    lostEntry = null;
  }

  async function localStep(by: 1 | -1): Promise<void> {
    if (!local.value || !support) return;
    const stored = await support.stored();
    const queue = local.value;
    if (!queue) return;
    const { index, skipped } = neighbour(queue, by, stored);
    for (const id of skipped) problems.set(id, 'notStored');
    if (index === null) {
      // At the end of the queue the last entry stays and playback stops.
      if (by > 0) {
        leaveEntry();
        intent.value = false;
        audio?.pause();
        if (audio) audio.currentTime = 0;
      }
      return;
    }
    leaveEntry();
    change({ ...queue, current: index, positionMs: 0, counted: false });
    await localLoad(0);
  }

  /**
   * A skip got no answer: the app carries it out itself if it has the file it leads to
   * (decision 9).
   */
  async function skipAlone(by: 1 | -1): Promise<void> {
    if (local.value) {
      await localStep(by);
      return;
    }
    const queue = fromCopy();
    if (!support || !queue) return;
    if (neighbour(queue, by, await support.stored()).index === null) return;
    detach(false);
    await localStep(by);
    support.reattach();
  }

  /** The stream of the current entry could not be had at all. */
  async function goOn(): Promise<void> {
    detach(false);
    await localLoad(positionMs.value);
    support?.reattach();
  }

  async function localPlay(id: string): Promise<void> {
    // Asked first: the queue may change or be handed back meanwhile.
    const stored = await support?.stored();
    const queue = local.value;
    const index = queue?.entries.findIndex((entry) => entry.id === id) ?? -1;
    if (!queue || index < 0) return;
    message.value = stored?.has(queue.entries[index]!.track.id) ? null : 'notStored';
    if (queue.current !== index) leaveEntry();
    change({ ...queue, current: index, positionMs: 0, counted: false, used: true });
    await localLoad(0);
  }

  async function localStart(body: Schemas['StartIn']): Promise<void> {
    if (!support) return;
    const tracks = await support.tracks(
      body.ids ? { ids: body.ids } : { rule: body.rule as PlayRule },
    );
    const stored = await support.stored();
    const queue = local.value;
    if (!queue) return;
    // What the user chose to start with, if it is not here: say so.
    const first = body.start ?? body.ids?.[0];
    const missing =
      !tracks.some((track) => stored.has(track.id)) ||
      (first !== undefined && first !== null && !stored.has(first));
    if (!tracks.length) {
      message.value = 'notStored';
      return;
    }
    message.value = missing ? 'notStored' : tracks.length > MAX_ENTRIES ? 'shortened' : null;
    if (body.mode === 'next' || body.mode === 'append') {
      change(inserted(queue, body.mode, tracks), true);
      if (queue.current === null) await localLoad(0);
      return;
    }
    leaveEntry();
    change(replaced(tracks, body.start), true);
    await localLoad(0);
  }

  function countIfPlayed(leaving = false): void {
    const queue = local.value;
    const entry = queue && currentEntry(queue);
    // While the queue is on its way the server counts it after its arrival.
    if (!queue || !entry || queue.counted || (handing && !leaving)) return;
    if (entry.id !== loaded.value || positionMs.value < countsAfter(entry.track.duration_ms)) {
      return;
    }
    support?.counted({
      track: entry.track,
      entryId: entry.serverId !== null && entry.serverId === lostEntry ? lostEntry : null,
      playedAt: new Date(now()),
    });
    local.value = { ...queue, counted: true };
    persist();
  }

  /** Whether the address of the streamed entry has expired: the HTML element does not say. */
  function expired(entry: string): boolean {
    const known = urls.get(entry);
    return !native && streaming && known !== undefined && known.expires <= now();
  }

  /** Why the audio failed (change android-app, decision 5). */
  function failure(entry: string | null): AudioFailure {
    if (audio?.native) return audio.native.failure ?? 'source';
    if (entry && entry !== renewed && expired(entry)) return 'expired';
    // A stored file does not fail for lack of the network.
    const lost =
      streaming &&
      (audio?.error?.code === MEDIA_ERR_NETWORK || getServices().sync.connection.state !== 'live');
    return lost ? 'network' : 'source';
  }

  /** The address was refused: ask once for a new one and go on at the same position. */
  async function renew(entry: string): Promise<void> {
    renewed = entry;
    urls.delete(entry);
    await load(entry, positionNow());
  }

  /** Nothing is marked; entry and position stay. */
  function networkLost(): void {
    // A native player tries again by itself, for ten minutes; its source stays.
    if (native) return;
    positionMs.value = positionNow();
    broken = true;
    intent.value = false;
    playing.value = false;
    void report(positionMs.value);
  }

  /** The audio reports an error. */
  async function failed(): Promise<void> {
    // Emptied on purpose: the element reports that as an error too.
    if (support && silenced) return;
    if (local.value) {
      starved = true;
      if (streaming) await fromStored();
      else {
        if (loaded.value) problems.set(loaded.value, 'missing');
        await advance();
      }
      return;
    }
    takeAdvances();
    const entry = loaded.value;
    const kind = failure(entry);
    if (kind === 'expired' && entry && entry !== renewed) {
      await renew(entry);
      return;
    }
    if (support) {
      starved = true;
      // Without a connection the app's own queue takes over.
      if (await support.connectionLost()) return;
      if (loaded.value !== entry || local.value) return;
    }
    if (kind === 'network') {
      networkLost();
      return;
    }
    if (entry) problems.set(entry, 'missing');
    await advance();
  }

  /**
   * The connection is there again: hand the queue back (spec: offline, Return to the server).
   * False while the server has not taken it.
   */
  async function rejoin(): Promise<boolean> {
    const queue = local.value;
    if (!queue) return true;
    if (handing || !support) return false;
    const entry = currentEntry(queue);
    if (!takeOver && entry?.serverId) {
      // A short outage: the server's queue is still the same.
      const sent = api().PUT('/api/v1/playback/state', {
        body: {
          current_entry_id: entry.serverId,
          position_ms: Math.round(positionMs.value),
          playing: intent.value,
          counted: queue.counted,
        },
      });
      const answer = await support.ask(sent);
      if (answer?.response.ok) {
        handedBack(queue);
        local.value = null;
        onState();
        return true;
      }
      // A refusal that stays, such as an entry that is gone: hand over the whole queue.
      if (!answer || !refusedForGood(answer.response.status)) return false;
    } else if (!queue.used) {
      // Nothing was played: the server's queue stays as it is.
      handedBack(queue);
      local.value = null;
      takeOver = false;
      if (state.value?.current_entry_id !== loaded.value) loaded.value = null;
      onState();
      return true;
    }
    return handOver();
  }

  /** The server will never take the app's queue: it is given up for the server's. */
  function giveUp(queue: LocalQueue): void {
    handedBack(queue);
    local.value = null;
    takeOver = false;
    lostEntry = null;
    const row = subscription?.rows.get(0) as PlayQueueStateRow | undefined;
    if (row?.current_entry_id !== loaded.value) {
      intent.value = false;
      playing.value = false;
      loaded.value = null;
      silence();
    }
    onState();
  }

  /** The server has the queue again: a later start must not send it once more. */
  function handedBack(queue: LocalQueue): void {
    support?.save({ ...queue, positionMs: positionMs.value, used: false });
  }

  async function handOver(): Promise<boolean> {
    let answer: Schemas['TakeoverOut'] | undefined;
    do {
      const queue = local.value;
      if (!queue || !support) return false;
      changed = false;
      handing = true;
      const sent = api().POST('/api/v1/playback/queue/takeover', {
        body: {
          track_ids: queue.entries.map((entry) => entry.track.id),
          current: queue.current,
          position_ms: queue.current === null ? 0 : Math.round(positionMs.value),
          playing: intent.value,
          counted: queue.counted,
        },
      });
      const result = await support.ask(sent);
      handing = false;
      answer = result?.data;
      if (!answer) {
        if (!result || !refusedForGood(result.response.status)) return false;
        giveUp(queue);
        return true;
      }
    } while (changed);
    const track = current.value?.id ?? null;
    handed = local.value;
    handedBack(handed!);
    local.value = null;
    takeOver = false;
    lostEntry = null;
    awaited = { generation: answer.generation, track };
    loaded.value = answer.current_entry_id;
    // The stream may have answered already.
    onState();
    return true;
  }

  /** The first row of the queue the server took over: the audio is not touched. */
  function adopted(row: PlayQueueStateRow): void {
    const track = awaited!.track;
    const played = handed?.entries[handed.current ?? -1]?.track ?? null;
    awaited = null;
    state.value = row;
    loaded.value = row.current_entry_id;
    keepCopy();
    if ((row.current?.id ?? null) === track) {
      void report();
      return;
    }
    // The track that plays is gone from the library.
    if (audio && !audio.paused) finishing.value = played;
    else if (row.current_entry_id) void load(row.current_entry_id, 0);
  }

  /** For the list of the app's queue: which tracks have a file. */
  function storedTracks(): Promise<Set<string>> {
    return support?.stored() ?? Promise.resolve(new Set());
  }

  /** The file the audio is read from, which must not be removed. */
  function playingFile(): string | null {
    const source = silenced ? '' : (audio?.src ?? '');
    return source && !streaming ? source.slice(source.lastIndexOf('/') + 1) : null;
  }

  // --- native player -----------------------------------------------------------------------

  function bindNative(element: AudioLike, player: NativeAudio): void {
    native = createNativePlayer(player, {
      upcoming,
      address: async (entry) => (await signed([entry]).catch(() => null))?.get(entry) ?? null,
      giveUp: stopWaiting,
    });
    element.addEventListener('advanced', () => takeAdvances());
    element.addEventListener('seekablechange', () => (seekable.value = player.seekable));
    element.addEventListener('command', () => void controlled(player));
  }

  /** What the player should prepare: only the next entry of the server's queue. */
  function upcoming() {
    const row = state.value;
    if (local.value || awaited || finishing.value || outputZone.value) return null;
    if (!row || row.current_entry_id !== loaded.value) return null;
    const track = row.next ?? null;
    const entry = row.next_entry_id;
    if (!entry || !track || track.format === null || entry === loaded.value) return null;
    return { entry, track, remainingMs: Math.max(durationMs.value - positionMs.value, 0) };
  }

  /** The player went on by itself: take that up and tell the server, one change after another. */
  function takeAdvances(): void {
    if (!native || !subscription) return;
    for (const change of native.unseen()) {
      if (change.from === loaded.value) goneTo(change);
      void inTurn(() => sendAdvance(change));
      for (let more = native.reached(change.to); more > 0; more -= 1) void next();
    }
  }

  /**
   * "Next" with a native player: it goes to the prepared entry at once, also without a
   * network, and the skip follows as for every change of track. False if it cannot.
   */
  function goOnNow(): boolean {
    // Behind a skip that is on its way, "next" counts from where that one leads.
    if (!native || !subscription || skipsAsked) return false;
    takeAdvances();
    const entry = upcoming()?.entry;
    return entry !== undefined && native.goOn(entry);
  }

  function goneTo(change: Advance): void {
    loads += 1;
    broken = false;
    ahead = null;
    pendingSeek = null;
    native!.sound();
    arrived.value = native!.takePrepared(change.to);
    loaded.value = change.to;
    positionMs.value = Math.round((audio?.currentTime ?? 0) * 1000);
    durationMs.value = arrived.value?.duration_ms ?? 0;
    seekable.value = audio?.native?.seekable ?? true;
  }

  async function sendAdvance(change: Advance): Promise<void> {
    if (!native?.isPending(change)) return;
    const answer = await sendSkip(() => ({
      by: 1,
      playing: intent.value,
      position_ms: change.endPositionMs,
      from_entry_id: change.from,
    }));
    if (!native.isPending(change)) return;
    const data = answer?.data;
    // Refused for good: there is nothing to repeat.
    if (!data) native.acknowledge(change);
    else if (!native.answered(change, data.current_entry_id)) {
      queueChanged(change, data.current_entry_id);
    }
    if (native.pending) return;
    onState();
    void native.prepare();
    if (reportDue) {
      reportDue = false;
      await report();
    }
  }

  /** The server answers with another entry than the player went to: the queue was changed. */
  function queueChanged(change: Advance, entry: string | null): void {
    // The queue ended at the entry that was left.
    if (entry === null || entry === change.from) intent.value = false;
    if (entry === loaded.value) return;
    halt();
    arrived.value = null;
    loaded.value = null;
    positionMs.value = 0;
  }

  /** Wait for changes of track on their way; false if that took too long. */
  async function settled(): Promise<boolean> {
    takeAdvances();
    if (!native?.pending) return true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    await Promise.race([
      skipping,
      new Promise<void>((resolve) => (timer = setTimeout(resolve, GIVE_UP_MS))),
    ]);
    clearTimeout(timer);
    return !native.pending;
  }

  /** "Next" or "previous" of the notification or the headphones. */
  async function controlled(player: NativeAudio): Promise<void> {
    if (!subscription) return;
    const command = player.takeCommand();
    if (!command) return;
    takeAdvances();
    const from = loaded.value ?? undefined;
    if (command.action === 'next') {
      if (!goOnNow()) await step(1, from);
    } else if (positionNow() > RESTART_MS) await seek(0);
    else await step(-1, from);
  }

  /** A pause the store did not ask for: the system's controls or the player itself. */
  function pausedByPlayer(reason: PauseReason): void {
    native!.sound();
    // An interruption ends by itself and says nothing about what the user wants.
    if (reason !== 'interrupted') intent.value = false;
    void report();
  }

  /** "Play" of the system's controls. */
  function startedByControls(): void {
    intent.value = true;
    // The store gave the entry up: what the player still holds is not it.
    if (broken && loaded.value) void load(loaded.value, positionMs.value);
    void report();
  }

  /** Ten minutes without an answer: it stays paused here. */
  function stopWaiting(): void {
    intent.value = false;
    halt();
    playing.value = false;
    broken = true;
    void report();
  }

  /** At the start: what the player still holds from before the interface was loaded. */
  function takeUp(element: AudioLike, snapshot: AudioSnapshot | null): void {
    native!.hold(snapshot);
    if (!snapshot) return;
    // The player object has taken up what it holds: `src` is not set for that entry again.
    const account = getServices().session.state.user?.id;
    if (snapshot.server !== serverOrigin() || snapshot.account !== account) {
      native!.clear();
      return;
    }
    // Without the wish for sound, what the player holds is shown paused.
    native!.claim();
    pendingSeek = null;
    loaded.value = snapshot.item.entry;
    intent.value = snapshot.wanted;
    streaming = true;
    broken = silenced = false;
    playing.value = !element.paused;
    positionMs.value = snapshot.positionMs;
    durationMs.value = snapshot.item.track.durationMs;
    seekable.value = element.native!.seekable;
    for (const change of native!.unseen(snapshot.advances)) {
      void inTurn(() => sendAdvance(change));
    }
  }

  /** End what the player does and holds; the store starts over. */
  function forgetPlayer(): void {
    if (!native) return;
    loads += 1;
    native.clear();
    urls.clear();
    arrived.value = null;
    loaded.value = null;
    intent.value = false;
    playing.value = false;
    ahead = null;
    reportDue = unreported = broken = false;
  }

  /**
   * Called once by the root component: a native player must not play on for nobody or for
   * another account. While the server cannot be reached, it does.
   */
  function bind(): void {
    if (stopWatching || !createAudio().native) return;
    attach();
    const { session } = getServices();
    let account = session.state.user?.id ?? null;
    stopWatching = session.onChange(({ user }) => {
      const other = user && account && user.id !== account;
      if (user) account = user.id;
      if (other || (!user && !session.stored)) forgetPlayer();
    });
    if (!session.signedIn && !session.stored) forgetPlayer();
  }

  // --- operating system ----------------------------------------------------------------

  function mediaSession(): void {
    const session = globalThis.navigator?.mediaSession;
    if (!session) return;
    session.setActionHandler('play', () => void play());
    session.setActionHandler('pause', () => void pause());
    session.setActionHandler('nexttrack', () => void next());
    session.setActionHandler('previoustrack', () => void previous());
    session.setActionHandler('seekto', (details) => {
      if (details.seekTime !== undefined) void seek(details.seekTime * 1000);
    });
  }

  function updateMetadata(): void {
    const session = globalThis.navigator?.mediaSession;
    const track = current.value;
    if (!session || !track || typeof MediaMetadata === 'undefined') return;
    session.metadata = new MediaMetadata({
      title: track.title,
      artist: track.artist,
      album: track.album,
    });
  }

  return {
    state,
    current,
    outputZone,
    wanted,
    loaded,
    playing,
    positionMs,
    durationMs,
    volume,
    problems,
    message,
    seekable,
    start,
    stop,
    leave,
    release,
    bind,
    play,
    pause,
    toggle,
    next,
    previous,
    seek,
    setVolume,
    playList,
    playTracks,
    enqueue,
    playEntry,
    removeEntry,
    selectOutput,
    local,
    useOffline,
    detach,
    restore,
    rejoin,
    playingFile,
    storedTracks,
  };
});
