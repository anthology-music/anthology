<template>
  <LocalNetworkNotice v-if="missing" class="local-network-watch" @allowed="missing = false" />
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue';

import { platform } from '@/platform/platform';
import { useSyncStore } from '@/sync/store';

import LocalNetworkNotice from './LocalNetworkNotice.vue';

/**
 * The permission may be withdrawn, or first needed when the user comes home: the app asks for
 * it whenever the live connection is lost and when it returns to the foreground.
 */
const sync = useSyncStore();
const network = platform().server?.localNetwork;
const missing = ref(false);

async function look(): Promise<void> {
  if (!network) return;
  missing.value = sync.connection !== 'live' && (await network.missing().catch(() => false));
}

const returned = () => {
  if (document.visibilityState === 'visible') void look();
};

watch(
  () => sync.connection,
  () => void look(),
  { immediate: true },
);
onMounted(() => document.addEventListener('visibilitychange', returned));
onBeforeUnmount(() => document.removeEventListener('visibilitychange', returned));
</script>

<style scoped>
.local-network-watch {
  padding: var(--space-2) var(--space-3);
  color: var(--color-status-warning);
}
</style>
