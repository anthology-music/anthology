/**
 * The player of the Android app (change android-app, decision 5): the plugin `Player`, whose
 * playback happens in the app's media service and follows the queue by itself. This is the
 * bridge to it; the interface's side of it is features/playback/remoteControl.ts.
 */
import type { AppPlayer, PlayerSnapshot, StoredQueue, StoredTrack } from './platform';

/** The native plugin `Player` as it crosses the bridge of Capacitor. */
export interface PlayerPlugin {
  formats(): Promise<{ formats: string[] }>;
  start(options: { server: string; account: string; ticket?: string }): Promise<void>;
  startStored(options: { tracks: StoredTrack[]; start?: string }): Promise<void>;
  insertStored(options: { mode: 'next' | 'append'; tracks: StoredTrack[] }): Promise<void>;
  playStored(options: { id: string }): Promise<void>;
  removeStored(options: { id: string }): Promise<void>;
  storedQueue(): Promise<StoredQueue>;
  hold(): Promise<void>;
  release(): Promise<void>;
  sync(options: { play: boolean }): Promise<void>;
  play(): Promise<void>;
  pause(): Promise<void>;
  seek(options: { positionMs: number }): Promise<void>;
  next(): Promise<void>;
  previous(): Promise<void>;
  clear(): Promise<void>;
  snapshot(): Promise<PlayerSnapshot>;
  addListener(name: 'change', listener: (snapshot: PlayerSnapshot) => void): Promise<unknown>;
}

export function androidPlayer(plugin: PlayerPlugin, formats: string[]): AppPlayer {
  // The plugin's answers carry nothing: every call resolves to nothing.
  const done = async (call: Promise<void>): Promise<void> => {
    await call;
  };
  return {
    formats,
    start: (server, account, ticket) =>
      done(plugin.start({ server, account, ...(ticket === undefined ? {} : { ticket }) })),
    startStored: (tracks, start) =>
      done(plugin.startStored({ tracks, ...(start === undefined ? {} : { start }) })),
    insertStored: (mode, tracks) => done(plugin.insertStored({ mode, tracks })),
    playStored: (id) => done(plugin.playStored({ id })),
    removeStored: (id) => done(plugin.removeStored({ id })),
    storedQueue: () => plugin.storedQueue(),
    hold: () => done(plugin.hold()),
    release: () => done(plugin.release()),
    sync: (play) => done(plugin.sync({ play })),
    play: () => done(plugin.play()),
    pause: () => done(plugin.pause()),
    seek: (positionMs) => done(plugin.seek({ positionMs: Math.round(positionMs) })),
    next: () => done(plugin.next()),
    previous: () => done(plugin.previous()),
    clear: () => done(plugin.clear()),
    snapshot: () => plugin.snapshot(),
    listen: async (changed) => {
      await plugin.addListener('change', changed);
    },
  };
}
