<template>
  <ProgressBar :value="percent(item?.progress ?? 0)" :label="label" />
</template>

<script setup lang="ts">
import { computed, watch } from 'vue';

import ProgressBar from '@/features/jobs/components/ProgressBar.vue';
import { percent, type JobItemRow } from '@/features/jobs/jobs';
import { useSubscription } from '@/sync/useSubscription';

/** The progress of fetching one package: a job with one item. */
const props = defineProps<{ jobId: string; label: string }>();
const emit = defineEmits<{ settled: [] }>();
// Remounted per job (keyed by the parent), so the parameters stay fixed.
const subscription = useSubscription('job.items', { job_id: props.jobId }, [0, 1]);
const item = computed(() => subscription.value.rows.get(0) as unknown as JobItemRow | undefined);
// How it ended is for the server to say: a failed item leaves the job "done".
watch(
  () => item.value?.status,
  (status) => {
    if (status && status !== 'queued' && status !== 'running') emit('settled');
  },
  { immediate: true },
);
</script>
