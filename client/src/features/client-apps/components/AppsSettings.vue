<template>
  <!-- The installed app offers no packages, only its own update state. -->
  <section v-if="!inApp" class="settings-section" aria-labelledby="apps-title">
    <h2 id="apps-title" class="settings-section__title">{{ t('apps.title') }}</h2>
    <p>{{ t('apps.intro') }}</p>
    <!-- There is no app to connect on an iPhone or iPad. -->
    <ConnectApp v-if="system !== 'iOS'" />

    <p v-if="loadFailed" class="form-error" role="alert">
      <q-icon name="info" aria-hidden="true" />{{ t('apps.loadFailed') }}
      <q-btn flat no-caps :label="t('apps.retry')" data-testid="app-reload" @click="load" />
    </p>
    <p v-if="actionFailed" class="form-error" role="alert">
      <q-icon name="info" aria-hidden="true" />{{ t('apps.actionFailed') }}
    </p>

    <template v-if="apps">
      <p v-if="apps.reason" data-testid="apps-none">
        <q-icon name="info" aria-hidden="true" />
        {{ t(apps.reason === 'no_release_key' ? 'apps.noReleaseKey' : 'apps.noRelease') }}
      </p>
      <template v-else>
        <p v-if="system === 'iOS'" data-testid="apps-ios">
          <q-icon name="phone_iphone" aria-hidden="true" />
          {{ t('apps.ios') }}
        </p>
        <div v-if="system === 'Linux'" class="apps__linux">
          <span id="apps-linux-label">{{ t('apps.linuxQuestion') }}</span>
          <q-option-group
            v-model="linux"
            inline
            type="radio"
            :options="linuxOptions"
            aria-labelledby="apps-linux-label"
            data-testid="apps-linux"
          />
        </div>
        <div v-if="preferred" data-testid="apps-preferred">
          <h3 class="apps__heading">
            {{ t(system === 'Android' ? 'apps.forDevice' : 'apps.forYou') }}
          </h3>
          <ul class="item-list">
            <AppPackageRow
              preferred
              :entry="preferred"
              :releases-url="apps.releases_url"
              :busy="busy.has(preferred.id)"
              @fetch="fetchPackage(preferred.id)"
              @download="download(preferred.id)"
              @settled="settled"
            />
          </ul>
          <p v-if="system === 'Android' && saved" role="status" data-testid="apps-next-step">
            <q-icon name="info" aria-hidden="true" />
            {{ t('apps.androidNextStep') }}
          </p>
        </div>
        <div v-if="others.length" data-testid="apps-others">
          <h3 class="apps__heading">{{ t(preferred ? 'apps.others' : 'apps.all') }}</h3>
          <ul class="item-list">
            <AppPackageRow
              v-for="entry in others"
              :key="entry.id"
              :entry="entry"
              :releases-url="apps.releases_url"
              :busy="busy.has(entry.id)"
              @fetch="fetchPackage(entry.id)"
              @download="download(entry.id)"
              @settled="settled"
            />
          </ul>
        </div>
      </template>
      <p class="apps__releases">
        <a
          :href="apps.releases_url"
          target="_blank"
          rel="noopener noreferrer"
          data-testid="apps-releases"
        >
          {{ t('apps.releases') }}
        </a>
      </p>
    </template>

    <AuthorityCertificate v-if="authority" :authority="authority" @download="downloadAuthority" />
  </section>
  <AppUpdateSettings v-else />
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue';
import { useI18n } from 'vue-i18n';

import { detectSystem } from '@/platform/device';
import { platform } from '@/platform/platform';
import { getServices } from '@/services';

import { ANDROID_APK, LINUX_PACKAGES, preferredPackage, type Apps, type Authority } from '../apps';
import AppPackageRow from './AppPackageRow.vue';
import AppUpdateSettings from './AppUpdateSettings.vue';
import AuthorityCertificate from './AuthorityCertificate.vue';
import ConnectApp from './ConnectApp.vue';

/** The page "Apps" (spec: client-apps, Getting the apps from the server). */
const { t } = useI18n();
const inApp = platform().choosesServer;
const system = detectSystem();

/** Signed addresses hold for an hour: older ones are asked for again. */
const FRESH_MS = 30 * 60_000;
const apps = shallowRef<Apps | null>(null);
const authority = shallowRef<Authority | null>(null);
const loadFailed = ref(false);
const actionFailed = ref(false);
/** The `.apk` was handed to the browser: what follows is up to the user. */
const saved = ref(false);
const busy = ref(new Set<string>());
const linux = ref<string | null>(null);
let loadedAt = 0;
let latest = 0;
let timer: ReturnType<typeof setTimeout> | undefined;
/** Jobs whose item has ended while the server may still call them fetching. */
const ended = new Set<string>();

const linuxOptions = computed(() =>
  LINUX_PACKAGES.map((id) => ({ value: id, label: t(`apps.linuxTypes.${id}`) })),
);
const installable = computed(
  () => apps.value?.packages.filter((entry) => entry.purposes.includes('install')) ?? [],
);
const preferred = computed(() => {
  const id = preferredPackage(system, linux.value);
  return installable.value.find((entry) => entry.id === id) ?? null;
});
const others = computed(() => installable.value.filter((entry) => entry !== preferred.value));

/** Ask again when a waiting time is over, or shortly after a job's item has ended. */
function schedule(): void {
  clearTimeout(timer);
  const waits = (apps.value?.packages ?? []).flatMap((entry) => {
    if (entry.state === 'fetching' && entry.job_id && ended.has(entry.job_id)) return [1_000];
    if (!entry.retry_at) return [];
    return [Math.max(new Date(entry.retry_at).getTime() - Date.now(), 0) + 1_000];
  });
  if (waits.length) timer = setTimeout(() => void load(), Math.min(...waits));
}

async function load(): Promise<void> {
  const request = ++latest;
  const { data } = await getServices()
    .api.GET('/api/v1/apps')
    .catch(() => ({ data: undefined }));
  if (request !== latest) return;
  loadFailed.value = !data;
  if (data) {
    apps.value = data;
    loadedAt = Date.now();
    schedule();
  }
}

async function loadAuthority(): Promise<void> {
  // Without a configured authority the server answers 404: nothing is shown.
  const { data } = await getServices()
    .api.GET('/api/v1/apps/authority')
    .catch(() => ({ data: undefined }));
  authority.value = data ?? null;
}

function settled(jobId: string): void {
  ended.add(jobId);
  void load();
}

async function fetchPackage(id: string): Promise<void> {
  actionFailed.value = false;
  busy.value.add(id);
  try {
    const { data } = await getServices().api.POST('/api/v1/apps/{package}/fetch', {
      params: { path: { package: id } },
    });
    if (data && apps.value) {
      apps.value = {
        ...apps.value,
        packages: apps.value.packages.map((entry) => (entry.id === data.id ? data : entry)),
      };
      schedule();
    } else {
      actionFailed.value = true;
      await load();
    }
  } catch {
    actionFailed.value = true;
  } finally {
    busy.value.delete(id);
  }
}

async function download(id: string): Promise<void> {
  if (Date.now() - loadedAt > FRESH_MS) await load();
  const entry = apps.value?.packages.find((candidate) => candidate.id === id);
  if (!entry?.url || !entry.name) return;
  await platform().saveUrl(entry.url, entry.name);
  if (id === ANDROID_APK) saved.value = true;
}

async function downloadAuthority(): Promise<void> {
  if (Date.now() - loadedAt > FRESH_MS) await Promise.all([load(), loadAuthority()]);
  // The server names the file itself.
  if (authority.value) {
    await platform().saveUrl(authority.value.url, 'anthology-authority.crt');
  }
}

onMounted(() => {
  if (inApp) return;
  void load();
  void loadAuthority();
});
onBeforeUnmount(() => {
  latest += 1;
  clearTimeout(timer);
});
</script>

<style scoped>
.apps__linux {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-3);
  margin-bottom: var(--space-3);
}

.apps__heading {
  margin: var(--space-3) 0 var(--space-2);
  font-size: var(--text-base);
  font-weight: var(--weight-bold);
}

.apps__releases {
  margin: var(--space-3) 0 0;
}
</style>
