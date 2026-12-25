<template>
  <section
    v-if="plugins.length"
    class="plugins"
    aria-labelledby="publisher-plugins-title"
    data-testid="publisher-plugins"
  >
    <h3 id="publisher-plugins-title" class="plugins__title">
      {{ t('publishers.plugins.title') }}
    </h3>
    <ul class="item-list">
      <li
        v-for="(plugin, index) in plugins"
        :key="index"
        class="item-list__row"
        data-testid="publisher-plugin"
      >
        <q-icon
          :name="plugin.state === 'loaded' ? 'check_circle' : 'error_outline'"
          size="20px"
          aria-hidden="true"
        />
        <span class="item-list__main">
          <span class="plugins__text">
            {{ plugin.name }}
            <span v-if="plugin.version" class="mono text-muted">{{ plugin.version }}</span>
          </span>
          <span class="text-muted item-list__sub plugins__text">
            {{
              t('publishers.plugins.license', {
                license: plugin.license ?? t('publishers.plugins.noLicense'),
              })
            }}
            <template v-if="plugin.adapters.length">
              · {{ t('publishers.plugins.adapters', { adapters: plugin.adapters.join(', ') }) }}
            </template>
          </span>
        </span>
        <span class="plugins__state">
          <span>{{ t(`publishers.plugins.states.${plugin.state}`) }}</span>
          <span v-if="plugin.reason" class="text-muted item-list__sub">
            {{ t(`publishers.plugins.reasons.${plugin.reason}`) }}
          </span>
        </span>
      </li>
    </ul>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { useI18n } from 'vue-i18n';

import { getServices } from '@/services';

import type { Plugin } from '../profiles';

/** The plugins of the server's plugin folder (spec: publishers, Code plugins). */
const { t } = useI18n();
const plugins = ref<Plugin[]>([]);

onMounted(async () => {
  const { data } = await getServices()
    .api.GET('/api/v1/publishers/plugins')
    .catch(() => ({ data: undefined }));
  plugins.value = data ?? [];
});
</script>

<style scoped>
.plugins {
  margin-top: var(--space-6);
}

.plugins__title {
  margin: 0 0 var(--space-2);
  font-size: var(--text-md);
  font-weight: var(--weight-medium);
}

.plugins__text {
  overflow-wrap: anywhere;
}

.plugins__state {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  text-align: right;
}
</style>
