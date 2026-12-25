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
  | 'blocked';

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

export interface Platform {
  /** Base of the server's addresses; empty if the client was loaded from the server. */
  serverBase(): string;
  readonly choosesServer: boolean;
  readonly server: ServerControl | null;
  readonly appWindow: AppWindow | null;
  /** The licenses of an installed app's own components (Markdown); null for the web client. */
  readonly appLicenses: string | null;
  readonly sessionStorage: KeyValueStorage;
  /** False if the sign-in ends when the client is closed. */
  readonly signInKept: Ref<boolean>;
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
  appLicenses: null,
  sessionStorage: browserStorage,
  signInKept: ref(true),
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
  // A constant of the build: the web client contains no code of the desktop app.
  if (import.meta.env.ANTHOLOGY_DESKTOP) {
    const { desktopPlatform } = await import('./desktop');
    current = await desktopPlatform();
  }
}
