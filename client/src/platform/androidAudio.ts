/**
 * The player of the Android app (change android-app, decision 5): an `AudioLike` whose playback
 * happens in the app's media service, so that it goes on while the interface sleeps or is gone.
 * It behaves like the HTML element towards the store; `NativeAudio` is what it can do beyond.
 */
import type {
  Advance,
  AudioCommand,
  AudioFailure,
  AudioItem,
  AudioLike,
  AudioSnapshot,
  NativeAudio,
  PauseReason,
  TrackDescription,
} from '@/features/playback/audio';

/** An event of the native player; `generation` names the load it belongs to. */
export interface PlayerEvent {
  type: string;
  generation?: number;
  positionMs?: number;
  durationMs?: number;
  reason?: PauseReason;
  failure?: AudioFailure;
  seekable?: boolean;
  from?: string;
  to?: string;
  /** With `advanced`: the address of `to`. */
  url?: string;
  endPositionMs?: number;
  id?: number;
  action?: AudioCommand['action'];
}

/** What a native snapshot holds beyond what the store needs. */
export interface HeldState extends AudioSnapshot {
  generation: number;
  seekable: boolean;
  paused: boolean;
}

/** The native plugin `Player`. */
export interface PlayerBridge {
  owner(options: { server: string; account: string }): Promise<void>;
  load(options: {
    item: AudioItem;
    generation: number;
    positionMs: number;
    play: boolean;
  }): Promise<void>;
  prepareNext(options: {
    item: AudioItem | null;
    generation: number;
    currentGeneration: number;
  }): Promise<void>;
  goOn(options: { to: string }): Promise<void>;
  play(): Promise<void>;
  pause(): Promise<void>;
  seek(options: { positionMs: number }): Promise<void>;
  setVolume(options: { volume: number }): Promise<void>;
  stop(): Promise<void>;
  clear(): Promise<void>;
  acknowledge(advance: Advance): Promise<void>;
  commandTaken(options: { id: number }): Promise<void>;
  snapshot(): Promise<{ snapshot?: HeldState }>;
  addListener(name: 'player', listener: (event: PlayerEvent) => void): Promise<unknown>;
}

/** The types that `canPlayType` is asked about, by the server's name of the format. */
const FORMAT_OF: [RegExp, string][] = [
  [/flac/, 'flac'],
  [/mpeg/, 'mp3'],
  [/mp4a/, 'aac'],
  [/alac/, 'alac'],
  [/opus/, 'opus'],
  [/vorbis/, 'vorbis'],
  [/wav/, 'wav'],
  [/aiff/, 'aiff'],
];

// Unique across a reload of the interface: the native player may still hold an older one.
let generations = Date.now() * 100;

export class AndroidAudio extends EventTarget implements AudioLike, NativeAudio {
  readonly native: NativeAudio = this;
  failure: AudioFailure | null = null;
  reason: PauseReason | null = null;
  seekable = true;
  readonly advances: Advance[] = [];

  #bridge: PlayerBridge;
  #formats: ReadonlySet<string>;
  #listening = false;
  #src = '';
  #entry = '';
  #described: { entry: string; track: TrackDescription } | null = null;
  #generation = 0;
  #positionMs = 0;
  #durationMs = Number.NaN;
  #paused = true;
  #volume = 1;
  /** The load has not been sent yet: the store may still name the position to start at. */
  #pending = false;
  #command: AudioCommand | null = null;

  constructor(bridge: PlayerBridge, formats: ReadonlySet<string>) {
    super();
    this.#bridge = bridge;
    this.#formats = formats;
  }

  // --- the part of the HTML element -------------------------------------------------------

  get src(): string {
    return this.#src;
  }

  set src(url: string) {
    this.#src = url;
    this.#positionMs = 0;
    this.#durationMs = Number.NaN;
    this.#paused = true;
    this.failure = null;
    this.#setSeekable(true);
    this.#generation = ++generations;
    this.#command = null;
    if (!url) {
      this.#pending = false;
      this.#entry = '';
      if (this.#listening) this.#send(this.#bridge.stop());
      return;
    }
    const described = this.#described;
    this.#entry = described?.entry ?? url;
    const track = described?.track ?? {
      title: '',
      artist: '',
      album: '',
      durationMs: 0,
      coverUrl: null,
    };
    const item = { entry: this.#entry, url, track };
    const generation = this.#generation;
    this.#pending = true;
    this.#listen();
    queueMicrotask(() => {
      if (generation !== this.#generation) return;
      // The store sets `currentTime` here; the load starts there.
      this.#dispatch('loadedmetadata');
      this.#pending = false;
      this.#send(
        this.#bridge.load({
          item,
          generation,
          positionMs: Math.round(this.#positionMs),
          play: !this.#paused,
        }),
      );
    });
  }

  get currentTime(): number {
    return this.#positionMs / 1000;
  }

  set currentTime(seconds: number) {
    this.#positionMs = seconds * 1000;
    if (!this.#pending && this.#src) {
      this.#send(this.#bridge.seek({ positionMs: Math.round(this.#positionMs) }));
    }
  }

  get duration(): number {
    return this.#durationMs / 1000;
  }

  get paused(): boolean {
    return this.#paused;
  }

  get volume(): number {
    return this.#volume;
  }

  set volume(value: number) {
    this.#volume = value;
    if (this.#listening) this.#send(this.#bridge.setVolume({ volume: value }));
  }

  play(): Promise<void> {
    if (!this.#src) return Promise.resolve();
    const was = this.#paused;
    this.#paused = false;
    if (was) this.#announce('play', null);
    if (!this.#pending) this.#send(this.#bridge.play());
    return Promise.resolve();
  }

  pause(): void {
    if (this.#paused) return;
    this.#paused = true;
    this.#announce('pause', null);
    if (!this.#pending) this.#send(this.#bridge.pause());
  }

  canPlayType(type: string): string {
    const format = FORMAT_OF.find(([pattern]) => pattern.test(type))?.[1];
    return format && this.#formats.has(format) ? 'probably' : '';
  }

  // --- what the HTML element cannot do ----------------------------------------------------

  owner(server: string, account: string): void {
    this.#listen();
    this.#send(this.#bridge.owner({ server, account }));
  }

  describe(entry: string, track: TrackDescription): void {
    this.#described = { entry, track };
  }

  prepareNext(item: AudioItem | null): void {
    if (!this.#src) return;
    const generation = ++generations;
    this.#send(this.#bridge.prepareNext({ item, generation, currentGeneration: this.#generation }));
  }

  goOn(to: string): void {
    this.#send(this.#bridge.goOn({ to }));
  }

  clear(): void {
    this.#listen();
    this.#src = this.#entry = '';
    this.#generation = ++generations;
    this.#command = null;
    this.#pending = false;
    this.#paused = true;
    this.#positionMs = 0;
    this.advances.length = 0;
    this.#send(this.#bridge.clear());
  }

  /** Takes over what the player holds: the store then goes on with it without loading. */
  async snapshot(): Promise<AudioSnapshot | null> {
    this.#listen();
    const held = (await this.#bridge.snapshot()).snapshot;
    if (!held) return null;
    this.#generation = held.generation;
    this.#src = held.item.url;
    this.#entry = held.item.entry;
    this.#positionMs = held.positionMs;
    this.#paused = held.paused;
    this.#pending = false;
    this.#setSeekable(held.seekable);
    this.advances.splice(0, this.advances.length, ...held.advances);
    const { server, account, item, positionMs, wanted, advances } = held;
    return { server, account, item, positionMs, wanted, advances };
  }

  acknowledge(advance: Advance): void {
    const at = this.advances.findIndex((a) => a.from === advance.from && a.to === advance.to);
    if (at >= 0) this.advances.splice(at, 1);
    const { from, to, endPositionMs } = advance;
    this.#send(this.#bridge.acknowledge({ from, to, endPositionMs }));
  }

  takeCommand(): AudioCommand | null {
    const command = this.#command;
    this.#command = null;
    if (command) this.#send(this.#bridge.commandTaken({ id: command.id }));
    return command;
  }

  // --- from the native player -------------------------------------------------------------

  #listen(): void {
    if (this.#listening) return;
    this.#listening = true;
    this.#send(this.#bridge.addListener('player', (event) => this.#receive(event)));
  }

  #receive(event: PlayerEvent): void {
    if (event.type === 'advanced') {
      this.#advanced(event);
      return;
    }
    if (event.type === 'commandWithdrawn') {
      if (this.#command?.id === event.id) this.#command = null;
      return;
    }
    // An event of an earlier load says nothing about this one.
    if (event.generation !== this.#generation) return;
    switch (event.type) {
      case 'state':
        this.#positionMs = event.positionMs ?? this.#positionMs;
        if (event.durationMs !== undefined && event.durationMs !== this.#durationMs) {
          this.#durationMs = event.durationMs;
          this.#dispatch('durationchange');
        }
        this.#dispatch('timeupdate');
        break;
      case 'play':
        this.#paused = false;
        this.#announce('play', 'user');
        break;
      case 'pause':
        this.#paused = true;
        // The system's controls and the end of the wait name no reason of their own.
        this.#announce('pause', event.reason ?? 'user');
        break;
      case 'ended':
        this.#positionMs = event.positionMs ?? this.#positionMs;
        // As the HTML element: it pauses, then it has ended.
        if (!this.#paused) {
          this.#paused = true;
          this.#announce('pause', null);
        }
        this.#dispatch('ended');
        break;
      case 'error':
        this.failure = event.failure ?? 'source';
        this.#dispatch('error');
        break;
      case 'seekable':
        this.#setSeekable(event.seekable ?? true);
        break;
      case 'command':
        this.#command = { id: event.id!, action: event.action! };
        this.#dispatch('command');
        break;
      default:
        this.#dispatch(event.type);
    }
  }

  #advanced(event: PlayerEvent): void {
    const advance = { from: event.from!, to: event.to!, endPositionMs: event.endPositionMs! };
    this.advances.push(advance);
    // The player names what it plays now: what was prepared here may be a newer address by
    // now, which the player has refused. A generation before this load is one of an older
    // source.
    if (event.generation! > this.#generation) {
      this.#generation = event.generation!;
      this.#src = event.url!;
      this.#entry = advance.to;
      this.#positionMs = 0;
      this.#durationMs = Number.NaN;
      this.failure = null;
      this.#setSeekable(true);
    }
    this.#dispatch('advanced');
  }

  #setSeekable(value: boolean): void {
    if (this.seekable === value) return;
    this.seekable = value;
    this.#dispatch('seekablechange');
  }

  /** `play` and `pause` arrive in their order, each with its reason. */
  #announce(type: 'play' | 'pause', reason: PauseReason | null): void {
    queueMicrotask(() => {
      this.reason = reason;
      this.#dispatch(type);
    });
  }

  #dispatch(type: string): void {
    this.dispatchEvent(new Event(type));
  }

  /** A command that the native player refuses is a file it cannot play. */
  #send(sent: Promise<unknown>): void {
    const generation = this.#generation;
    sent.catch(() => {
      if (generation !== this.#generation) return;
      this.failure = 'source';
      this.#dispatch('error');
    });
  }
}
