<template>
  <div v-if="versions.notice" class="version-notice" role="status" data-testid="version-notice">
    <q-icon name="warning" aria-hidden="true" />
    <span>
      {{ t(`versions.${versions.notice}Older`, { app: CLIENT_VERSION, server: versions.server }) }}
      <a :href="RELEASES" target="_blank" rel="noopener" data-testid="version-releases">
        {{ t('versions.releases') }}
      </a>
    </span>
    <q-btn
      flat
      round
      size="sm"
      icon="close"
      :aria-label="t('versions.dismiss')"
      data-testid="version-dismiss"
      @click="versions.dismiss()"
    />
  </div>
</template>

<script setup lang="ts">
import { useI18n } from 'vue-i18n';

import { CLIENT_VERSION } from '@/version';

import { useVersionStore } from '../versionStore';

/** Names both versions and the older side (spec: client-apps, Versions of app and server). */
const RELEASES = 'https://github.com/anthology-music/anthology/releases';
const { t } = useI18n();
const versions = useVersionStore();
</script>

<style scoped>
.version-notice {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-1) var(--space-3);
  color: var(--color-status-warning);
}
</style>
