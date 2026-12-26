<template>
  <section class="settings-section" aria-labelledby="apps-title">
    <h2 id="apps-title" class="settings-section__title">{{ t('apps.title') }}</h2>
    <p data-testid="update-state">
      {{ t(`update.state.${state}`, { app: CLIENT_VERSION, server: versions.server }) }}
    </p>
    <!-- Also after "Later": whoever comes here may want the update now. -->
    <UpdateControls v-if="state === 'newer'" />
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { useI18n } from 'vue-i18n';

import { CLIENT_VERSION } from '@/version';

import { useVersionStore } from '../versionStore';
import UpdateControls from './UpdateControls.vue';

/** The section "Apps" in an installed app: its own update state, no packages. */
const { t } = useI18n();
const versions = useVersionStore();
const state = computed(() => {
  if (!versions.server) return 'unknown';
  if (versions.older === 'app') return 'newer';
  return versions.older === 'server' ? 'serverOlder' : 'current';
});
</script>
