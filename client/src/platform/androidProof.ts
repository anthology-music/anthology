/**
 * Only in the build that tools/android-check drives (`ANTHOLOGY_PROOF`): the native player with
 * the server's queue, driven by the interface itself, for the proof of decision 5 of change
 * android-app until the store prepares the next entry (tasks 1.2 and 1.3). Then the proof uses
 * the store and this file goes.
 */
import type { PlayQueueStateRow } from '@anthology/api-types';

import { type AudioLike, type NativeAudio, setAudioFactory } from '@/features/playback/audio';
import { getServices } from '@/services';

import { serverUrl } from './address';
import { platform } from './platform';

const RUNNING = 'anthology.proof';
const LOG = 'anthology.proofLog';
const RETRY_MS = 2_000;

let audio: AudioLike;

let native: NativeAudio;
let loaded: string | null = null;
let intent = false;
let preparedFor: string | null = null;
/** The entry whose skip the server has not answered yet. */
let skipping: string | null = null;
let row: PlayQueueStateRow | null = null;

/** Entries the queue has moved on from: a row that still names one is late. */
const left = new Set<string>();

/**
 * The store of this branch does not know the native player yet; if it drove it too, each would
 * load over the other. It gets an element that does nothing, but names the same formats.
 */
function inert(): HTMLAudioElement {
  const element = new Audio();
  Object.defineProperty(element, 'src', { get: () => '', set: () => undefined });
  element.play = () => Promise.resolve();
  element.canPlayType = (type) => audio.canPlayType(type) as CanPlayTypeResult;
  return element;
}

/** Kept in the web engine's storage: the interface may be ended and loaded anew. */
function log(event: string, data: Record<string, unknown> = {}): void {
  const entries = JSON.parse(localStorage.getItem(LOG) ?? '[]') as unknown[];
  entries.push({
    at: Date.now(),
    event,
    hidden: document.visibilityState === 'hidden',
    ...data,
  });
  localStorage.setItem(LOG, JSON.stringify(entries));
}

async function address(entry: string): Promise<string | null> {
  const { data } = await getServices().api.POST('/api/v1/playback/urls', {
    body: { entry_ids: [entry] },
  });
  const url = data?.[0]?.url;
  return url ? serverUrl(url) : null;
}

const description = (title: string) => ({
  title,
  artist: 'Proof',
  album: 'Proof',
  durationMs: 0,
  coverUrl: null,
});

async function load(entry: string, title: string, positionMs: number): Promise<void> {
  loaded = entry;
  preparedFor = null;
  const url = await address(entry);
  if (url === null || loaded !== entry) return;
  native.describe(entry, description(title));
  audio.src = url;
  audio.currentTime = positionMs / 1000;
  if (intent) await audio.play();
  log('load', { entry, title });
  // No change of the state may follow for a whole track.
  if (row?.current_entry_id === entry) {
    preparedFor = null;
    await prepare(row.next_entry_id);
  }
}

async function prepare(entry: string | null): Promise<void> {
  if (entry === preparedFor) return;
  preparedFor = entry;
  const url = entry === null ? null : await address(entry);
  if (preparedFor !== entry) return;
  native.prepareNext(
    entry !== null && url !== null ? { entry, url, track: description('next') } : null,
  );
  log('prepare', { entry });
}

/** Skip from `from`; repeated until the server answers. */
async function skip(from: string, by: 1 | -1, positionMs: number): Promise<string | null> {
  skipping = from;
  for (;;) {
    const answer = await getServices()
      .api.POST('/api/v1/playback/skip', { body: { by, playing: intent, position_ms: positionMs } })
      .catch(() => null);
    if (answer?.data) {
      skipping = null;
      if (answer.data.current_entry_id !== from) left.add(from);
      log('skipped', { from, to: answer.data.current_entry_id, positionMs });
      return answer.data.current_entry_id;
    }
    log('skipFailed', { from });
    await new Promise((resolve) => setTimeout(resolve, RETRY_MS));
  }
}

async function advanced(): Promise<void> {
  const advance = native.advances[0];
  if (!advance || skipping) return;
  loaded = advance.to;
  preparedFor = null;
  log('advanced', { from: advance.from, to: advance.to, end: advance.endPositionMs });
  await skip(advance.from, 1, advance.endPositionMs);
  native.acknowledge(advance);
  // The state of the answer may have arrived while the skip was still open.
  onState();
  if (native.advances.length) await advanced();
}

function onState(): void {
  if (!driving() || !row?.current_entry_id || skipping || left.has(row.current_entry_id)) return;
  if (row.current_entry_id !== loaded) {
    void load(
      row.current_entry_id,
      row.current?.title ?? '',
      loaded === null ? row.position_ms : 0,
    );
    return;
  }
  void prepare(row.next_entry_id);
}

let ready: Promise<void> | null = null;

/** Attach to the player and the queue's state, once per load of the interface. */
function init(): Promise<void> {
  return (ready ??= attach());
}

/** Before anything is loaded: `clear()` forgets it. */
function own(): void {
  native.owner(platform().serverBase(), getServices().session.state.user!.id);
}

async function attach(): Promise<void> {
  const { sync } = getServices();
  native = audio.native!;
  own();
  audio.addEventListener('advanced', () => void advanced());
  audio.addEventListener('ended', () => {
    log('ended', { entry: loaded });
    const from = loaded;
    if (!from || !driving()) return;
    void skip(from, 1, Math.round(audio.currentTime * 1000)).then((to) => {
      if (to === from) {
        intent = false;
        audio.pause();
        log('queueEnd');
      }
      onState();
    });
  });
  for (const type of ['play', 'pause', 'playing', 'waiting', 'seekablechange']) {
    audio.addEventListener(type, () => {
      if (type === 'pause' && native.reason && native.reason !== 'interrupted') intent = false;
      log(type, { reason: native.reason, seekable: native.seekable, position: audio.currentTime });
    });
  }
  audio.addEventListener('error', () => log('error', { failure: native.failure }));

  // An interface loaded anew takes over what still plays.
  const held = await native.snapshot();
  log('snapshot', { held: held?.item.entry ?? null, wanted: held?.wanted ?? false });
  if (held?.wanted) {
    loaded = held.item.entry;
    intent = true;
    if (native.advances.length) await advanced();
  }
  const subscription = sync.subscribe('playback.state', {}, [0, 1], { cache: false });
  subscription.onChange(() => {
    row = (subscription.rows.get(0) as PlayQueueStateRow | undefined) ?? null;
    onState();
  });
}

const driving = () => localStorage.getItem(RUNNING) !== null;

/** One track on its own: the queue holds only it, loaded at a position and played. */
async function open(trackId: string, positionMs: number): Promise<void> {
  await init();
  own();
  left.clear();
  await getServices().api.POST('/api/v1/playback/queue', {
    body: { mode: 'replace', ids: [trackId] },
  });
  const current = () => (row?.current?.id === trackId ? row.current_entry_id : null);
  while (current() === null) await new Promise((resolve) => setTimeout(resolve, 100));
  intent = true;
  await load(current()!, row!.current!.title, positionMs);
}

export function startProof(player: AudioLike): void {
  audio = player;
  setAudioFactory(inert);
  Object.assign(window, {
    anthologyProof: {
      services: getServices,
      audio: () => audio,
      native: () => audio.native,
      /** Play the queue that is started next; it survives a reload of the interface. */
      begin: async (trackIds: string[]) => {
        localStorage.setItem(RUNNING, 'yes');
        await init();
        own();
        intent = true;
        loaded = null;
        left.clear();
        await getServices().api.POST('/api/v1/playback/queue', {
          body: { mode: 'replace', ids: trackIds },
        });
      },
      end: () => {
        localStorage.removeItem(RUNNING);
        intent = false;
        loaded = null;
        native?.clear();
      },
      open,
      log: () => JSON.parse(localStorage.getItem(LOG) ?? '[]') as unknown,
      clearLog: () => localStorage.removeItem(LOG),
    },
  });
  if (localStorage.getItem(RUNNING)) {
    // Once the session is there.
    const session = getServices().session;
    let stop: (() => unknown) | null = null;
    const go = () => {
      if (!session.signedIn) return;
      stop?.();
      stop = null;
      log('reloaded');
      void init();
    };
    stop = session.onChange(go);
    go();
  }
}
