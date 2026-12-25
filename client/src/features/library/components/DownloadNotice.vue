<template>
  <div
    v-for="transfer in downloads.transfers"
    :key="transfer.key"
    class="download-notice"
    role="status"
    data-testid="download-progress"
  >
    <q-icon name="download" aria-hidden="true" />
    <span>{{ t('library.download.saving', { name: transfer.name }) }}</span>
    <q-linear-progress
      class="download-notice__bar"
      :indeterminate="transfer.total === null"
      :value="transfer.total ? transfer.received / transfer.total : 0"
    />
    <span v-if="transfer.total" class="mono">
      {{ Math.floor((100 * transfer.received) / transfer.total) }} %
    </span>
  </div>
  <div v-if="downloads.notice" class="download-notice" role="status" data-testid="download-notice">
    <q-icon :name="downloads.notice === 'failed' ? 'error_outline' : 'info'" aria-hidden="true" />
    <span>{{ t(`library.download.${downloads.notice}`) }}</span>
    <q-btn
      flat
      round
      size="sm"
      icon="close"
      :aria-label="t('library.download.dismiss')"
      data-testid="download-notice-close"
      @click="downloads.dismiss()"
    />
  </div>
</template>

<script setup lang="ts">
import { useI18n } from 'vue-i18n';

import { useDownloadStore } from '../downloads';

const { t } = useI18n();
const downloads = useDownloadStore();
</script>

<style scoped>
.download-notice {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-1) var(--space-3);
  border-top: 1px solid var(--color-border);
}

.download-notice__bar {
  max-width: 200px;
}
</style>
