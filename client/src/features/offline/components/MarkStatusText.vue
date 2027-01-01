<template>
  <span class="mark-status">
    <template v-if="status">
      <span v-for="line in lines" :key="line.key" class="mark-status__line" :class="line.tone">
        <q-icon :name="line.icon" aria-hidden="true" />
        {{ line.text }}
      </span>
    </template>
    <span v-else class="mark-status__line">
      <q-icon :name="idle.icon" aria-hidden="true" />
      {{ t(idle.text) }}
    </span>
  </span>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { useI18n } from 'vue-i18n';

import { formatSize } from '@/features/library/numbers';

import { useOfflineState } from '../state';

/** What a marked album or playlist is up to; always with an icon and words, never color alone. */
const props = defineProps<{ mark: string }>();

const { t, locale } = useI18n();
const state = useOfflineState();
const status = computed(() => state.status[props.mark] ?? null);

/** A mark of which the index knows nothing yet. */
const idle = computed(() => {
  if (state.stopped) return { icon: 'pause_circle', text: 'offline.status.stopped' };
  if (state.waiting) return { icon: 'wifi_off', text: 'offline.status.wifi' };
  return { icon: 'schedule', text: 'offline.status.marked' };
});

const lines = computed(() => {
  const found = status.value;
  if (!found) return [];
  const { total, stored, missingBytes, outdated, unavailable } = found;
  const all: { key: string; icon: string; text: string; tone?: string }[] = [];
  const counts = { done: stored, total };
  const incomplete = stored + unavailable < total;
  if (incomplete && state.stopped) {
    all.push({ key: 'stopped', icon: 'pause_circle', text: t('offline.status.stoppedAt', counts) });
  } else if (incomplete && state.waiting && !missingBytes) {
    all.push({ key: 'wifi', icon: 'wifi_off', text: t('offline.status.wifiAt', counts) });
  } else if (incomplete && state.syncing) {
    all.push({ key: 'running', icon: 'downloading', text: t('offline.status.running', counts) });
  } else if (stored + unavailable < total && !missingBytes) {
    all.push({ key: 'waiting', icon: 'schedule', text: t('offline.status.waiting', counts) });
  } else if (stored === total && !outdated) {
    all.push({ key: 'complete', icon: 'offline_pin', text: t('offline.status.complete') });
  }
  const warn = 'mark-status__line--warning';
  if (missingBytes) {
    const size = formatSize(missingBytes, locale.value);
    const text = t('offline.status.missing', { size });
    all.push({ key: 'missing', icon: 'sd_card_alert', text, tone: warn });
  }
  if (outdated) {
    const text = t('offline.status.outdated', outdated);
    all.push({ key: 'outdated', icon: 'update', text, tone: warn });
  }
  if (unavailable) {
    const text = t('offline.status.unavailable', unavailable);
    all.push({ key: 'unavailable', icon: 'error_outline', text, tone: warn });
  }
  return all;
});
</script>

<style scoped>
.mark-status {
  display: inline-flex;
  flex-wrap: wrap;
  gap: var(--space-3);
  font-size: var(--text-sm);
  color: var(--color-text-secondary);
}

.mark-status__line {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
}

.mark-status__line--warning {
  color: var(--color-status-warning);
}
</style>
