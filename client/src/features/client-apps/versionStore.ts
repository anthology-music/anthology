import { defineStore } from 'pinia';
import { computed, ref, shallowRef } from 'vue';

import { type AppUpdate, platform } from '@/platform/platform';
import { getServices } from '@/services';
import { CLIENT_VERSION } from '@/version';

import { olderSide } from './versions';

/** Also an app that stays connected for days learns of a new version. */
export const CHECK_INTERVAL_MS = 24 * 60 * 60_000;

/** What the app can do about an update: `update_state` of the native side. */
export type UpdateAbility = Awaited<ReturnType<AppUpdate['state']>>;

/**
 * The server's version, as the app sees it. The web client is loaded from its server and has
 * nothing to compare: the store stays empty there.
 */
export const useVersionStore = defineStore('versions', () => {
  const server = ref<string | null>(null);
  /** Whether the server runs a release, which has packages. */
  const release = ref(false);
  /** What the server says it can do, e.g. `offline`; empty while unknown. */
  const features = shallowRef<string[]>([]);
  /** Null while unknown, and if the app cannot say. */
  const ability = shallowRef<UpdateAbility | null>(null);
  /** The server version whose notice about an older server the user has closed. */
  const dismissed = ref<string | null>(null);
  /** "Later": no offer of an update until the next start. */
  const postponed = ref(false);
  const older = computed(() => (server.value ? olderSide(CLIENT_VERSION, server.value) : null));
  /** At most one notice. */
  const notice = computed(() => {
    if (older.value === 'app') return postponed.value ? null : 'app';
    return server.value === dismissed.value ? null : older.value;
  });
  let bound = false;

  async function check(): Promise<void> {
    // Without an answer the last one stands: the connection state says the rest.
    const answer = await getServices()
      .api.GET('/api/v1/health')
      .catch(() => null);
    const version = answer?.data?.version;
    if (!version) return;
    const released = answer.data!.release === true;
    const offers = released && olderSide(CLIENT_VERSION, version) === 'app';
    const found = offers
      ? await platform()
          .appUpdate?.state()
          .catch(() => null)
      : null;
    server.value = version;
    features.value = answer.data!.features ?? [];
    release.value = released;
    ability.value = found ?? null;
  }

  /** What the app can do may have changed: the user was in the system's settings. */
  async function recheckAbility(): Promise<void> {
    if (!ability.value) return;
    const found = await platform()
      .appUpdate?.state()
      .catch(() => null);
    if (found) ability.value = found;
  }

  /** Ask when the sync connection opens, when the server refuses the protocol, and daily. */
  function bind(): void {
    if (bound || !platform().choosesServer) return;
    bound = true;
    const { sync, session } = getServices();
    const { connection } = sync;
    connection.onOpen(() => void check());
    connection.onState((state) => {
      if (state === 'outdated') void check();
    });
    setInterval(() => {
      if (session.signedIn) void check();
    }, CHECK_INTERVAL_MS);
    if (connection.state === 'live' || connection.state === 'outdated') void check();
    if (platform().appUpdate?.allowInstalls) {
      document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') void recheckAbility();
      });
    }
  }

  function dismiss(): void {
    dismissed.value = server.value;
  }

  function postpone(): void {
    postponed.value = true;
  }

  return {
    server,
    features,
    release,
    ability,
    older,
    notice,
    check,
    recheckAbility,
    bind,
    dismiss,
    postpone,
  };
});
