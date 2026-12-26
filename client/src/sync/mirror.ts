/**
 * A whole list of a stream, by row ID: read window by window and kept current with its deltas.
 * For short lists the client needs completely, such as the queue it may have to play alone.
 */
import type { SyncClient } from './client';
import type { Row } from './subscription';

/** Rows per window: the server sends no more (`MAX_WINDOW`). */
export const MIRROR_WINDOW = 1_000;

export interface Mirror {
  /** Stop following; the rows stay as they are. */
  close(): void;
}

export function mirrorRows(
  sync: SyncClient,
  stream: string,
  params: Record<string, unknown>,
  /** Called with all rows (unordered) whenever the copy is complete and has changed. */
  changed: (rows: Row[]) => void,
): Mirror {
  const subscription = sync.subscribe(stream, params, [0, MIRROR_WINDOW], { cache: false });
  const rows = new Map<string, Row>();
  subscription.onApply((applied) => {
    if ('reset' in applied) {
      rows.clear();
      subscription.setWindow(0, MIRROR_WINDOW);
    } else if ('remove' in applied) rows.delete(applied.remove);
    else if ('upsert' in applied) rows.set(applied.upsert.id, applied.upsert);
    else for (const row of applied.rows) rows.set(row.id, row);
  });
  subscription.onChange(() => {
    const { total } = subscription;
    if (total === null) return;
    const [start, end] = subscription.currentWindow;
    for (let position = start; position < Math.min(end, total); position += 1) {
      if (!subscription.rows.has(position)) return;
    }
    if (end < total) {
      // The next window; the rows of this one stay in the copy.
      subscription.prune(end, end + MIRROR_WINDOW);
      subscription.setWindow(end, end + MIRROR_WINDOW);
      return;
    }
    if (rows.size >= total) changed([...rows.values()]);
  });
  return { close: () => sync.unsubscribe(subscription) };
}
