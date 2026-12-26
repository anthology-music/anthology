<template>
  <div v-if="versions.notice" class="version-notice" role="status" data-testid="version-notice">
    <q-icon
      :name="versions.notice === 'app' ? 'system_update' : 'warning'"
      class="version-notice__icon"
      aria-hidden="true"
    />
    <div class="version-notice__text">
      <span>
        {{
          t(`versions.${versions.notice}Older`, { app: CLIENT_VERSION, server: versions.server })
        }}
        <a
          v-if="versions.notice === 'server'"
          :href="RELEASES"
          target="_blank"
          rel="noopener"
          data-testid="version-releases"
        >
          {{ t('versions.releases') }}
        </a>
      </span>
      <UpdateControls v-if="versions.notice === 'app'">
        <q-btn
          v-if="!updates.busy"
          flat
          no-caps
          :label="t('update.later')"
          data-testid="update-later"
          @click="versions.postpone()"
        />
      </UpdateControls>
    </div>
    <q-btn
      v-if="versions.notice === 'server'"
      flat
      round
      size="sm"
      icon="close"
      :aria-label="t('versions.dismiss')"
      data-testid="version-dismiss"
      @click="versions.dismiss()"
    />
  </div>
</template>

<script setup lang="ts">
import { useI18n } from 'vue-i18n';

import { CLIENT_VERSION } from '@/version';

import { useUpdateStore } from '../updateStore';
import { useVersionStore } from '../versionStore';
import UpdateControls from './UpdateControls.vue';

/** The one notice about different versions (spec: client-apps, Versions of app and server). */
const RELEASES = 'https://github.com/anthology-music/anthology/releases';
const { t } = useI18n();
const versions = useVersionStore();
const updates = useUpdateStore();
</script>

<style scoped>
.version-notice {
  display: flex;
  align-items: flex-start;
  gap: var(--space-2);
  padding: var(--space-1) var(--space-3);
}

.version-notice__icon {
  margin-top: 2px;
  color: var(--color-status-warning);
}

.version-notice__text {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: var(--space-2);
}
</style>
