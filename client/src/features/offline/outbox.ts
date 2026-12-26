/**
 * What happened without a connection and has not reached the server yet (spec: offline, Plays
 * and favorites without a connection): kept natively per account, next to the files, and sent
 * after a connection.
 */
import type { Schemas } from '@anthology/api-types';

import type { Api } from '@/api/client';
import type { OfflineFiles } from '@/platform/platform';

type Play = Schemas['OfflinePlay'];
type Favorite = Schemas['OfflineFavorite'];

export interface OutboxData {
  plays: Play[];
  /** By `<type>:<id>`: only the last change of a favorite is kept. */
  favorites: Record<string, Favorite>;
}

/** The server takes no more in one request. */
export const OUTBOX_BATCH = 500;

const empty = (): OutboxData => ({ plays: [], favorites: {} });

/** A random ID of a play. Not every web engine offers `randomUUID` on the app's origin. */
export function playId(): string {
  if (globalThis.crypto.randomUUID) return globalThis.crypto.randomUUID();
  const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6]! & 0x0f) | 0x40;
  bytes[8] = (bytes[8]! & 0x3f) | 0x80;
  const hex = [...bytes].map((byte) => byte.toString(16).padStart(2, '0')).join('');
  return hex.replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/, '$1-$2-$3-$4-$5');
}

export class Outbox {
  /** Reading and writing the file is one step at a time. */
  private last: Promise<unknown> = Promise.resolve();

  constructor(private readonly files: OfflineFiles) {}

  async read(account: string): Promise<OutboxData> {
    await this.last.catch(() => undefined);
    return this.load(account);
  }

  private async load(account: string): Promise<OutboxData> {
    return ((await this.files.outbox(account)) as OutboxData | null) ?? empty();
  }

  private update(account: string, change: (data: OutboxData) => void): Promise<void> {
    const next = this.last
      .catch(() => undefined)
      .then(async () => {
        const data = await this.load(account);
        change(data);
        const nothing = !data.plays.length && !Object.keys(data.favorites).length;
        await this.files.setOutbox(account, nothing ? null : data);
      });
    this.last = next;
    return next;
  }

  addPlay(account: string, play: Play): Promise<void> {
    return this.update(account, (data) => data.plays.push(play));
  }

  setFavorite(account: string, change: Favorite): Promise<void> {
    return this.update(account, (data) => {
      data.favorites[`${change.target_type}:${change.target_id}`] = change;
    });
  }

  /**
   * Send what the account has, which must be the signed-in one. False if something is left
   * because the server did not take it for now.
   */
  async flush(account: string, api: Api, signedIn: () => boolean): Promise<boolean> {
    for (;;) {
      const plays = (await this.read(account)).plays.slice(0, OUTBOX_BATCH);
      if (!plays.length) break;
      const sent = await deliver(plays, signedIn, (batch) =>
        api.POST('/api/v1/plays', { body: { now: new Date().toISOString(), plays: batch } }),
      );
      const ids = new Set(sent.done.map((play) => play.id));
      await this.update(account, (data) => {
        data.plays = data.plays.filter((play) => !ids.has(play.id));
      });
      if (!sent.all) return false;
    }
    for (;;) {
      const changes = Object.entries((await this.read(account)).favorites).slice(0, OUTBOX_BATCH);
      if (!changes.length) return true;
      const sent = await deliver(changes, signedIn, (batch) =>
        api.POST('/api/v1/favorites/changes', {
          body: { now: new Date().toISOString(), changes: batch.map(([, change]) => change) },
        }),
      );
      await this.update(account, (data) => {
        // By the name it is kept under, so that every round removes what it has sent.
        for (const [name, change] of sent.done) {
          // Changed again meanwhile: the newer change is still to be sent.
          if (data.favorites[name]?.changed_at === change.changed_at) delete data.favorites[name];
        }
      });
      if (!sent.all) return false;
    }
  }
}

/** The server finds something in the request that it will never take. */
const INVALID = [400, 422];

/**
 * Send a batch. If the server refuses it as invalid, its entries go one by one, so that only
 * those refused are lost. `done`: what needs not be sent again; `all`: nothing is left.
 */
async function deliver<T>(
  batch: T[],
  signedIn: () => boolean,
  post: (entries: T[]) => Promise<{ response: Response }>,
): Promise<{ done: T[]; all: boolean }> {
  const send = async (entries: T[]) => {
    if (!signedIn()) return 'later';
    const answer = await post(entries).catch(() => null);
    if (answer?.response.ok) return 'taken';
    return answer && INVALID.includes(answer.response.status) ? 'refused' : 'later';
  };
  const whole = await send(batch);
  if (whole === 'taken') return { done: batch, all: true };
  if (whole === 'later') return { done: [], all: false };
  if (batch.length === 1) return { done: batch, all: true };
  const done: T[] = [];
  for (const entry of batch) {
    if ((await send([entry])) === 'later') return { done, all: false };
    done.push(entry);
  }
  return { done, all: true };
}
