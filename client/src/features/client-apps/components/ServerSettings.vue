<template>
  <section class="settings-section" aria-labelledby="server-title">
    <h2 id="server-title" class="settings-section__title">{{ t('server.current') }}</h2>
    <p class="mono" data-testid="server-url">{{ server?.url }}</p>
    <p :class="encrypted ? '' : 'server-settings__open'" data-testid="server-encryption">
      <q-icon :name="encrypted ? 'lock' : 'lock_open'" aria-hidden="true" />
      {{ t(encrypted ? 'server.encrypted' : 'server.notEncrypted') }}
    </p>
    <SignInNotKept />
    <q-btn
      outline
      no-caps
      :label="t('server.change')"
      data-testid="server-change"
      @click="open = true"
    />
    <!-- A dialog keeps the view, and with it the music, until the new address is confirmed. -->
    <q-dialog v-model="open" persistent>
      <q-card class="server-settings__dialog">
        <q-card-section>
          <h3 class="server-settings__title">{{ t('server.change') }}</h3>
          <ServerForm @done="open = false" />
        </q-card-section>
      </q-card>
    </q-dialog>
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';
import { useI18n } from 'vue-i18n';

import { platform } from '@/platform/platform';

import ServerForm from './ServerForm.vue';
import SignInNotKept from './SignInNotKept.vue';

const { t } = useI18n();
const open = ref(false);
const server = computed(() => (open.value, platform().server?.current()));
const encrypted = computed(() => server.value?.url.startsWith('https://') ?? false);
</script>

<style scoped>
.server-settings__open {
  color: var(--color-status-warning);
}

.server-settings__dialog {
  width: min(480px, 100vw);
}

.server-settings__title {
  margin: 0 0 var(--space-3);
  font-size: var(--text-lg);
}
</style>
