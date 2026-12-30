/** A native player (`NativeAudio`) as the store sees it, driven by the test. */
import type {
  Advance,
  AudioCommand,
  AudioFailure,
  AudioItem,
  AudioSnapshot,
  NativeAudio,
  PauseReason,
  TrackDescription,
} from '@/features/playback/audio';

import { FakeAudio } from './fakeAudio';

export class FakeNativeAudio extends FakeAudio implements NativeAudio {
  /** What the store asked for, in its order. */
  readonly log: string[] = [];
  /** Every source the store has set. */
  readonly sources: string[] = [];
  readonly owners: [string, string][] = [];
  readonly described = new Map<string, TrackDescription>();
  /** Every call of `prepareNext`. */
  readonly preparations: (AudioItem | null)[] = [];
  readonly acknowledged: Advance[] = [];
  advances: Advance[] = [];
  held: AudioSnapshot | null = null;
  /** `goOn` arrives only with `arrive()`, as over the bridge. */
  slow = false;
  readonly asked: string[] = [];
  cleared = 0;
  failure: AudioFailure | null = null;
  reason: PauseReason | null = null;
  seekable = true;
  /** The entry that plays. */
  entry = '';
  prepared: AudioItem | null = null;
  private command: AudioCommand | null = null;
  private commands = 0;
  private url = '';
  private next = '';

  constructor() {
    super();
    Object.defineProperty(this, 'src', {
      get: () => this.url,
      set: (value: string) => {
        this.url = value;
        this.log.push(`src ${value}`);
        this.sources.push(value);
        // A new source starts paused and drops what was prepared, without events.
        this.paused = true;
        this.prepared = null;
        this.currentTime = 0;
        if (value) this.entry = this.next;
      },
    });
  }

  get native(): NativeAudio {
    return this;
  }

  owner(server: string, account: string): void {
    this.owners.push([server, account]);
  }

  describe(entry: string, track: TrackDescription): void {
    this.log.push(`describe ${entry}`);
    this.described.set(entry, track);
    this.next = entry;
  }

  prepareNext(item: AudioItem | null): void {
    this.prepared = item;
    this.preparations.push(item);
  }

  goOn(to: string): void {
    this.asked.push(to);
    if (!this.slow) this.arrive();
  }

  /** The player carries out the calls of `goOn` that are still on their way. */
  arrive(): void {
    const to = this.asked.at(-1);
    if (to && this.prepared?.entry === to) this.advance(Math.round(this.currentTime * 1000));
  }

  clear(): void {
    this.cleared += 1;
    this.url = '';
    this.entry = '';
    this.paused = true;
    this.prepared = null;
    this.advances = [];
    this.held = null;
  }

  snapshot(): Promise<AudioSnapshot | null> {
    // The player object takes up what it holds.
    if (this.held) {
      this.url = this.held.item.url;
      this.entry = this.held.item.entry;
      this.currentTime = this.held.positionMs / 1000;
      this.paused = !this.held.wanted;
      this.advances = [...this.held.advances];
    }
    return Promise.resolve(this.held);
  }

  acknowledge(advance: Advance): void {
    this.acknowledged.push(advance);
    this.advances = this.advances.filter(
      (found) => found.from !== advance.from || found.to !== advance.to,
    );
  }

  takeCommand(): AudioCommand | null {
    const command = this.command;
    this.command = null;
    return command;
  }

  override play(): Promise<void> {
    this.reason = null;
    return super.play();
  }

  override pause(): void {
    this.reason = null;
    super.pause();
  }

  /** "Play" of the system's controls. */
  userPlay(): void {
    this.reason = 'user';
    this.paused = false;
    this.emit('play');
  }

  /** The player or the system's controls pause. */
  pausedBy(reason: PauseReason): void {
    this.reason = reason;
    this.paused = true;
    this.emit('pause');
  }

  /** The player goes on to the prepared entry by itself. */
  advance(endPositionMs = 240_000): void {
    const item = this.prepared;
    if (!item) throw new Error('nothing is prepared');
    this.advances.push({ from: this.entry, to: item.entry, endPositionMs });
    this.entry = item.entry;
    this.url = item.url;
    this.currentTime = 0;
    this.prepared = null;
    this.emit('advanced');
  }

  /** The current entry ends with nothing prepared, as with the HTML element. */
  finish(): void {
    this.paused = true;
    this.reason = null;
    this.emit('pause');
    this.emit('ended');
  }

  fail(failure: AudioFailure): void {
    this.failure = failure;
    this.emit('error');
  }

  send(action: AudioCommand['action']): void {
    this.command = { id: ++this.commands, action };
    this.emit('command');
  }
}
