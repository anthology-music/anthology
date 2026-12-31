<template>
  <section class="settings-section" aria-labelledby="about-title">
    <h2 id="about-title" class="settings-section__title">{{ t('about.title') }}</h2>
    <p
      v-if="about?.prerelease"
      class="about__prerelease"
      role="note"
      data-testid="about-prerelease"
    >
      <q-icon name="science" aria-hidden="true" /> {{ t('about.prerelease') }}
    </p>
    <dl class="about__facts">
      <dt>{{ t('about.server') }}</dt>
      <dd class="mono" data-testid="about-server">
        {{ about ? about.version : '…' }}
        <template v-if="about?.build_version"> · {{ about.build_version }}</template>
        <template v-if="about?.build_commit"> · {{ about.build_commit.slice(0, 12) }}</template>
      </dd>
      <dt>{{ t('about.client') }}</dt>
      <dd class="mono" data-testid="about-client">
        {{ CLIENT_VERSION }}
        <span v-if="mismatch" class="about__mismatch" role="status">
          · <q-icon name="warning" aria-hidden="true" /> {{ t(mismatch) }}
        </span>
      </dd>
      <dt>{{ t('about.license') }}</dt>
      <dd>
        <a :href="`${source}/blob/main/LICENSE`" target="_blank" rel="noopener">
          {{ about?.license ?? 'MIT' }}
        </a>
      </dd>
      <dt>{{ t('about.source') }}</dt>
      <dd>
        <a :href="source" target="_blank" rel="noopener" data-testid="about-source">{{ source }}</a>
      </dd>
    </dl>
    <q-btn
      outline
      no-caps
      icon="description"
      :label="t('about.thirdParty')"
      data-testid="about-licenses"
      @click="showLicenses"
    />
    <q-dialog v-model="open">
      <q-card class="about__licenses" data-testid="about-licenses-dialog">
        <q-card-section class="about__licenses-head">
          <h3 class="about__licenses-title">{{ t('about.thirdParty') }}</h3>
          <q-btn v-close-popup flat round icon="close" :aria-label="t('about.close')" />
        </q-card-section>
        <q-card-section v-if="appLicenses" data-testid="about-licenses-app">
          <h4 class="about__licenses-part">{{ t('about.client') }}</h4>
          <pre class="about__text mono">{{ appLicenses }}</pre>
        </q-card-section>
        <q-card-section v-if="appLicenseFiles.length" data-testid="about-licenses-texts">
          <h4 class="about__licenses-part">{{ t('about.licenseTexts') }}</h4>
          <p v-if="texts === null" class="text-muted">{{ t('about.loading') }}</p>
          <pre v-else class="about__text mono">{{ texts }}</pre>
        </q-card-section>
        <q-card-section data-testid="about-licenses-server">
          <h4 v-if="appLicenses" class="about__licenses-part">{{ t('about.server') }}</h4>
          <p v-if="licenses === null" class="text-muted">{{ t('about.loading') }}</p>
          <pre v-else class="about__text mono">{{ licenses }}</pre>
        </q-card-section>
      </q-card>
    </q-dialog>
  </section>
</template>

<script setup lang="ts">
import type { Schemas } from '@anthology/api-types';
import { computed, onMounted, ref } from 'vue';
import { useI18n } from 'vue-i18n';

import { olderSide } from '@/features/client-apps/versions';
import { platform } from '@/platform/platform';
import { getServices } from '@/services';
import { CLIENT_VERSION } from '@/version';

/** Version, build and licenses of this installation (change first-release). */
const { t } = useI18n();
const about = ref<Schemas['About'] | null>(null);
const licenses = ref<string | null>(null);
const texts = ref<string | null>(null);
const open = ref(false);
const source = computed(
  () => about.value?.source ?? 'https://github.com/anthology-music/anthology',
);

const { appLicenses, appLicenseFiles, choosesServer } = platform();
/** The web client should be as new as its server; an app may be newer within the same line. */
const mismatch = computed(() => {
  const server = about.value?.version;
  if (!server) return null;
  if (!choosesServer) return server === CLIENT_VERSION ? null : 'about.mismatch';
  const older = olderSide(CLIENT_VERSION, server);
  return older ? `about.${older}Older` : null;
});

onMounted(async () => {
  // Also shown without a connection (spec: offline).
  const answer = await getServices()
    .api.GET('/api/v1/about')
    .catch(() => null);
  about.value = answer?.data ?? null;
});

/** The files are the app's own: read them from its own origin, not from the server. */
async function loadTexts(): Promise<void> {
  if (texts.value !== null || !appLicenseFiles.length) return;
  const read = appLicenseFiles.map(async (file) => {
    const answer = await fetch(file);
    if (!answer.ok) throw new Error(file);
    return answer.text();
  });
  const found = await Promise.all(read).catch(() => null);
  texts.value = found ? found.join('\n\n') : t('about.textsUnavailable');
}

async function showLicenses(): Promise<void> {
  open.value = true;
  void loadTexts();
  if (licenses.value !== null) return;
  const answer = await getServices()
    .api.GET('/api/v1/about/licenses', { parseAs: 'text' })
    .catch(() => null);
  licenses.value = answer?.data ?? t('about.unavailable');
}
</script>

<style scoped>
.about__prerelease {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
  border-radius: var(--radius-sm);
  background: var(--color-active-bg);
}

.about__facts {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: var(--space-1) var(--space-4);
  margin: 0 0 var(--space-3);
}

.about__facts dt {
  color: var(--color-text-secondary);
}

.about__facts dd {
  margin: 0;
}

.about__mismatch {
  color: var(--color-status-warning);
}

.about__licenses {
  width: min(900px, 100vw);
}

.about__licenses-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.about__licenses-title {
  margin: 0;
  font-size: var(--text-lg);
}

.about__licenses-part {
  margin: 0 0 var(--space-2);
  font-size: var(--text-base);
}

.about__text {
  max-height: 50vh;
  overflow: auto;
  font-size: var(--text-xs);
  white-space: pre-wrap;
}
</style>
