/**
 * What the rest of the client sees of offline content. Small and without dependencies: the
 * controller, which does the work, is loaded only where offline content exists.
 */
import { defineStore } from 'pinia';

import type { MarkStatus } from './status';
import type { SyncProblem, SyncProgress } from './sync';

const statuses = (): Record<string, MarkStatus> => ({});

export const useOfflineState = defineStore('offlineState', {
  state: () => ({
    /** Without a connection to the server: the app shows its offline content. */
    offline: false,
    /** The server knows offline content, so it is offered. */
    available: false,
    /** The account shown has offline content on this computer. */
    content: false,
    /** Plays and changes of favorites that were not sent yet, of all accounts. */
    unsent: { plays: 0, favorites: 0 },
    /** The marks of the account on this device by `<type>:<id>`, once they are known. */
    marked: null as string[] | null,
    /** What the index says about each mark. */
    status: statuses(),
    syncing: false,
    /** The downloads wait for a connection that is not metered. */
    waiting: false,
    /** "Stop" has ended the downloads until the app starts anew or "Sync now". */
    stopped: false,
    problem: null as SyncProblem | null,
    progress: null as SyncProgress | null,
    /** Raised when the index has other rows, so that pages read it again. */
    revision: 0,
    /** Raised when the user changes what the sync stores: it starts again. */
    settings: 0,
  }),
  actions: {
    settingsChanged() {
      this.settings += 1;
    },
  },
});
