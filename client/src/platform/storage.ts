/**
 * Small key-value storage interface. The web client uses localStorage, the desktop app the
 * credential store of the system behind the same interface.
 *
 * `get` reflects the latest `set` or `remove` at once. Persisting may take longer: the promise
 * resolves when the value is stored, and values are stored in the order of the calls.
 */
export interface KeyValueStorage {
  get(key: string): string | null;
  set(key: string, value: string): void | Promise<void>;
  remove(key: string): void | Promise<void>;
}

/** A storage that is done when the call returns. */
export interface ImmediateStorage extends KeyValueStorage {
  set(key: string, value: string): void;
  remove(key: string): void;
}

export const browserStorage: ImmediateStorage = {
  get: (key) => globalThis.localStorage?.getItem(key) ?? null,
  set: (key, value) => globalThis.localStorage?.setItem(key, value),
  remove: (key) => globalThis.localStorage?.removeItem(key),
};

export function memoryStorage(initial: Record<string, string> = {}): ImmediateStorage {
  const values = new Map(Object.entries(initial));
  return {
    get: (key) => values.get(key) ?? null,
    set: (key, value) => void values.set(key, value),
    remove: (key) => void values.delete(key),
  };
}
