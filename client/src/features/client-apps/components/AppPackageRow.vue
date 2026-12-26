<template>
  <li class="item-list__row app-package" :data-testid="`app-package-${entry.id}`">
    <div class="item-list__main">
      <span class="app-package__name">{{ name }}</span>
      <span v-if="entry.name" class="text-muted item-list__sub mono app-package__file">
        {{ entry.name }} · {{ formatSize(entry.size ?? 0, locale) }}
      </span>
      <template v-if="entry.state === 'fetching' && entry.job_id">
        <span class="text-muted item-list__sub" role="status">
          <q-icon name="sync" aria-hidden="true" /> {{ t('apps.fetching') }}
        </span>
        <AppFetchProgress
          :key="entry.job_id"
          :job-id="entry.job_id"
          :label="t('apps.progressOf', { name })"
          @settled="emit('settled', entry.job_id)"
        />
      </template>
      <template v-else-if="entry.state === 'failed' || entry.state === 'unavailable'">
        <span class="app-package__problem item-list__sub" role="status">
          <q-icon name="error" aria-hidden="true" />
          {{ t(entry.state === 'failed' ? 'apps.failed' : 'apps.unavailable') }} {{ reason }}
        </span>
        <span v-if="retryAt" class="text-muted item-list__sub">
          {{ t('apps.retryAt', { time: retryAt }) }}
        </span>
        <a
          :href="releasesUrl"
          class="item-list__sub"
          target="_blank"
          rel="noopener noreferrer"
          data-testid="app-package-releases"
        >
          {{ t('apps.releasesInstead') }}
        </a>
      </template>
    </div>
    <q-btn
      v-if="entry.state === 'available'"
      :unelevated="preferred"
      :outline="!preferred"
      :color="preferred ? 'primary' : undefined"
      no-caps
      icon="download"
      :label="t('apps.download')"
      :aria-label="t('apps.downloadPackage', { name })"
      data-testid="app-download"
      @click="emit('download')"
    />
    <q-btn
      v-else-if="entry.can_fetch && entry.state !== 'fetching'"
      outline
      no-caps
      icon="cloud_download"
      :label="t(entry.state === 'failed' ? 'apps.retry' : 'apps.fetch')"
      :aria-label="
        t(entry.state === 'failed' ? 'apps.retryPackage' : 'apps.fetchPackage', { name })
      "
      :loading="busy"
      data-testid="app-fetch"
      @click="emit('fetch')"
    />
  </li>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { useI18n } from 'vue-i18n';

import { formatSize } from '@/features/library/numbers';

import { NAMED_PACKAGES, REASONS, type AppPackage } from '../apps';
import AppFetchProgress from './AppFetchProgress.vue';

const props = defineProps<{
  entry: AppPackage;
  releasesUrl: string;
  preferred?: boolean;
  busy?: boolean;
}>();
const emit = defineEmits<{ fetch: []; download: []; settled: [jobId: string] }>();
const { t, locale } = useI18n();

const name = computed(() =>
  NAMED_PACKAGES.includes(props.entry.id) ? t(`apps.packages.${props.entry.id}`) : props.entry.id,
);
const reason = computed(() => {
  const code = props.entry.reason ?? 'failed';
  return t(`apps.reasons.${REASONS.includes(code) ? code : 'failed'}`);
});
const retryAt = computed(() =>
  props.entry.retry_at
    ? new Date(props.entry.retry_at).toLocaleTimeString(locale.value, {
        hour: '2-digit',
        minute: '2-digit',
      })
    : null,
);
</script>

<style scoped>
.app-package {
  flex-wrap: wrap;
}

.app-package__name {
  font-weight: var(--weight-bold);
}

.app-package__file {
  overflow-wrap: anywhere;
}

.app-package__problem {
  color: var(--color-status-error);
}
</style>
