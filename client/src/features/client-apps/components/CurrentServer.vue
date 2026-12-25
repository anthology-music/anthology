<template>
  <div v-if="url" class="current-server">
    <span class="text-muted">
      {{ t('server.current') }} <span class="mono" data-testid="current-server">{{ url }}</span>
    </span>
    <q-btn
      flat
      no-caps
      :label="t('server.change')"
      :to="{ name: 'server' }"
      data-testid="current-server-change"
    />
  </div>
</template>

<script setup lang="ts">
import { useI18n } from 'vue-i18n';

import { platform } from '@/platform/platform';

/** Before signing in: which server this is, and the way to another one. */
const { t } = useI18n();
// Nothing in a client that was loaded from its server.
const url = platform().server?.current()?.url;
</script>

<style scoped>
.current-server {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  font-size: var(--text-sm);
}
</style>
