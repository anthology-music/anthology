/**
 * Whether the server can be reached (design of change offline-sync, decision 8). Only
 * Anthology's own answer to `/health` counts: no answer, 502 to 504 and foreign answers, such
 * as the sign-in page of a public Wi-Fi, mean no connection.
 */
import type { Schemas } from '@anthology/api-types';

export const PROBE_TIMEOUT_MS = 2_000;
/** A second probe follows this long after a first one that failed. */
export const CONFIRM_PAUSE_MS = 1_000;

export interface ReachabilityOptions {
  /** The server's origin. */
  base: string;
  /** Sets the proxy of the web engine right; its time does not count. */
  refresh(): Promise<void>;
  health(health: Schemas['Health']): void;
  /** So many probes in a row have failed that the connection is taken as lost. */
  lost(): void;
}

/** Two failed probes in a row; at the start of the app one is enough. */
const FAILURES = 2;

export class Reachability {
  private stopped = false;
  private failures = 0;
  private confirming: Promise<boolean> | null = null;
  /** How many failures mean that the connection is lost. */
  needed = FAILURES;

  constructor(private readonly options: ReachabilityOptions) {}

  /** For good: the app leaves its server. */
  stop(): void {
    this.stopped = true;
  }

  async probe(): Promise<boolean> {
    if (this.stopped) return false;
    await this.options.refresh().catch(() => undefined);
    const health = await this.ask();
    if (this.stopped) return false;
    if (health) {
      this.failures = 0;
      this.options.health(health);
      return true;
    }
    this.failures += 1;
    if (this.failures >= this.needed) this.options.lost();
    return false;
  }

  /** Probe until it is clear: true if the connection is lost. */
  confirm(): Promise<boolean> {
    this.confirming ??= this.decide().finally(() => (this.confirming = null));
    return this.confirming;
  }

  /** The server answered a renewal with an error, or not in time: no connection either. */
  lose(): void {
    this.failures = Math.max(this.failures, FAILURES);
    this.options.lost();
  }

  private async decide(): Promise<boolean> {
    if (await this.probe()) return false;
    if (this.failures < this.needed) {
      await new Promise((resolve) => setTimeout(resolve, CONFIRM_PAUSE_MS));
      return !(await this.probe());
    }
    return true;
  }

  private async ask(): Promise<Schemas['Health'] | null> {
    try {
      const response = await fetch(`${this.options.base}/api/v1/health`, {
        signal: AbortSignal.timeout(PROBE_TIMEOUT_MS),
        redirect: 'error',
        cache: 'no-store',
      });
      if (!response.ok) return null;
      const health = (await response.json()) as Schemas['Health'];
      return health?.status === 'ok' && typeof health.version === 'string' ? health : null;
    } catch {
      return null;
    }
  }
}
