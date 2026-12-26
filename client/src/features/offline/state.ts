/**
 * What the rest of the client sees of offline content. Small and without dependencies: the
 * controller, which does the work, is loaded only where offline content exists.
 */
import { defineStore } from 'pinia';

import type { SyncProblem, SyncProgress } from './sync';

export const useOfflineState = defineStore('offlineState', {
  state: () => ({
    /** Without a connection to the server: the app shows its offline content. */
    offline: false,
    /** The server knows offline content, so it is offered. */
    available: false,
    syncing: false,
    problem: null as SyncProblem | null,
    progress: null as SyncProgress | null,
    /** Raised by every sync run, so that pages read the index again. */
    revision: 0,
  }),
});
