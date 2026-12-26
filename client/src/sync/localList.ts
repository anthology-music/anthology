/** A list the client has itself, shown with `VirtualList` like a list of the server. */
import type { Row, Subscription } from './subscription';

export interface LocalList extends Subscription {
  set(rows: Row[]): void;
}

export function localList(): LocalList {
  const listeners = new Set<() => void>();
  const rows = new Map<number, Row>();
  const list = {
    rows,
    total: 0 as number | null,
    counters: {},
    error: null,
    source: 'cache' as const,
    onChange: (listener: () => void) => {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
    setWindow: () => undefined,
    prune: () => undefined,
    get currentWindow(): [number, number] {
      return [0, rows.size];
    },
    set(next: Row[]) {
      rows.clear();
      next.forEach((row, position) => rows.set(position, row));
      list.total = next.length;
      for (const listener of listeners) listener();
    },
  };
  // `VirtualList` uses no more than these members of a subscription.
  return list as unknown as LocalList;
}
