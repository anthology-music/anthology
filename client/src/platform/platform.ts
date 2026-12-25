/**
 * The one place that knows which platform runs the client (ADR 0025). Features never ask for
 * the platform; they ask it for a function or a capability.
 */
export interface Platform {
  /** Base of the server's addresses; empty if the client was loaded from the server. */
  serverBase(): string;
}

const web: Platform = { serverBase: () => '' };

let current: Platform = web;

export function platform(): Platform {
  return current;
}

/** Choose the implementation once at the start, before the services are created. */
export async function loadPlatform(): Promise<void> {
  // A constant of the build: the web client contains no code of the desktop app.
  if (import.meta.env.ANTHOLOGY_DESKTOP) {
    const { desktopPlatform } = await import('./desktop');
    current = await desktopPlatform();
  }
}
