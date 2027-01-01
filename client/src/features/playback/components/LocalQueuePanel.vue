<template>
  <section class="queue-panel" :aria-label="t('playback.queue')" data-testid="queue-panel">
    <p v-if="!rows.length" class="text-muted">{{ t('playback.emptyQueue') }}</p>
    <div v-else class="queue-panel__list">
      <VirtualList :subscription="list" :label="t('playback.queue')" :initial-position="current">
        <template #default="{ row }">
          <div
            class="queue-panel__row"
            :class="{ 'queue-panel__row--current': row.id === player.loaded }"
            :data-testid="`queue-entry-${row.id}`"
          >
            <button
              type="button"
              class="queue-panel__play"
              :aria-label="t('playback.playFromHere', { title: entry(row).track.title })"
              @click="player.playEntry(String(row.id))"
            >
              <span class="queue-panel__title">{{ entry(row).track.title }}</span>
              <span class="text-muted queue-panel__sub">
                {{ entry(row).track.artist }} · {{ entry(row).track.album }}
              </span>
            </button>
            <span v-if="problem(String(row.id))" class="text-muted queue-panel__problem">
              {{ t(`playback.problem.${problem(String(row.id))}`) }}
            </span>
            <q-btn
              flat
              round
              size="sm"
              icon="close"
              :aria-label="t('playback.remove', { title: entry(row).track.title })"
              :data-testid="`queue-remove-${row.id}`"
              @click="player.removeEntry(String(row.id))"
            />
          </div>
        </template>
      </VirtualList>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';

import VirtualList from '@/components/VirtualList.vue';
import { localList } from '@/sync/localList';

import { type OwnEntry, usePlayerStore } from '../store';

/** The entries of the queue the app keeps itself (spec: offline). */
const { t } = useI18n();
const player = usePlayerStore();
const rows = computed(() => player.ownEntries);
const current = computed(() => {
  const at = rows.value.findIndex((found) => found.id === player.loaded);
  return Math.max(at, 0);
});
/** Which tracks have no file, found out when the list is opened and when it changes. */
const missing = ref(new Set<string>());
const list = localList();
const entry = (row: Record<string, unknown>) => row as unknown as OwnEntry;
const problem = (id: string) =>
  player.problems.get(id) ?? (missing.value.has(id) ? 'notStored' : undefined);

watch(
  rows,
  async (entries) => {
    list.set(entries.map((found) => ({ ...found, key: [] })));
    // The app's own player says it with each entry.
    const known = entries.every((found) => found.stored !== undefined);
    const stored = known ? null : await player.storedTracks();
    missing.value = new Set(
      entries
        .filter((found) => (stored ? !stored.has(found.track.id) : !found.stored))
        .map((found) => found.id),
    );
  },
  { immediate: true },
);
</script>

<style scoped src="./queuePanel.css"></style>
