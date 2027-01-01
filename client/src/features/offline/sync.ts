/**
 * One sync run of the offline content of an account (design of change offline-sync, decision 4):
 * read all marks and their tracks, write the index, download what is missing, and only then
 * remove files. An interrupted run removes nothing.
 *
 * Where the native part downloads by itself (`files.order`, the Android app), the run hands over
 * what is missing and ends at once; what became of it is taken into the index by a later run.
 */
import type { OfflineMarkRow, Schemas } from '@anthology/api-types';

import type { Api } from '@/api/client';
import type { OfflineAccountList, OfflineFailureCode, OfflineFiles } from '@/platform/platform';

import { type IndexedMark, type IndexedTrack, markName, type OfflineIndex } from './db';

/** How long to wait before asking again for files that are being prepared. */
export const PREPARING_MS = 3_000;
/** Files asked for in one request; the server takes no more. */
export const BATCH = 3;
/** How often a file that failed for the moment is asked for again in one run. */
export const TRIES = 3;
/** How often a mark is read again because its order changed between two pages. */
const READ_TRIES = 3;

export type SyncProblem = 'disk_full' | 'write_failed';

export interface SyncProgress {
  /** Files that are there, and files that this run downloads in all. */
  done: number;
  total: number;
  /** Bytes of the files being downloaded. */
  received: number;
  expected: number;
}

export interface SyncOutcome {
  /** False: the run was stopped or lost the server; nothing was removed. */
  completed: boolean;
  problem: SyncProblem | null;
}

export interface SyncDeps {
  account: string;
  api: Api;
  files: OfflineFiles;
  index: OfflineIndex;
  /** The marks of the account on this device, as the server streams them. */
  marks: OfflineMarkRow[];
  /** The user's limit for this device, or none. */
  limit: number | null;
  /** The path on the server of a cover in the size it is stored in. */
  coverPath(imageId: string): Promise<string | null>;
  /** Files that are being played and must stay. */
  playing(): string[];
  /** The setting "Prefer stored music", for a native player that chooses itself. */
  preferStored?: boolean;
  /** With `files.order` only. Download over connections that are not metered. */
  unmeteredOnly?: boolean;
  /** The user asked for this run ("Sync now"). */
  asked?: boolean;
  /** Take the result of the order into the index and hand over nothing, or a file that cannot be
   * delivered would be ordered again without end. */
  takeOnly?: boolean;
  signal: AbortSignal;
  progress?(state: SyncProgress): void;
}

class Interrupted extends Error {}

interface ReadMark {
  mark: IndexedMark;
  tracks: IndexedTrack[];
}

interface Wanted {
  key: string;
  size: number;
  trackIds: string[];
  tries: number;
}

function code(error: unknown): OfflineFailureCode | null {
  return (error as { code?: OfflineFailureCode } | null)?.code ?? null;
}

export async function runSync(deps: SyncDeps): Promise<SyncOutcome> {
  try {
    return await new Run(deps).run();
  } catch (error) {
    if (error instanceof Interrupted || deps.signal.aborted) {
      return { completed: false, problem: null };
    }
    throw error;
  }
}

class Run {
  private readonly reads: ReadMark[] = [];
  /** By track ID: the file on the disk. */
  private readonly stored = new Map<string, string>();
  /** By track ID: the file the server names now. */
  private readonly wanted = new Map<string, string>();
  /** Complete files with their size. */
  private disk = new Map<string, number>();
  private before: OfflineAccountList = { tracks: {}, covers: [] };
  private problem: SyncProblem | null = null;

  constructor(private readonly deps: SyncDeps) {}

  private check(): void {
    if (this.deps.signal.aborted) throw new Interrupted();
  }

  /** A request without an answer ends the run. */
  private async answer<T>(request: Promise<T>): Promise<T> {
    try {
      const answer = await request;
      this.check();
      return answer;
    } catch {
      throw new Interrupted();
    }
  }

  async run(): Promise<SyncOutcome> {
    const { account, index, files } = this.deps;
    const known = new Map((await index.marksOf(account)).map((mark) => [mark.mark, mark]));
    const marks = [...this.deps.marks].sort(
      (a, b) => a.created_at.localeCompare(b.created_at) || a.target_id.localeCompare(b.target_id),
    );
    for (const row of marks) {
      const name = markName(row.target_type, row.target_id);
      const read = await this.readMark(row, known.get(name));
      if (read) this.reads.push(read);
    }
    await this.compareWithDisk();
    this.check();
    await this.writeIndex();
    // The old entries stay on the list until the end: an interrupted run removes nothing, also
    // not when another account removes its files.
    await files.setAccountList(account, this.list(true));
    // The downloads do not depend on it: the next run says it again.
    await files.setPreferStored?.(account, this.deps.preferStored ?? true).catch(() => undefined);
    const queue = this.plan();
    await this.saveMarks();
    if (files.order) {
      await this.handOver(queue);
    } else {
      await this.download(queue);
      await this.downloadCovers();
    }
    this.check();
    await this.finish();
    return { completed: true, problem: this.problem };
  }

  // --- reading ----------------------------------------------------------------------------

  private async readMark(row: OfflineMarkRow, previous?: IndexedMark): Promise<ReadMark | null> {
    const { account, index, api } = this.deps;
    const name = markName(row.target_type, row.target_id);
    const old = previous ? await index.tracksOf(account, name) : [];
    for (let attempt = 0; attempt < READ_TRIES; attempt += 1) {
      const pages: IndexedMark['pages'] = [];
      const tracks: IndexedTrack[] = [];
      let revision: string | null = null;
      let after: string | null = null;
      let changed = false;
      do {
        const number: number = pages.length;
        const before = previous?.pages[number];
        const kept = old.filter((track) => track.page === number);
        const version: string | undefined =
          before && before.after === after && kept.length > 0 ? before.version : undefined;
        const { data, response }: { data?: Schemas['OfflineTracks']; response: Response } =
          await this.answer(
            api.GET('/api/v1/offline/marks/{target_type}/{target_id}/tracks', {
              params: {
                path: { target_type: row.target_type, target_id: row.target_id },
                query: { after, known: version ?? null },
              },
            }),
          );
        // Unmarked, deleted or hidden meanwhile.
        if (response.status === 404) return null;
        if (!data) throw new Interrupted();
        if (revision !== null && data.revision !== revision) {
          changed = true;
          break;
        }
        revision = data.revision;
        const rows: Omit<IndexedTrack, 'position'>[] =
          data.tracks === null
            ? kept
            : data.tracks.map((track) => ({
                account,
                mark: name,
                page: number,
                track_id: track.id,
                row: trackRow(track),
                wanted: track.file_key,
                size: track.size_bytes,
                unavailable: null,
              }));
        for (const track of rows) {
          tracks.push({ ...track, position: tracks.length, unavailable: null });
        }
        pages.push({ after, version: data.version, next: data.next_after });
        after = data.next_after;
      } while (after !== null);
      if (changed) continue;
      return {
        mark: {
          account,
          mark: name,
          target_type: row.target_type,
          target_id: row.target_id,
          title: row.title,
          artist: row.artist ?? null,
          owner: row.owner ?? null,
          cover: row.cover ?? null,
          created_at: row.created_at,
          track_count: row.track_count,
          revision: revision ?? '',
          pages,
          missingBytes: 0,
          outdated: 0,
          unavailable: 0,
        },
        tracks,
      };
    }
    // It changes all the time: the next run reads it.
    throw new Interrupted();
  }

  private async compareWithDisk(): Promise<void> {
    const { account, index, files } = this.deps;
    this.disk = new Map((await files.list()).complete.map((file) => [file.name, file.size]));
    this.before = (await files.accountList(account)) ?? { tracks: {}, covers: [] };
    const indexed = new Map(
      (await index.keys.where('account').equals(account).toArray()).map((key) => [
        key.track_id,
        key,
      ]),
    );
    for (const track of this.reads.flatMap((read) => read.tracks)) {
      const id = track.track_id;
      if (track.wanted !== null) this.wanted.set(id, track.wanted);
      // Already there, e.g. for another account; else what this account had.
      const candidates = [track.wanted, this.before.tracks[id]?.stored, indexed.get(id)?.stored];
      const found = candidates.find((name) => !!name && this.disk.has(name));
      if (found) this.stored.set(id, found);
    }
  }

  // --- the index and the list -------------------------------------------------------------

  private trackIds(): Set<string> {
    return new Set(this.reads.flatMap((read) => read.tracks.map((track) => track.track_id)));
  }

  private covers(): string[] {
    const covers = this.reads.flatMap((read) => [
      read.mark.cover,
      ...read.tracks.map((track) => track.row.cover ?? null),
    ]);
    return [...new Set(covers.filter((cover) => cover !== null))];
  }

  private keys() {
    return [...this.trackIds()].map((id) => ({
      account: this.deps.account,
      track_id: id,
      stored: this.stored.get(id) ?? null,
      wanted: this.wanted.get(id) ?? null,
    }));
  }

  /** The native list of the account; `keep` adds what the list had before. */
  private list(keep: boolean): OfflineAccountList {
    const tracks: OfflineAccountList['tracks'] = keep ? { ...this.before.tracks } : {};
    for (const { track_id, stored, wanted } of this.keys()) {
      tracks[track_id] = {
        ...(stored ? { stored } : {}),
        ...(wanted ? { wanted } : {}),
      };
    }
    const covers = new Set([...(keep ? this.before.covers : []), ...this.covers()]);
    return { tracks, covers: [...covers] };
  }

  private async writeIndex(): Promise<void> {
    const { account, index } = this.deps;
    await index.transaction('rw', index.marks, index.tracks, index.keys, async () => {
      await index.marks.where('account').equals(account).delete();
      await index.tracks.where('account').equals(account).delete();
      await index.marks.bulkPut(this.reads.map((read) => read.mark));
      await index.tracks.bulkPut(this.reads.flatMap((read) => read.tracks));
      await index.keys.bulkPut(this.keys());
    });
  }

  private async saveMarks(): Promise<void> {
    await this.deps.index.marks.bulkPut(this.reads.map((read) => read.mark));
  }

  // --- the limit (decision 4) -------------------------------------------------------------

  /** What to download: what is stored counts first, then the marks in the order they were
   * made; a file that does not fit is skipped and its mark says so. */
  private plan(): Wanted[] {
    const { limit } = this.deps;
    const sizes = new Map<string, number>();
    for (const name of [...this.stored.values(), ...this.covers()]) {
      const size = this.disk.get(name);
      if (size !== undefined) sizes.set(name, size);
    }
    let used = [...sizes.values()].reduce((sum, size) => sum + size, 0);
    const queue = new Map<string, Wanted>();
    const skipped = new Set<string>();
    for (const { mark, tracks } of this.reads) {
      const missing = new Set<string>();
      for (const track of tracks) {
        const key = track.wanted;
        const stored = this.stored.get(track.track_id);
        if (key === null || stored === key) continue;
        const queued = queue.get(key);
        if (queued) {
          if (!queued.trackIds.includes(track.track_id)) queued.trackIds.push(track.track_id);
          continue;
        }
        const size = track.size ?? 0;
        // A renewal needs room only for the difference.
        const cost = Math.max(size - (stored ? (this.disk.get(stored) ?? 0) : 0), 0);
        const fits = !skipped.has(key) && (limit === null || used + cost <= limit);
        if (fits) {
          used += cost;
          queue.set(key, { key, size, trackIds: [track.track_id], tries: 0 });
          continue;
        }
        skipped.add(key);
        if (stored) mark.outdated += 1;
        else if (!missing.has(key)) mark.missingBytes += size;
        missing.add(key);
      }
    }
    return [...queue.values()];
  }

  // --- an order for the native part -------------------------------------------------------

  private async handOver(queue: Wanted[]): Promise<void> {
    const { account, api, files, takeOnly } = this.deps;
    if (takeOnly) {
      // Failures and a full disk are shown until the next order.
      const state = await files.orderState!();
      if (state?.account !== account) return;
      for (const { key, reason } of state.failed) {
        const item = queue.find((wanted) => wanted.key === key);
        if (item) await this.failed(item, reason);
      }
      if (state.ended === 'disk_full' || state.ended === 'write_failed') this.problem = state.ended;
      return;
    }
    const { data } = await this.answer(api.POST('/api/v1/offline/ticket'));
    if (!data) throw new Interrupted();
    await files.order!(
      {
        account,
        ticket: data.ticket,
        unmeteredOnly: this.deps.unmeteredOnly ?? true,
        files: queue.map(({ key, size, trackIds }) => ({ key, size, trackIds })),
        covers: this.covers().filter((cover) => !this.disk.has(cover)),
      },
      this.deps.asked ?? false,
    );
  }

  // --- downloading ------------------------------------------------------------------------

  private async download(queue: Wanted[]): Promise<void> {
    const total = queue.length;
    let done = 0;
    const running = new Map<string, [number, number]>();
    const report = () => {
      const sizes = [...running.values()];
      this.deps.progress?.({
        done,
        total,
        received: sizes.reduce((sum, [received]) => sum + received, 0),
        expected: sizes.reduce((sum, [, expected]) => sum + expected, 0),
      });
    };
    report();
    const cancel = () => {
      for (const name of running.keys()) void this.deps.files.cancel(name);
    };
    this.deps.signal.addEventListener('abort', cancel);
    while (queue.length > 0 && this.problem === null) {
      this.check();
      const batch = queue.splice(0, BATCH);
      const { data } = await this.answer(
        this.deps.api.POST('/api/v1/offline/files', {
          body: { track_ids: batch.map((item) => item.trackIds[0]!) },
        }),
      );
      if (!data) throw new Interrupted();
      const preparing: Wanted[] = [];
      const results = await Promise.allSettled(
        batch.map(async (item) => {
          const file = data.find((entry) => entry.track_id === item.trackIds[0]);
          if (file?.status === 'preparing') {
            preparing.push(item);
            return;
          }
          if (!file || file.status !== 'ready' || !file.url || !file.file_key) {
            await this.failed(item, file?.reason ?? 'unknown_track');
            done += 1;
            return;
          }
          const name = file.file_key;
          running.set(name, [0, 0]);
          try {
            await this.deps.files.download(name, file.url, (received, expected) => {
              running.set(name, [received, expected]);
              report();
            });
          } catch (error) {
            this.downloadFailed(error, item, queue);
            return;
          } finally {
            running.delete(name);
          }
          await this.downloaded(item, name);
          done += 1;
          report();
        }),
      );
      for (const result of results) {
        if (result.status === 'rejected') throw result.reason as Error;
      }
      // Asked again first: the server never writes more than one batch for this app, and its
      // copies are fetched before it removes them again.
      queue.unshift(...preparing);
      // Everything asked for is being written.
      if (preparing.length === batch.length) await this.pause(PREPARING_MS);
    }
    this.deps.signal.removeEventListener('abort', cancel);
  }

  private downloadFailed(error: unknown, item: Wanted, queue: Wanted[]): void {
    switch (code(error)) {
      case 'disk_full':
        this.problem = 'disk_full';
        return;
      case 'connection_lost':
      case 'cancelled':
        throw new Interrupted();
      case 'not_ready':
      case 'changed':
      case 'busy':
      case 'http_status':
        item.tries += 1;
        if (item.tries < TRIES) queue.push(item);
        return;
      default:
        this.problem = 'write_failed';
    }
  }

  private async downloaded(item: Wanted, name: string): Promise<void> {
    const { account, index, files } = this.deps;
    // The file the server named when the tracks were read is on the list since the start.
    const listed = item.trackIds.every((id) => this.wanted.get(id) === name);
    for (const id of item.trackIds) {
      this.stored.set(id, name);
      this.wanted.set(id, name);
    }
    await index.keys.bulkPut(
      item.trackIds.map((id) => ({ account, track_id: id, stored: name, wanted: name })),
    );
    if (!listed) await files.setAccountList(account, this.list(true));
  }

  private async failed(item: Wanted, reason: string): Promise<void> {
    const ids = new Set(item.trackIds);
    for (const { mark, tracks } of this.reads) {
      const lost = tracks.filter((track) => ids.has(track.track_id));
      for (const track of lost) track.unavailable = reason;
      const missing = lost.filter((track) => !this.stored.has(track.track_id));
      mark.unavailable += missing.length;
      mark.outdated += lost.length - missing.length;
      if (lost.length) await this.deps.index.tracks.bulkPut(lost);
    }
    await this.saveMarks();
  }

  private async downloadCovers(): Promise<void> {
    for (const cover of this.covers()) {
      this.check();
      if (this.problem !== null) return;
      if (this.disk.has(cover)) continue;
      const path = await this.deps.coverPath(cover);
      if (!path) continue;
      try {
        await this.deps.files.download(cover, path);
      } catch (error) {
        const reason = code(error);
        if (reason === 'disk_full') this.problem = 'disk_full';
        if (reason === 'connection_lost' || reason === 'cancelled') throw new Interrupted();
        // Without a cover its placeholder is shown; the next run asks again.
      }
    }
  }

  private async finish(): Promise<void> {
    const { account, index, files } = this.deps;
    await files.setAccountList(account, this.list(false));
    await files.remove(this.deps.playing());
    const marked = this.trackIds();
    await index.transaction('rw', index.marks, index.keys, async () => {
      await this.saveMarks();
      await index.keys
        .where('account')
        .equals(account)
        .filter((key) => !marked.has(key.track_id))
        .delete();
      await index.keys.bulkPut(this.keys());
    });
  }

  private pause(ms: number): Promise<void> {
    return new Promise((resolve, reject) => {
      const { signal } = this.deps;
      const stop = () => {
        clearTimeout(timer);
        reject(new Interrupted());
      };
      const timer = setTimeout(() => {
        signal.removeEventListener('abort', stop);
        resolve();
      }, ms);
      signal.addEventListener('abort', stop, { once: true });
    });
  }
}

/** The library row without what only offline content needs. */
function trackRow(track: Schemas['OfflineTrack']): IndexedTrack['row'] {
  const row: Partial<Schemas['OfflineTrack']> = { ...track };
  delete row.file_key;
  delete row.size_bytes;
  return row as IndexedTrack['row'];
}
