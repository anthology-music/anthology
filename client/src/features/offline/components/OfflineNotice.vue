<template>
  <div class="offline-notice" role="status" data-testid="offline-notice">
    <q-icon name="cloud_off" aria-hidden="true" />
    <span class="offline-notice__text">{{ t('offline.notice') }}</span>
    <router-link :to="{ name: 'offline' }" class="offline-notice__link">
      {{ t('offline.show') }}
    </router-link>
  </div>
</template>

<script setup lang="ts">
import { useI18n } from 'vue-i18n';

/** Without a connection to the server (spec: offline, Using the app without a connection). */
const { t } = useI18n();
</script>

<style scoped>
.offline-notice {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-1) var(--space-4);
  background: var(--color-surface-raised);
  border-bottom: 1px solid var(--color-border);
  color: var(--color-status-warning);
}

.offline-notice__text {
  flex: 1;
  color: var(--color-text);
}

.offline-notice__link {
  display: inline-flex;
  align-items: center;
  min-height: var(--touch-target);
  color: var(--color-accent-strong);
}
</style>
