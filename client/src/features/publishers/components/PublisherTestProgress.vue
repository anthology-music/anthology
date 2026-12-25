<template>
  <div class="progress-line" data-testid="publisher-test-progress">
    <ProgressBar :value="percent(item?.progress ?? 0)" :label="t('publishers.test.progress')" />
    <span v-if="item?.status === 'paused'" class="text-muted">
      {{ t('publishers.test.paused') }}
    </span>
    <span v-else-if="item?.message === 'waiting'" class="text-muted">
      {{ t('publishers.test.waiting') }}
    </span>
  </div>
</template>

<script setup lang="ts">
import { computed, watch } from 'vue';
import { useI18n } from 'vue-i18n';

import ProgressBar from '@/features/jobs/components/ProgressBar.vue';
import { percent, type JobItemRow } from '@/features/jobs/jobs';
import { useSubscription } from '@/sync/useSubscription';

/** The progress of the running test search's job. */
const props = defineProps<{ jobId: string }>();
const emit = defineEmits<{ settled: [] }>();
const { t } = useI18n();
// Remounted per job (keyed by the parent), so the parameters stay fixed.
const subscription = useSubscription('job.items', { job_id: props.jobId }, [0, 1]);
const item = computed(() => subscription.value.rows.get(0) as unknown as JobItemRow | undefined);
// The result is stored when the job ends; a job cancelled or failed also ends the test.
watch(
  () => item.value?.status,
  (status) => {
    if (status === 'done' || status === 'failed' || status === 'cancelled') emit('settled');
  },
  { immediate: true },
);
</script>

<style scoped>
.progress-line {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  margin-bottom: var(--space-3);
}
</style>
