/**
 * Updating the app from its server (spec: client-apps, Updating the app from the server). It
 * asks the server over its API, not over a stream: an app too old for the sync protocol needs
 * the update most.
 */
import { defineStore } from 'pinia';
import { computed, ref, watch } from 'vue';

import { usePlayerStore } from '@/features/playback/store';
import { platform } from '@/platform/platform';
import { getServices } from '@/services';

import { type AppPackage, REASONS } from './apps';
import { useVersionStore } from './versionStore';
import { finishUp } from './window';

/** How often the server is asked while it fetches a package. */
export const POLL_MS = 2_000;
/** How long the app says that the music stops, before it installs. */
export const ANNOUNCE_MS = 3_000;

export type UpdateStep =
  | { name: 'idle' }
  /** Asking the server for the package. */
  | { name: 'asking' }
  /** The server is fetching it. */
  | { name: 'fetching' }
  /** The app is downloading it, to install it or to save it as a file. */
  | { name: 'downloading'; received: number; total: number | null }
  | { name: 'installing' }
  /** The system asks the user; the app ends if the user agrees. */
  | { name: 'confirming' }
  /** The package was saved: installing it is the user's step. */
  | { name: 'saved' }
  /** `reason` is a key below `update.reasons`, or of `apps.reasons` if the server named it. */
  | { name: 'failed'; reason: string };

class Failed extends Error {
  constructor(public readonly reason: string) {
    super(reason);
  }
}

const code = (error: unknown) => (error as { code?: string } | null)?.code;

export const useUpdateStore = defineStore('appUpdate', () => {
  const versions = useVersionStore();
  const step = ref<UpdateStep>({ name: 'idle' });
  const busy = computed(() => !['idle', 'saved', 'failed'].includes(step.value.name));
  /** The app installs the update itself, perhaps after the user allows it (`permission`);
   * otherwise it offers the package as a file. */
  const installs = computed(() => {
    const ability = versions.ability;
    return Boolean(ability?.package && [null, 'permission'].includes(ability.blocked));
  });
  /** The packages a user may save where the app installs nothing itself. */
  const files = computed<string[]>(() => {
    const ability = versions.ability;
    if (ability?.blocked === 'linux') return ['linux-deb', 'linux-rpm'];
    if (ability?.blocked !== 'insecure') return [];
    if (ability.package === 'windows-nsis') return ['windows-nsis'];
    return ability.package === 'macos-update' ? ['macos-dmg'] : [];
  });

  // What has ended belongs to the version it was about.
  watch(
    () => versions.server,
    () => {
      if (!busy.value) step.value = { name: 'idle' };
    },
  );

  /** The server's package, fetched first if necessary. */
  async function available(id: string): Promise<AppPackage & { url: string; name: string }> {
    const { api } = getServices();
    let asked = false;
    for (;;) {
      const { data } = await api.GET('/api/v1/apps').catch(() => ({ data: undefined }));
      if (!data) throw new Failed('server');
      if (data.reason) throw new Failed(data.reason);
      let entry = data.packages.find((candidate) => candidate.id === id);
      if (!entry) throw new Failed('not_listed');
      if (!asked && entry.state !== 'available' && entry.state !== 'fetching' && entry.can_fetch) {
        asked = true;
        const answer = await api
          .POST('/api/v1/apps/{package}/fetch', { params: { path: { package: id } } })
          .catch(() => ({ data: undefined }));
        if (!answer.data) throw new Failed('server');
        entry = answer.data;
      }
      if (entry.state === 'available' && entry.url && entry.name) {
        return { ...entry, url: entry.url, name: entry.name };
      }
      if (entry.state !== 'fetching') throw new Failed(entry.reason ?? 'failed');
      step.value = { name: 'fetching' };
      await new Promise((resolve) => setTimeout(resolve, POLL_MS));
    }
  }

  async function freshToken(): Promise<string> {
    const { session } = getServices();
    const token = await session
      .refresh()
      .then(() => session.accessToken())
      .catch(() => null);
    if (!token) throw new Failed('server');
    return token;
  }

  async function download(id: string): Promise<{ version: string } | null> {
    const update = platform().appUpdate!;
    const attempt = async () => {
      const token = await freshToken();
      step.value = { name: 'downloading', received: 0, total: null };
      return update.download(token, (received, total) => {
        step.value = { name: 'downloading', received, total };
      });
    };
    await available(id);
    try {
      return await attempt();
    } catch (error) {
      // The updater reports every refusal of the server alike: ask it, and try once more.
      if (code(error) !== 'update_failed') throw error;
      await available(id);
      return attempt();
    }
  }

  async function run(work: () => Promise<void>): Promise<void> {
    if (busy.value) return;
    step.value = { name: 'asking' };
    try {
      await work();
    } catch (error) {
      const reason = error instanceof Failed ? error.reason : (code(error) ?? 'failed');
      step.value = { name: 'failed', reason };
    }
  }

  /** Where the system asks, the music plays on until it installs: only the position is stored
   * before the question, for the case that the user agrees. */
  async function storePosition(): Promise<void> {
    const player = platform().player;
    if (player) {
      // Without an answer of the server there is nothing more to do.
      await player.hold().catch(() => undefined);
      await player.release().catch(() => undefined);
    }
    await getServices().session.settled();
  }

  /** Desktop: say that the music stops, take the way out and install. */
  async function installAndRestart(): Promise<void> {
    step.value = { name: 'installing' };
    await new Promise((resolve) => setTimeout(resolve, ANNOUNCE_MS));
    const player = usePlayerStore();
    await finishUp();
    try {
      await platform().appUpdate!.install();
    } catch (error) {
      // The app stays: it takes up playback again, paused.
      player.start();
      throw error;
    }
  }

  async function installWhenAsked(): Promise<void> {
    step.value = { name: 'confirming' };
    await storePosition();
    try {
      await platform().appUpdate!.install();
    } catch (error) {
      if (code(error) !== 'cancelled') throw error;
      step.value = { name: 'idle' };
    }
  }

  /** "Update": download and install. */
  function install(): Promise<void> {
    return run(async () => {
      const id = versions.ability?.package;
      if (!id || !installs.value) return void (step.value = { name: 'idle' });
      if (!(await download(id))) {
        void versions.check();
        throw new Failed('nothing_newer');
      }
      if (platform().appUpdate!.systemAsks) await installWhenAsked();
      else await installAndRestart();
    });
  }

  /** The other way: save the package with the app's own way of saving files. */
  function save(id: string): Promise<void> {
    return run(async () => {
      const entry = await available(id);
      step.value = { name: 'downloading', received: 0, total: entry.size ?? null };
      const result = await platform().saveUrl(entry.url, entry.name, ({ received, total }) => {
        step.value = { name: 'downloading', received, total };
      });
      if (result === 'failed') throw new Failed('save');
      step.value = { name: result === 'saved' ? 'saved' : 'idle' };
    });
  }

  /** The key of the text that explains a failure. */
  function reasonKey(reason: string): string {
    if (REASONS.includes(reason) && reason !== 'failed') return `apps.reasons.${reason}`;
    const own = [
      'server',
      'nothing_newer',
      'save',
      'no_release',
      'no_release_key',
      'update_failed',
      'update_refused',
      'not_installable',
      'unavailable',
    ];
    return `update.reasons.${own.includes(reason) ? reason : 'failed'}`;
  }

  return { step, busy, installs, files, install, save, reasonKey };
});
