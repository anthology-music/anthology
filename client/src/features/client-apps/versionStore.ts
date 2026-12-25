import { defineStore } from 'pinia';
import { computed, ref } from 'vue';

import { platform } from '@/platform/platform';
import { getServices } from '@/services';
import { CLIENT_VERSION } from '@/version';

import { olderSide } from './versions';

/**
 * The server's version, as the app sees it. The web client is loaded from its server and has
 * nothing to compare: the store stays empty there.
 */
export const useVersionStore = defineStore('versions', () => {
  const server = ref<string | null>(null);
  /** The server version whose notice the user has closed. */
  const dismissed = ref<string | null>(null);
  const older = computed(() => (server.value ? olderSide(CLIENT_VERSION, server.value) : null));
  const notice = computed(() => (server.value === dismissed.value ? null : older.value));
  let bound = false;

  async function check(): Promise<void> {
    // Without an answer the last one stands: the connection state says the rest.
    const answer = await getServices()
      .api.GET('/api/v1/health')
      .catch(() => null);
    if (answer?.data?.version) server.value = answer.data.version;
  }

  /** Ask each time the sync connection opens, and when the server refuses the protocol. */
  function bind(): void {
    if (bound || !platform().choosesServer) return;
    bound = true;
    const { connection } = getServices().sync;
    connection.onOpen(() => void check());
    connection.onState((state) => {
      if (state === 'outdated') void check();
    });
    if (connection.state === 'live' || connection.state === 'outdated') void check();
  }

  function dismiss(): void {
    dismissed.value = server.value;
  }

  return { server, older, notice, bind, dismiss };
});
