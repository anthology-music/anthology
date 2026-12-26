/**
 * The native side of the desktop app as the interface sees it: the commands and the events of
 * the app. It behaves as the Rust side promises, including the credential store that marks a
 * stored sign-in as invalid when it refuses to change it.
 */
import type { OfflineAccountList, ServerCheck, StoredServer } from '@/platform/platform';

import { fakeFiles } from './fakeOffline';

export interface Invocation {
  command: string;
  args: unknown;
  options: unknown;
}

export interface SaveOutcome {
  saved?: boolean;
  chosenName?: string;
  /** Reject with this code. */
  code?: string;
  progress?: { received: number; total: number | null }[];
}

type Listener = (event: { payload: unknown }) => void;

export function fakeNative(initial: { server?: StoredServer | null; token?: string } = {}) {
  const native = {
    server: initial.server ?? null,
    /** Entries of the credential store, named after the server. */
    secrets: new Map<string, string>(),
    /** The stored sign-in is marked as invalid. */
    marked: false,
    available: true,
    /** What the store did not take, kept by the native process while the app runs. */
    unkept: null as { server: string; value: string } | null,
    refuseWrite: false,
    refuseDelete: false,
    /** `server_set` and `web_data_clear` reject. */
    refuseServerSet: false,
    refuseClear: false,
    /** What `check_server` answers, by the address as typed. */
    checks: new Map<string, ServerCheck>(),
    save: { saved: true } as SaveOutcome,
    /** How this computer describes itself. */
    system: 'Linux x86_64',
    /** The link that waits to be taken (`link_take`). */
    link: null as { server: string; code: string } | null,
    /** A link arrives while the app runs. */
    open: (link: { server: string; code: string }) => {
      native.link = link;
      native.emit('connect-link');
    },
    update: {
      package: 'linux-deb' as string | null,
      blocked: 'linux' as 'linux' | 'insecure' | 'not_installed' | null,
      /** What `update_download` finds; null if there is nothing newer. */
      version: null as string | null,
      progress: [] as { received: number; total: number | null }[],
      /** `update_download` or `update_install` rejects with this code. */
      downloadCode: null as string | null,
      installCode: null as string | null,
    },
    /** The native file store of offline content. */
    offline: fakeFiles(),
    calls: [] as Invocation[],
    listeners: new Map<string, Set<Listener>>(),
    /** The app ends: what only its process held is gone. */
    quit: () => {
      native.unkept = null;
    },
    /** The native side emits an event. */
    emit: (event: string, payload?: unknown) => {
      for (const listener of native.listeners.get(event) ?? []) listener({ payload });
    },
    invoke: (command: string, args?: unknown, options?: unknown): Promise<unknown> => {
      native.calls.push({ command, args, options });
      try {
        return Promise.resolve(run(command, args, options));
      } catch (error) {
        return Promise.reject(error as Error);
      }
    },
    listen: (event: string, listener: Listener) => {
      const listeners = native.listeners.get(event) ?? new Set<Listener>();
      native.listeners.set(event, listeners.add(listener));
      return Promise.resolve(() => void listeners.delete(listener));
    },
    /** The token the next start of the app would read. */
    storedToken: () =>
      native.marked ? null : (native.secrets.get(native.server?.url ?? '') ?? null),
    commands: (name: string) => native.calls.filter((call) => call.command === name),
  };
  if (initial.token && native.server) native.secrets.set(native.server.url, initial.token);

  function refuse(code: string): never {
    // Tauri rejects with the value the command returned, not with an Error.
    throw { code } as unknown as Error;
  }

  function offline(command: string, args: unknown): unknown {
    const files = native.offline;
    const { name, path, account, list, outbox, playing } = (args ?? {}) as {
      name: string;
      path: string;
      account: string;
      list: OfflineAccountList;
      outbox: unknown;
      playing: string[];
    };
    switch (command) {
      case 'offline_address':
        return files.address();
      case 'offline_refresh':
        return files.refresh();
      case 'offline_list':
        return files.list();
      case 'offline_download':
        return files.download(name, path, (received, total) =>
          native.emit('offline-progress', { name, received, total }),
        );
      case 'offline_cancel':
        return files.cancel(name);
      case 'offline_remove':
        return files.remove(playing);
      case 'offline_free_space':
        return files.freeSpace();
      case 'offline_clear':
        return files.clear();
      case 'offline_account_list_get':
        return files.accountList(account);
      case 'offline_account_list_set':
        return files.setAccountList(account, list);
      case 'offline_other_lists_remove':
        return files.removeOtherLists(account);
      case 'offline_outbox_get':
        return files.outbox(account);
      case 'offline_outbox_set':
        return files.setOutbox(account, outbox);
      default:
        return null;
    }
  }

  function run(command: string, args: unknown, options: unknown): unknown {
    const entry = native.server?.url ?? '';
    if (command.startsWith('offline_')) return offline(command, args);
    switch (command) {
      case 'server_get':
        return native.server;
      case 'web_data_clear':
        if (native.refuseClear) refuse('unavailable');
        // Like the system: the storage of the web engine goes too.
        localStorage.clear();
        return null;
      case 'server_set':
        if (native.refuseServerSet) refuse('write_failed');
        native.server = (args as { server: StoredServer | null }).server;
        return null;
      case 'device_info':
        return { name: 'studio-pc', platform: native.system };
      case 'link_take': {
        const link = native.link;
        native.link = null;
        return link;
      }
      case 'update_state':
        return { package: native.update.package, blocked: native.update.blocked };
      case 'update_download': {
        const { progress, downloadCode, version } = native.update;
        for (const step of progress) native.emit('update-progress', step);
        if (downloadCode) refuse(downloadCode);
        return version ? { version } : null;
      }
      case 'update_install':
        if (native.update.installCode) refuse(native.update.installCode);
        return null;
      case 'secret_get':
        if (native.unkept?.server === entry) {
          return { value: native.unkept.value, available: false };
        }
        return {
          value: native.available ? native.storedToken() : null,
          available: native.available,
        };
      case 'secret_set':
        if (!native.available || native.refuseWrite) {
          if (native.refuseDelete) native.marked = true;
          else native.secrets.delete(entry);
          native.unkept = { server: entry, value: (args as { value: string }).value };
          refuse('unavailable');
        }
        native.secrets.set(entry, (args as { value: string }).value);
        native.marked = false;
        native.unkept = null;
        return null;
      case 'secret_delete':
        native.unkept = null;
        if (!native.available || native.refuseDelete) native.marked = true;
        else native.secrets.delete(entry);
        return null;
      case 'check_server': {
        const { address } = args as { address: string };
        return (
          native.checks.get(address) ?? {
            outcome: 'unreachable',
            url: null,
            encrypted: false,
            version: null,
          }
        );
      }
      case 'save_url':
      case 'save_bytes': {
        const outcome = native.save;
        const id = (args as { id?: string })?.id;
        // Events name the file the user chose, not the one that was suggested.
        const name =
          outcome.chosenName ??
          (command === 'save_url'
            ? (args as { name: string }).name
            : decodeURIComponent(
                (options as { headers: Record<string, string> }).headers['x-file-name']!,
              ));
        for (const progress of outcome.progress ?? []) {
          native.emit('download-progress', { id, name, ...progress });
        }
        if (outcome.code) refuse(outcome.code);
        return { saved: outcome.saved };
      }
      default:
        return null;
    }
  }

  return native;
}

export type FakeNative = ReturnType<typeof fakeNative>;

export function checked(url: string, outcome: ServerCheck['outcome'] = 'ok'): ServerCheck {
  return { outcome, url, encrypted: url.startsWith('https://'), version: '0.2.0' };
}
