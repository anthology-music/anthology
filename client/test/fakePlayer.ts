/** The app's own player (`AppPlayer`) as the interface sees it, driven by the test. */
import type { AppPlayer, PlayerSnapshot } from '@/platform/platform';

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
  readonly starts: [string, string, string][] = [];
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

  start(server: string, account: string, ticket: string): Promise<void> {
    this.starts.push([server, account, ticket]);
    const same = this.state.server === server && this.state.account === account;
    this.change({ ...(same ? {} : nothing()), server, account, ticket: true });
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
