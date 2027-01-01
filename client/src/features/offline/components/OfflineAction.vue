<template>
  <span v-if="shown" class="offline-action">
    <q-btn
      outline
      rounded
      no-caps
      :icon="marked ? 'remove_circle_outline' : 'download_for_offline'"
      :label="t(marked ? 'offline.remove' : 'offline.make')"
      :loading="busy"
      :disable="!state.offline && state.marked === null"
      class="offline-action__button"
      :data-testid="`offline-toggle-${targetId}`"
      @click="toggle"
    />
    <MarkStatusText v-if="marked" :mark="name" :data-testid="`offline-status-${targetId}`" />
    <span v-if="problem" role="alert" class="offline-action__problem" data-testid="offline-problem">
      <q-icon name="cloud_off" aria-hidden="true" /> {{ t(`offline.${problem}`) }}
    </span>
    <span v-else-if="marked && state.problem" class="offline-action__problem" role="status">
      <q-icon name="warning" aria-hidden="true" /> {{ t(`offline.problem.${state.problem}`) }}
    </span>
  </span>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';
import { useI18n } from 'vue-i18n';

import { platform } from '@/platform/platform';
import { getServices } from '@/services';

import { useOfflineState } from '../state';
import MarkStatusText from './MarkStatusText.vue';

/** Mark an album or playlist for offline use, or remove the mark (spec: offline). */
const props = defineProps<{ targetType: 'release' | 'playlist'; targetId: string }>();

const { t } = useI18n();
const state = useOfflineState();
const name = computed(() => `${props.targetType}:${props.targetId}`);
const busy = ref(false);
const problem = ref<'needsConnection' | 'failed' | null>(null);

// Only in an installed app, and only with a server that knows offline content.
const shown = computed(
  () => platform().offlineFiles !== null && (state.available || state.offline),
);
const marked = computed(() =>
  state.marked ? state.marked.includes(name.value) : name.value in state.status,
);

async function toggle(): Promise<void> {
  problem.value = null;
  if (state.offline) {
    problem.value = 'needsConnection';
    return;
  }
  busy.value = true;
  const remove = marked.value;
  const request = {
    params: { path: { target_type: props.targetType, target_id: props.targetId } },
  };
  const { api } = getServices();
  const url = '/api/v1/offline/marks/{target_type}/{target_id}';
  const sent = await (remove ? api.DELETE(url, request) : api.PUT(url, request)).catch(() => null);
  busy.value = false;
  if (!sent) problem.value = 'needsConnection';
  else if (!sent.response.ok) problem.value = 'failed';
  else {
    // The stream says it too, a moment later.
    const others = (state.marked ?? []).filter((found) => found !== name.value);
    state.marked = remove ? others : [...others, name.value];
    // At the first mark; a refusal changes nothing else.
    if (!remove)
      void platform()
        .offlineFiles?.askNotifications?.()
        .catch(() => undefined);
  }
}
</script>

<style scoped>
.offline-action {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}

.offline-action__button {
  min-height: var(--touch-target);
}

.offline-action__problem {
  color: var(--color-status-warning);
  font-size: var(--text-sm);
}
</style>
