/**
 * The one place that knows which platform runs the client (ADR 0025). Features never ask for
 * the platform; they ask it for a function or a capability.
 */
import type { Schemas } from '@anthology/api-types';
import { ref, type Ref } from 'vue';

import { serverUrl } from './address';
import { describeDevice } from './device';
import { browserStorage, type KeyValueStorage } from './storage';

/** The keys under which `sessionStorage` keeps the sign-in of this installation. */
export const REFRESH_TOKEN = 'anthology.refreshToken';
export const DEVICE_ID = 'anthology.deviceId';

/** The server an app belongs to. */
export interface StoredServer {
  url: string;
  deviceId: string | null;
  /** The user has confirmed that the connection to it is not encrypted. */
  insecureConfirmed: boolean;
}

export type CheckOutcome =
  | 'ok'
  | 'certificate'
  | 'not_anthology'
  | 'too_old'
  | 'unreachable'
  | 'invalid_address'
  | 'insecure_redirect'
  /** The app reached the server, its web engine did not. */
  | 'blocked'
  /** The server lies in the local network, which the system does not let the app reach yet
   * (spec: client-apps, Access to the local network). */
  | 'local_network';

export interface ServerCheck {
  outcome: CheckOutcome;
  /** The origin that answered, without a trailing slash. */
  url: string | null;
  encrypted: boolean;
  version: string | null;
}

/** Choosing the server: only for clients that are not loaded from it. */
export interface ServerControl {
  current(): StoredServer | null;
  check(address: string): Promise<ServerCheck>;
  save(server: StoredServer | null): Promise<void>;
  /** Remove everything the web engine has stored or cached, e.g. covers and audio. */
  clearWebData(): Promise<void>;
  /** The system's permission for the local network; null where there is none. */
  readonly localNetwork: LocalNetworkAccess | null;
}

export interface LocalNetworkAccess {
  /** The current server lies in the local network and the permission is missing. */
  missing(): Promise<boolean>;
  /** The app may reach the local network, wherever the server is. */
  allowed(): Promise<boolean>;
  /** Let the system ask; say why before. Resolves with whether it is allowed now: false also
   * when the system does not ask any more. */
  allow(): Promise<boolean>;
  /** The system's settings of the app, where the permission can still be given. */
  openSettings(): Promise<void>;
}

/** The system's Back button or gesture (spec: client-apps, Android app > Back). */
export interface AppBack {
  /** Call `pressed` for every Back; the system then does nothing by itself. */
  listen(pressed: () => void): Promise<void>;
  /** Leave the app; music that plays goes on. */
  leave(): Promise<void>;
}

export type SaveResult = 'saved' | 'cancelled' | 'failed';

export interface SaveProgress {
  /** The name the file is saved under, which the user may have changed. */
  name: string;
  received: number;
  total: number | null;
}

export interface TrayState {
  /** There is something to play or pause. */
  canPlay: boolean;
  playing: boolean;
  labels: { show: string; play: string; pause: string; next: string; quit: string };
}

export type TrayAction = 'playPause' | 'next';

/**
 * The window and the tray icon of an installed app (spec: client-apps, Playback with a closed
 * window). "Show" is carried out by the app itself.
 */
export interface AppWindow {
  listen(handlers: {
    /** The user closes the window, which stays open until the client answers. */
    close(): void;
    /** The system or the tray asks the app to end. */
    quit(): void;
    tray(action: TrayAction): void;
  }): Promise<void>;
  /** Hide the window; the app keeps running. */
  hide(): Promise<void>;
  /** End the app at once: the client has finished its way out. */
  quit(): Promise<void>;
  setTray(state: TrayState): Promise<void>;
}

/** A link that asks to connect the app (spec: client-apps, Connecting the app from the browser). */
export interface AppLink {
  /** Call `received` whenever a link arrives while the app runs; `take` then returns it. */
  listen(received: () => void): Promise<void>;
  /** The last link, once. Neither it nor its code is ever logged, shown or stored. */
  take(): Promise<{ server: string; code: string } | null>;
}

/**
 * Updating an installed app from its server. Failures reject with `{ code }`, one of
 * `not_installable`, `update_failed`, `update_refused` and `unavailable`; `install` also with
 * `cancelled` if the user declines the system's question, which is no failure.
 */
export interface AppUpdate {
  state(): Promise<{
    /** The ID of the package that replaces this app. */
    package: string | null;
    /** `permission`: the system does not let the app install, until the user allows it. */
    blocked: 'linux' | 'insecure' | 'not_installed' | 'permission' | null;
  }>;
  /** Download and verify the server's version; null if there is nothing newer. */
  download(
    token: string,
    progress: (received: number, total: number | null) => void,
  ): Promise<{ version: string } | null>;
  /** Installs the download, which ends the app; desktop apps start the new version. */
  install(): Promise<void>;
  /** Open the system's setting that allows the app to install; only where `permission` can
   * block. */
  readonly allowInstalls?: () => Promise<void>;
  /** The system asks the user before it installs (Android): the app neither announces anything
   * nor stops the music before. */
  readonly systemAsks?: boolean;
  /** The system asks for access to the stored sign-in after an update (macOS). */
  readonly asksForSignIn: boolean;
}

/** A file of the offline store: a file key or an image ID. */
export interface OfflineFile {
  name: string;
  /** Bytes on the disk. */
  size: number;
}

/** The files one account needs, as the native part keeps them. */
export interface OfflineAccountList {
  /** By track ID: the file key on the disk and the one the server names now. */
  tracks: Record<string, { stored?: string; wanted?: string }>;
  /** Image IDs. */
  covers: string[];
}

/** The codes with which the functions of `OfflineFiles` reject, as `{ code }`. */
export type OfflineFailureCode =
  | 'unavailable'
  | 'write_failed'
  | 'disk_full'
  | 'refused_path'
  | 'redirected'
  | 'http_status'
  | 'connection_lost'
  | 'not_ready'
  | 'changed'
  | 'busy'
  | 'cancelled';

/** What the native part is to download (design of change android-offline, decision 3). */
export interface OfflineOrder {
  account: string;
  /** The access of the downloads, from `POST /offline/ticket`. */
  ticket: string;
  unmeteredOnly: boolean;
  files: { key: string; size: number; trackIds: string[] }[];
  /** Image IDs. */
  covers: string[];
}

/** What the native part has done with the order it has. */
export interface OfflineOrderState {
  /** Counts the orders. */
  id: number;
  account: string;
  /** Files and covers of the order, and those that are there or have failed for good. */
  total: number;
  done: number;
  /** Bytes of the files. */
  received: number;
  expected: number;
  /** A download job is at work. */
  active: boolean;
  /** It waits for a connection that is not metered. */
  waiting: boolean;
  /** By file key or image ID. */
  failed: { key: string; reason: string }[];
  /** "Stop" in the notification has ended the downloads, until the app starts anew. */
  stopped: boolean;
  /** `refused`: the server does not take the ticket any more. */
  ended: 'done' | 'disk_full' | 'write_failed' | 'refused' | null;
}

/**
 * Offline content of an installed app (spec: offline). The native part owns the files; the
 * client names them by file key or image ID. All of it belongs to the configured server.
 */
export interface OfflineFiles {
  /**
   * The address of the file service; a file name is appended to it. Ask before each track: the
   * address changes with a start and with the server, and the proxy of the system may too.
   */
  address(): Promise<string>;
  /** Call before probing whether the server can be reached: the proxy may have changed. */
  refresh(): Promise<void>;
  list(): Promise<{ complete: OfflineFile[]; partial: OfflineFile[] }>;
  /** Fetch `path` of the server into the file `name`, going on where an earlier try stopped. */
  download(
    name: string,
    path: string,
    progress?: (received: number, total: number) => void,
  ): Promise<void>;
  cancel(name: string): Promise<void>;
  /** Delete what no account's list names, except `playing` and what is being downloaded. */
  remove(playing: string[]): Promise<void>;
  /** Bytes that downloads may still use. */
  freeSpace(): Promise<number>;
  /**
   * Delete every file of the server, lists and outboxes of all accounts included. Not for
   * "Remove everything", which must keep the outboxes.
   */
  clear(): Promise<void>;
  accountList(account: string): Promise<OfflineAccountList | null>;
  setAccountList(account: string, list: OfflineAccountList): Promise<void>;
  /** Remove the lists of every other account; their outboxes stay. */
  removeOtherLists(account: string): Promise<void>;
  outbox(account: string): Promise<unknown>;
  /** `null` removes the outbox. */
  setOutbox(account: string, outbox: unknown): Promise<void>;
  /**
   * Only where the native part downloads by itself, also while the interface does not run (the
   * Android app): hand over what is missing. It replaces the order before, also an empty one, and
   * resolves when downloads that it does not name have stopped. The account's list has to be
   * written before. `resume`: the user asked for it, so what "Stop" has ended goes on.
   */
  readonly order?: (order: OfflineOrder, resume: boolean) => Promise<void>;
  /** With `order`: what became of it; null if there is none. */
  readonly orderState?: () => Promise<OfflineOrderState | null>;
  /** With `order`: call `changed` when the state changes while the app is visible. */
  readonly onOrder?: (changed: (state: OfflineOrderState) => void) => Promise<() => void>;
  /** Only where the native player chooses between the stored file and the stream by itself:
   * the setting "Prefer stored music", which has to hold without the interface. */
  readonly setPreferStored?: (account: string, prefer: boolean) => Promise<void>;
  /** Only where downloads show a notification that the system has to allow: asks at most once
   * and resolves at once where there is nothing to ask. */
  readonly askNotifications?: () => Promise<{ granted: boolean }>;
}

/** A signed address below the server's, valid for `expires_in` seconds from its answer. */
export interface PlayerAddress {
  url: string;
  expires_in: number;
}

/** What the app's own player holds and does, as it last said. */
export interface PlayerSnapshot {
  /** The origin of the server and the account it plays for; null before `start` and after
   * `clear`. */
  server: string | null;
  account: string | null;
  /** The entry it holds; null if it holds nothing. */
  entry: {
    id: string;
    title: string;
    artist: string;
    album: string;
    /** As the player knows it, else the track's. */
    durationMs: number;
    image: PlayerAddress | null;
  } | null;
  /** The next entry of the server's last answer, also if it cannot be delivered. */
  nextId: string | null;
  positionMs: number;
  /** The user wants sound, also while a call or a lost network silences it. */
  wanted: boolean;
  waiting: boolean;
  seekable: boolean;
  /** Entries it could not play. */
  missing: string[];
  /** It has an access to the server that was not refused. */
  ticket: boolean;
  /** It plays without the server: from the stored content and its own copy of the queue. */
  alone: boolean;
  /** Only the interface can bring it a new access. */
  needsTicket: boolean;
  /** Plays it has counted without a connection that have not reached the server. */
  unsentPlays: number;
  /** Raised whenever `storedQueue()` would answer something else but the current entry. */
  queueRevision: number;
}

/** A stored track as the player takes it into its own queue. */
export interface StoredTrack {
  trackId: string;
  recordingId: string;
  title: string;
  artist: string;
  album: string;
  durationMs: number;
  imageId: string | null;
}

export interface StoredEntry extends StoredTrack {
  id: string;
  /** False: its track has no file here, so it is passed over without a connection. */
  stored: boolean;
}

/** The player's own copy of the queue. */
export interface StoredQueue {
  revision: number;
  currentId: string | null;
  entries: StoredEntry[];
}

/**
 * A player of the app that follows the queue of this device by itself, also while the
 * interface does not run (change android-app, decision 5). The interface is its remote
 * control: it changes the queue at the server and then tells the player.
 */
export interface AppPlayer {
  /** The formats the device decodes, by the server's names. */
  readonly formats: string[];
  /** Who it plays for: another server or account ends what plays, the same ones only replace
   * the ticket. Without a ticket (no connection) it needs one later. */
  start(server: string, account: string, ticket?: string): Promise<void>;
  /** Before the interface changes what is current: resolves when nothing is unanswered, and
   * the player then sends nothing until `sync` or `release` (ten seconds at most). Rejects
   * without an answer of the server. */
  hold(): Promise<void>;
  release(): Promise<void>;
  /** The queue was changed: ask the server and follow. `play`: and play what is current. */
  sync(play: boolean): Promise<void>;
  play(): Promise<void>;
  pause(): Promise<void>;
  seek(positionMs: number): Promise<void>;
  next(): Promise<void>;
  previous(): Promise<void>;
  /** End playback, notification, addresses and ticket. */
  clear(): Promise<void>;
  /**
   * The four functions that change the player's own queue are for the time without a
   * connection: they reject with `{ code: 'connected' }` if the player is not alone, and the
   * interface then changes the queue at the server. `startStored` replaces the queue and plays
   * from the track `start`, or the first.
   */
  startStored(tracks: StoredTrack[], start?: string): Promise<void>;
  insertStored(mode: 'next' | 'append', tracks: StoredTrack[]): Promise<void>;
  /** By entry ID; an entry that does not exist is ignored. */
  playStored(id: string): Promise<void>;
  removeStored(id: string): Promise<void>;
  storedQueue(): Promise<StoredQueue>;
  snapshot(): Promise<PlayerSnapshot>;
  /** Call `changed` whenever the snapshot changes; the position only while the app is
   * visible. */
  listen(changed: (snapshot: PlayerSnapshot) => void): Promise<void>;
}

export interface Platform {
  /** Base of the server's addresses; empty if the client was loaded from the server. */
  serverBase(): string;
  readonly choosesServer: boolean;
  readonly server: ServerControl | null;
  readonly appWindow: AppWindow | null;
  readonly appLink: AppLink | null;
  readonly appUpdate: AppUpdate | null;
  readonly offlineFiles: OfflineFiles | null;
  /** Null: the client plays with its own `<audio>` element. */
  readonly player: AppPlayer | null;
  /** Null: the system has no Back, or handles it itself. */
  readonly back: AppBack | null;
  /** The system tells metered connections apart, and downloads can be kept off them. */
  readonly meteredConnections: boolean;
  /** False where only the system sets the volume: the interface shows no volume control. */
  readonly volumeControl: boolean;
  /** A phone or tablet, not a computer: texts name it so. */
  readonly handheld: boolean;
  /** The licenses of an installed app's own components (Markdown); null for the web client. */
  readonly appLicenses: string | null;
  /** Files of the app with the texts of those licenses, shown after the list; only where the
   * app brings them (the Android app). */
  readonly appLicenseFiles: readonly string[];
  readonly sessionStorage: KeyValueStorage;
  /** False if the sign-in ends when the client is closed. */
  readonly signInKept: Ref<boolean>;
  /** Null: the interface renews the sign-in itself. Else the native part does, with the token
   * it keeps, and has stored the new one before it answers: the interface may be ended at any
   * moment. `status` 0: the server gave no answer. */
  readonly renewSignIn: (() => Promise<{ status: number; body: string }>) | null;
  /** Without music in the background the app lets its connection to the server rest. */
  readonly suspendsInBackground: boolean;
  describeDevice(): Omit<Schemas['DeviceIn'], 'id'>;
  /** Whether saving answers when the file is there, or only hands it to someone else. */
  readonly confirmsSaving: boolean;
  /** Save a file of the server, given by the path on it. */
  saveUrl(
    path: string,
    name: string,
    onProgress?: (progress: SaveProgress) => void,
  ): Promise<SaveResult>;
  saveBlob(blob: Blob, name: string): Promise<SaveResult>;
  /** Show a web address outside the client. */
  openExternal: (url: string) => void;
  /** Load the interface afresh. */
  reload(): void;
}

export const webPlatform: Platform = {
  serverBase: () => '',
  choosesServer: false,
  server: null,
  appWindow: null,
  appLink: null,
  appUpdate: null,
  offlineFiles: null,
  player: null,
  back: null,
  meteredConnections: false,
  volumeControl: true,
  handheld: false,
  appLicenses: null,
  appLicenseFiles: [],
  sessionStorage: browserStorage,
  signInKept: ref(true),
  renewSignIn: null,
  suspendsInBackground: false,
  describeDevice,
  confirmsSaving: false,
  // The browser saves an attachment itself (spec: library, Context-tagged downloads).
  saveUrl: (path, name) => {
    const link = document.createElement('a');
    link.href = serverUrl(path);
    link.download = name;
    link.rel = 'noopener';
    document.body.append(link);
    link.click();
    link.remove();
    return Promise.resolve('saved');
  },
  saveBlob: (blob, name) => {
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = name;
    link.click();
    URL.revokeObjectURL(link.href);
    return Promise.resolve('saved');
  },
  openExternal: (url) => void globalThis.open(url, '_blank', 'noopener'),
  reload: () => undefined,
};

let current: Platform = webPlatform;

export function platform(): Platform {
  return current;
}

/** Tests: run with another platform. */
export function setPlatform(value: Platform): void {
  current = value;
}

/** Choose the implementation once at the start, before the services are created. */
export async function loadPlatform(): Promise<void> {
  // Constants of the build: the web client contains no code of the apps.
  if (import.meta.env.ANTHOLOGY_DESKTOP) {
    const { desktopPlatform } = await import('./desktop');
    current = await desktopPlatform();
  }
  if (import.meta.env.ANTHOLOGY_ANDROID) {
    const { androidPlatform } = await import('./android');
    current = await androidPlatform();
  }
}
