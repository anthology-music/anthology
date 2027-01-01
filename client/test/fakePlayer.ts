/** The app's own player (`AppPlayer`) as the interface sees it, driven by the test. */
import type {
  AppPlayer,
  PlayerSnapshot,
  StoredEntry,
  StoredQueue,
  StoredTrack,
} from '@/platform/platform';

export const nothing = (): PlayerSnapshot => ({
  server: null,
  account: null,
  entry: null,
  nextId: null,
  positionMs: 0,
  wanted: false,
  waiting: false,
  seekable: true,
  missing: [],
  ticket: false,
  alone: false,
  needsTicket: false,
  unsentPlays: 0,
  queueRevision: 0,
});

export const held = (id: string, stored = true): StoredEntry => ({
  id,
  trackId: `track-${id}`,
  recordingId: `recording-${id}`,
  title: `Stored ${id}`,
  artist: 'Nordlicht',
  album: 'Polarnacht',
  durationMs: 240_000,
  imageId: null,
  stored,
});

export const entry = (id: string): NonNullable<PlayerSnapshot['entry']> => ({
  id,
  title: `Held ${id}`,
  artist: 'Nordlicht',
  album: 'Polarnacht',
  durationMs: 240_000,
  image: null,
});

/** A player that holds entry 1 and will go on to entry 2. */
export const holding = (change: Partial<PlayerSnapshot> = {}): PlayerSnapshot => ({
  ...nothing(),
  server: location.origin,
  account: 'user-1',
  entry: entry('1'),
  nextId: '2',
  wanted: true,
  ticket: true,
  ...change,
});

export class FakePlayer implements AppPlayer {
  readonly formats = ['aac', 'flac'];
  /** What the interface said, in its order. */
  readonly log: string[] = [];
  readonly starts: [string, string, string | undefined][] = [];
  /** The player's own copy of the queue. */
  copy: StoredQueue = { revision: 0, currentId: null, entries: [] };
  /** What the player was given to play from the stored content. */
  readonly given: { tracks: StoredTrack[]; start?: string | undefined; mode?: string }[] = [];
  state: PlayerSnapshot = nothing();
  /** `hold` gets no answer of the server. */
  unanswered = false;
  private listeners: ((snapshot: PlayerSnapshot) => void)[] = [];

  /** The player's snapshot changes. */
  change(change: Partial<PlayerSnapshot>): void {
    this.state = { ...this.state, ...change };
    for (const listener of this.listeners) listener(this.state);
  }

  private said(what: string): Promise<void> {
    this.log.push(what);
    return Promise.resolve();
  }

  start(server: string, account: string, ticket?: string): Promise<void> {
    this.starts.push([server, account, ticket]);
    const same = this.state.server === server && this.state.account === account;
    this.change({
      ...(same ? {} : nothing()),
      server,
      account,
      ticket: ticket !== undefined,
      needsTicket: ticket === undefined,
    });
    return Promise.resolve();
  }

  hold(): Promise<void> {
    this.log.push('hold');
    return this.unanswered ? Promise.reject(new Error('unavailable')) : Promise.resolve();
  }

  release = () => this.said('release');
  sync = (play: boolean) => this.said(`sync ${play}`);
  play = () => this.said('play');
  pause = () => this.said('pause');
  seek = (positionMs: number) => this.said(`seek ${positionMs}`);
  next = () => this.said('next');
  previous = () => this.said('previous');

  /** What the four functions of the own queue do: only a player that is alone takes them. */
  private only(what: string): Promise<void> {
    this.log.push(what);
    if (this.state.alone) return Promise.resolve();
    return Promise.reject(Object.assign(new Error('connected'), { code: 'connected' }));
  }

  startStored(tracks: StoredTrack[], start?: string): Promise<void> {
    if (this.state.alone) this.given.push({ tracks, start });
    return this.only('startStored');
  }

  insertStored(mode: 'next' | 'append', tracks: StoredTrack[]): Promise<void> {
    if (this.state.alone) this.given.push({ tracks, mode });
    return this.only(`insertStored ${mode}`);
  }

  playStored = (id: string) => this.only(`playStored ${id}`);
  removeStored = (id: string) => this.only(`removeStored ${id}`);
  storedQueue = () => Promise.resolve(this.copy);

  clear(): Promise<void> {
    this.log.push('clear');
    this.change(nothing());
    return Promise.resolve();
  }

  snapshot(): Promise<PlayerSnapshot> {
    return Promise.resolve(this.state);
  }

  listen(changed: (snapshot: PlayerSnapshot) => void): Promise<void> {
    this.listeners.push(changed);
    return Promise.resolve();
  }
}
