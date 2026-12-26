<template>
  <q-page class="page">
    <PageHeader :title="t('offline.title')" :description="t('offline.description')" />
    <p v-if="marks && marks.length === 0" class="text-muted">{{ t('offline.empty') }}</p>
    <ul class="offline-page__marks">
      <li v-for="mark in marks" :key="mark.mark" :data-testid="`offline-mark-${mark.target_id}`">
        <span>{{ mark.title }}</span>
        <span class="text-muted">{{ mark.artist ?? mark.owner }}</span>
      </li>
    </ul>
  </q-page>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';

import PageHeader from '@/components/PageHeader.vue';

import { useOffline } from '../controller';
import type { IndexedMark } from '../db';
import { useOfflineState } from '../state';

/** The marked albums and playlists of this account on this computer (spec: offline). */
const { t } = useI18n();
const offline = useOffline();
const state = useOfflineState();
const marks = ref<IndexedMark[] | null>(null);

watch(
  () => state.revision,
  async () => (marks.value = await offline.marks()),
  { immediate: true },
);
</script>

<style scoped>
.offline-page__marks {
  margin: 0;
  padding: 0;
  list-style: none;
}

.offline-page__marks li {
  display: flex;
  flex-direction: column;
  justify-content: center;
  min-height: var(--row-height);
  border-bottom: 1px solid var(--color-border);
}
</style>
