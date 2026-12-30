/** What the system shows about a track. */
export interface TrackDescription {
  title: string;
  artist: string;
  album: string;
  durationMs: number;
  /** A signed address below the server's; only the player itself reads it. */
  coverUrl: string | null;
}

/** An entry of the queue with the address of its audio. */
export interface AudioItem {
  entry: string;
  url: string;
  track: TrackDescription;
}

/** The player has gone from one entry to the prepared one by itself. */
export interface Advance {
  from: string;
  to: string;
  /** Where `from` ended. */
  endPositionMs: number;
}

/** What a player that outlives the interface holds. */
export interface AudioSnapshot {
  /** The origin of the server and the account it plays for. */
  server: string;
  account: string;
  item: AudioItem;
  positionMs: number;
  /** The user wants sound, also while a call or a lost network silences it. */
  wanted: boolean;
  /** Changes of track that were not acknowledged, in their order. */
  advances: Advance[];
}

/**
 * Why playback failed: `network` (no answer, 502 to 504), `expired` (the address was refused)
 * or `source` (the file is missing or cannot be played).
 */
export type AudioFailure = 'network' | 'expired' | 'source';

/**
 * Why a player paused or started by itself: `user` is the system's media controls (and, for a
 * pause, the end of the ten minutes without a network).
 */
export type PauseReason = 'interrupted' | 'unplugged' | 'focus_lost' | 'user';

/** A command from the system's media controls that the queue has to carry out. */
export interface AudioCommand {
  id: number;
  action: 'next' | 'previous';
}

/**
 * What a native player can do beyond the HTML element (change android-app, decision 5). Its
 * events: `advanced`, `seekablechange` and `command`; `failure` is set at `error`, `reason` at
 * `pause` and `play` (null: the interface asked for it).
 */
export interface NativeAudio {
  /** The server and account it plays for; must be called before anything is loaded. */
  owner(server: string, account: string): void;
  /** What the next value of `src` is. */
  describe(entry: string, track: TrackDescription): void;
  prepareNext(item: AudioItem | null): void;
  /**
   * Go on to the prepared entry now if that is `to`, else ignore the call. Playing or paused
   * stays; `advanced` reports it like every change of track.
   */
  goOn(to: string): void;
  /** End playback, the prepared entry, the notification and all addresses. */
  clear(): void;
  /** Null if it holds nothing. */
  snapshot(): Promise<AudioSnapshot | null>;
  /** The server knows this change of track. */
  acknowledge(advance: Advance): void;
  /** The change that the event `advanced` reports, the oldest first. */
  readonly advances: readonly Advance[];
  /** The command that the event `command` reports; null if it was withdrawn. */
  takeCommand(): AudioCommand | null;
  readonly failure: AudioFailure | null;
  readonly reason: PauseReason | null;
  readonly seekable: boolean;
}

/** The part of `HTMLAudioElement` the player uses (tests replace it with a fake). */
export interface AudioLike extends EventTarget {
  /** Null or missing: the HTML element. */
  readonly native?: NativeAudio | null;
  src: string;
  currentTime: number;
  readonly duration: number;
  readonly paused: boolean;
  volume: number;
  /** The HTML element's error; missing in fakes and native players. */
  readonly error?: { code: number } | null;
  play(): Promise<void>;
  pause(): void;
  canPlayType(type: string): string;
}

let factory: () => AudioLike = () => new Audio();

export function createAudio(): AudioLike {
  return factory();
}

/** Tests: use another audio element. */
export function setAudioFactory(create: () => AudioLike): void {
  factory = create;
}
