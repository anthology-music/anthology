<template>
  <div class="offline-loss" role="alert" data-testid="offline-loss">
    <p v-if="loss.bytes">
      <q-icon name="warning" aria-hidden="true" />
      {{ t('offline.leaving.content', { size: formatSize(loss.bytes, locale) }) }}
    </p>
    <p v-if="loss.plays">
      <q-icon name="warning" aria-hidden="true" />
      {{ t('offline.leaving.plays', loss.plays) }}
    </p>
    <p v-if="loss.favorites">
      <q-icon name="warning" aria-hidden="true" />
      {{ t('offline.leaving.favorites', loss.favorites) }}
    </p>
  </div>
</template>

<script setup lang="ts">
import { useI18n } from 'vue-i18n';

import { formatSize } from '@/features/library/numbers';

import type { Loss } from '../loss';

defineProps<{ loss: Loss }>();
const { t, locale } = useI18n();
</script>

<style scoped>
.offline-loss {
  color: var(--color-status-warning);
}

.offline-loss p {
  margin: 0;
}
</style>
