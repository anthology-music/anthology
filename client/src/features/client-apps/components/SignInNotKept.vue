<template>
  <div v-if="shown" class="sign-in-not-kept" role="status" data-testid="sign-in-not-kept">
    <q-icon name="warning" aria-hidden="true" />
    <span>{{ t('signInNotKept.text') }}</span>
    <q-btn
      v-if="dismissible"
      flat
      round
      size="sm"
      icon="close"
      :aria-label="t('signInNotKept.dismiss')"
      @click="dismissed = true"
    />
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';

import { platform } from '@/platform/platform';

/** Tells that the sign-in ends with the app (spec: client-apps, Safe storage of the sign-in). */
defineProps<{ dismissible?: boolean }>();
const { t } = useI18n();
const kept = platform().signInKept;
const dismissed = ref(false);
watch(kept, () => (dismissed.value = false));
const shown = computed(() => !kept.value && !dismissed.value);
</script>

<style scoped>
.sign-in-not-kept {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-1) var(--space-3);
  color: var(--color-status-warning);
}
</style>
