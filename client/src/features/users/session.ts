import type { Schemas } from '@anthology/api-types';
import createClient from 'openapi-fetch';
import type { paths } from '@anthology/api-types';

import { DEVICE_ID, platform, REFRESH_TOKEN } from '@/platform/platform';
import type { KeyValueStorage } from '@/platform/storage';

export type User = Schemas['UserOut'];
type TokenResponse = Schemas['TokenResponse'];

/** Refresh the access token this long before it expires. */
export const REFRESH_MARGIN_MS = 60_000;
/** A failed renewal is tried again after growing pauses, between these two. */
export const RETRY_MIN_MS = 1_000;
export const RETRY_MAX_MS = 30_000;
/** How long a renewed sign-in waits to be stored before it is used anyway. */
export const STORE_WAIT_MS = 3_000;
/** How long leaving a server waits for it to confirm the sign-out. */
export const SIGN_OUT_TIMEOUT_MS = 3_000;

/** `unreachable`: nothing is known, the stored sign-in stays. */
export type RestoreResult = 'signed-in' | 'signed-out' | 'unreachable';

export class AuthError extends Error {
  constructor(public readonly code: string) {
    super(code);
  }
}

export interface SessionState {
  user: User | null;
  deviceId: string | null;
}

/** The answer to a renewal, or null without one. */
export type RenewalAnswer = { response: Response; data?: TokenResponse } | null;

/**
 * Stands around every renewal: it may answer null without sending, which counts as an
 * unreachable server, and it sees how long the request takes and what it answers.
 */
export type RenewalWatch = (send: () => Promise<RenewalAnswer>) => Promise<RenewalAnswer>;

type Listener = (state: SessionState) => void;
type TokenListener = (accessToken: string) => void;

/**
 * Sign-in state of this client: access token in memory, refresh token and device ID in
 * storage. Refreshes are single-flight, because every use of a refresh token replaces it: the
 * server accepts the replaced one again only until the new sign-in is used, and takes its use
 * after that for a theft (spec: users, refresh token rotation). So a new sign-in is stored
 * before it is used.
 */
export class AuthSession {
  private accessTokenValue: string | null = null;
  private expiresAt = 0;
  private refreshing: Promise<void> | null = null;
  private retries = 0;
  /** The latest write to the storage; the storage keeps the order. */
  private writing: Promise<unknown> = Promise.resolve();
  /** Counts sign-outs: answers to requests of an older generation are dropped. */
  private generation = 0;
  private timer: ReturnType<typeof setTimeout> | null = null;
  /** While suspended nothing renews by itself. */
  private suspended = false;
  private listeners = new Set<Listener>();
  private tokenListeners = new Set<TokenListener>();
  private endListeners = new Set<() => void>();
  readonly state: SessionState = { user: null, deviceId: null };
  /** Set by an app that keeps offline content; a token that arrives late is still stored. */
  aroundRefresh: RenewalWatch | null = null;
  private readonly client;

  constructor(
    private readonly storage: KeyValueStorage,
    private readonly options: {
      baseUrl?: string;
      fetch?: typeof fetch;
      now?: () => number;
      /** Renews in place of this session's own request (platform().renewSignIn). */
      renew?: (() => Promise<{ status: number; body: string }>) | null;
    } = {},
  ) {
    this.client = createClient<paths>({
      baseUrl: options.baseUrl ?? '',
      fetch: options.fetch ?? ((request: Request) => globalThis.fetch(request)),
    });
    this.state.deviceId = storage.get(DEVICE_ID);
  }

  private now(): number {
    return this.options.now?.() ?? Date.now();
  }

  get signedIn(): boolean {
    return this.state.user !== null;
  }

  /** A sign-in is stored, whether or not the server has confirmed it yet. */
  get stored(): boolean {
    return this.storage.get(REFRESH_TOKEN) !== null;
  }

  onChange(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  /** Called when a sign-in in use has ended without this client signing out: the device was
   * signed out elsewhere, or another tab signed out. */
  onEnded(listener: () => void): () => void {
    this.endListeners.add(listener);
    return () => this.endListeners.delete(listener);
  }

  /** Called with every new access token (the sync connection sends it as `auth`). */
  onToken(listener: TokenListener): () => void {
    this.tokenListeners.add(listener);
    return () => this.tokenListeners.delete(listener);
  }

  /** Restore a session from the stored refresh token. */
  async restore(): Promise<RestoreResult> {
    if (this.signedIn) return 'signed-in';
    if (!this.storage.get(REFRESH_TOKEN)) return 'signed-out';
    try {
      await this.refresh();
      return 'signed-in';
    } catch (error) {
      return error instanceof AuthError && error.code === 'signed_out'
        ? 'signed-out'
        : 'unreachable';
    }
  }

  async setupRequired(): Promise<boolean> {
    const { data, error } = await this.reach(this.client.GET('/api/v1/setup'));
    if (error || !data) throw new AuthError('server_unreachable');
    return data.required;
  }

  async setup(account: { username: string; display_name: string; password: string }) {
    const generation = this.generation;
    const { data, error, response } = await this.reach(
      this.client.POST('/api/v1/setup', { body: { ...account, device: this.device() } }),
    );
    if (error || !data)
      throw new AuthError(response.status === 409 ? 'setup_not_allowed' : 'failed');
    this.expect(generation);
    await this.apply(data);
  }

  async login(username: string, password: string): Promise<void> {
    const generation = this.generation;
    const { data, error, response } = await this.reach(
      this.client.POST('/api/v1/auth/login', {
        body: { username, password, device: this.device() },
      }),
    );
    if (error || !data) {
      throw new AuthError(response.status === 401 ? 'invalid_credentials' : 'failed');
    }
    this.expect(generation);
    await this.apply(data);
  }

  async logout(): Promise<void> {
    const token = this.accessTokenValue;
    const removed = this.clear();
    if (token) await this.tellSignOut(token);
    await removed;
  }

  /**
   * Sign out at the server, renewing the access token if needed, without forgetting anything
   * here. Gives up after the timeout: the server may be gone.
   */
  async signOutAtServer(timeoutMs = SIGN_OUT_TIMEOUT_MS): Promise<void> {
    let timer: ReturnType<typeof setTimeout> | undefined;
    await Promise.race([
      this.accessToken()
        .then((token) => (token ? this.tellSignOut(token) : undefined))
        .catch(() => undefined),
      new Promise<void>((resolve) => (timer = setTimeout(resolve, timeoutMs))),
    ]);
    clearTimeout(timer);
  }

  /** Forget the sign-in and the device ID, which belong to one server. */
  async forget(): Promise<void> {
    const signedOut = this.clear();
    this.state.deviceId = null;
    await Promise.all([signedOut, this.storage.remove(DEVICE_ID)]);
  }

  /** A valid access token; refreshes first if it expires within the margin. */
  async accessToken(): Promise<string | null> {
    if (!this.signedIn && !this.storage.get(REFRESH_TOKEN)) return null;
    if (!this.accessTokenValue || this.expiresAt - this.now() < REFRESH_MARGIN_MS) {
      await this.refresh();
    }
    return this.accessTokenValue;
  }

  /**
   * Wait until a renewal on its way is stored: the new sign-in may have been used already, and
   * then the replaced token signs the device out.
   */
  async settled(): Promise<void> {
    await this.refreshing?.catch(() => undefined);
    await this.writing.catch(() => undefined);
  }

  /** Exchange the refresh token; concurrent callers share one request. */
  refresh(): Promise<void> {
    if (this.refreshing) return this.refreshing;
    const running: Promise<void> = this.doRefresh().finally(() => {
      if (this.refreshing === running) this.refreshing = null;
    });
    this.refreshing = running;
    return running;
  }

  private async doRefresh(): Promise<void> {
    const refreshToken = this.storage.get(REFRESH_TOKEN);
    if (!refreshToken) {
      await this.ended();
      throw new AuthError('signed_out');
    }
    const generation = this.generation;
    const renew = this.options.renew;
    const send = renew
      ? () => this.renewedBy(renew)
      : () =>
          this.reach(
            this.client.POST('/api/v1/auth/refresh', { body: { refresh_token: refreshToken } }),
          ).catch(() => null);
    const answer = await (this.aroundRefresh ? this.aroundRefresh(send) : send());
    this.expect(generation);
    if (answer?.data) {
      await this.apply(answer.data);
      return;
    }
    if (answer?.response.status === 401) {
      await this.ended();
      throw new AuthError('signed_out');
    }
    this.retryLater();
    throw new AuthError('server_unreachable');
  }

  /** A renewal by the native part, which uses the token it keeps. */
  private async renewedBy(
    renew: () => Promise<{ status: number; body: string }>,
  ): Promise<RenewalAnswer> {
    // What is still being written must be what it reads.
    await this.writing.catch(() => undefined);
    const answer = await renew().catch(() => null);
    if (!answer || answer.status < 200) return null;
    const response = new Response(null, { status: answer.status });
    if (answer.status !== 200) return { response };
    return { response, data: JSON.parse(answer.body) as TokenResponse };
  }

  /** Stop renewing by the clock, e.g. while the app rests in the background. */
  suspend(): void {
    this.suspended = true;
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
  }

  /** Renew at once and go on renewing by the clock. */
  async resume(): Promise<void> {
    this.suspended = false;
    if (this.stored) await this.refresh().catch(() => undefined);
  }

  /** A request that gets no answer at all. */
  private async reach<T>(request: Promise<T>): Promise<T> {
    try {
      return await request;
    } catch {
      throw new AuthError('server_unreachable');
    }
  }

  private expect(generation: number): void {
    if (generation !== this.generation) throw new AuthError('signed_out');
  }

  private async tellSignOut(token: string): Promise<void> {
    await this.client
      .POST('/api/v1/auth/logout', { headers: { Authorization: `Bearer ${token}` } })
      .catch(() => undefined);
  }

  private device(): Schemas['DeviceIn'] {
    return { ...platform().describeDevice(), id: this.state.deviceId };
  }

  /**
   * Store the sign-in, then use it: an app that ends before it is stored comes back with the
   * old token, which the server accepts only as long as nothing of the new one was used. A
   * storage that takes too long (a prompt of the credential store) is not waited for.
   */
  private async apply(tokens: TokenResponse): Promise<void> {
    const generation = this.generation;
    const stored = Promise.all([
      this.storage.set(REFRESH_TOKEN, tokens.refresh_token),
      this.storage.set(DEVICE_ID, tokens.device_id),
    ]);
    this.writing = stored;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let failure: { error: unknown } | undefined;
    await Promise.race([
      stored.catch((error: unknown) => (failure = { error })),
      new Promise<void>((resolve) => (timer = setTimeout(resolve, STORE_WAIT_MS))),
    ]);
    clearTimeout(timer);
    // A sign-out meanwhile wins: nothing of this sign-in is used.
    if (generation !== this.generation) return;
    this.accessTokenValue = tokens.access_token;
    this.expiresAt = Date.parse(tokens.expires_at);
    this.retries = 0;
    this.state.user = tokens.user;
    this.state.deviceId = tokens.device_id;
    this.schedule(this.expiresAt - this.now() - REFRESH_MARGIN_MS);
    this.emit();
    for (const listener of this.tokenListeners) listener(tokens.access_token);
    if (failure) throw failure.error;
  }

  private schedule(delayMs: number): void {
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    if (this.suspended) return;
    this.timer = setTimeout(
      () => void this.refresh().catch(() => undefined),
      Math.max(delayMs, 1_000),
    );
  }

  private retryLater(): void {
    this.schedule(Math.min(RETRY_MAX_MS, RETRY_MIN_MS * 2 ** this.retries));
    this.retries += 1;
  }

  /** Forget the session locally (the device ID stays: it identifies this installation). */
  clear(): Promise<void> {
    this.generation += 1;
    this.refreshing = null;
    this.retries = 0;
    if (this.timer) clearTimeout(this.timer);
    this.timer = null;
    this.accessTokenValue = null;
    this.expiresAt = 0;
    const removed = this.storage.remove(REFRESH_TOKEN);
    const done = Promise.resolve(removed);
    this.writing = done;
    this.state.user = null;
    this.emit();
    return done;
  }

  private async ended(): Promise<void> {
    const { signedIn } = this;
    const removed = this.clear();
    if (signedIn) for (const listener of this.endListeners) listener();
    await removed;
  }

  private emit(): void {
    for (const listener of this.listeners) listener({ ...this.state });
  }
}
