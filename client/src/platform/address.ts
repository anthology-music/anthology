/** Addresses of the server: it names its resources by paths below its own origin. */
import { platform } from './platform';

export function serverUrl(path: string): string {
  return path.startsWith('/') ? `${platform().serverBase()}${path}` : path;
}

/** The WebSocket needs a full address, with the scheme that matches the server's. */
export function webSocketUrl(path: string): string {
  const base = platform().serverBase() || `${location.protocol}//${location.host}`;
  return `${base.replace(/^http/, 'ws')}${path}`;
}

/** The server's origin as the browser sees it: for the web client, which was loaded from it. */
export function webOrigin(): string {
  return location.origin;
}
