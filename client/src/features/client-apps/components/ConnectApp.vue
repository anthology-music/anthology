<template>
  <div class="connect-app">
    <p>{{ t('connect.web.text') }}</p>
    <q-btn
      outline
      no-caps
      icon="link"
      :label="t('connect.web.button')"
      :loading="busy"
      data-testid="connect-app"
      @click="connect"
    />
    <p v-if="failed" class="form-error" role="alert" data-testid="connect-failed">
      <q-icon name="error_outline" aria-hidden="true" /> {{ t('connect.web.failed') }}
    </p>
    <div v-if="opened" role="status" data-testid="connect-opened">
      <p>{{ t('connect.web.opened') }}</p>
      <p>{{ t(android ? 'connect.web.nothingAndroid' : 'connect.web.nothing') }}</p>
      <p class="connect-app__address">
        <code data-testid="connect-address">{{ address }}</code>
        <q-btn
          flat
          no-caps
          icon="content_copy"
          :label="t('connect.web.copy')"
          data-testid="connect-copy"
          @click="copy"
        />
        <span v-if="copied !== null">
          {{ t(copied ? 'connect.web.copied' : 'connect.web.copyFailed') }}
        </span>
      </p>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue';
import { useI18n } from 'vue-i18n';

import { webOrigin } from '@/platform/address';
import { detectSystem } from '@/platform/device';

import { copyText } from '../clipboard';
import { openInApp } from '../connect';

/** "Connect app" on the page "Apps" of the web client. */
const { t } = useI18n();
const address = webOrigin();
const android = detectSystem() === 'Android';
const busy = ref(false);
const opened = ref(false);
const failed = ref(false);
const copied = ref<boolean | null>(null);

async function connect(): Promise<void> {
  busy.value = true;
  failed.value = false;
  copied.value = null;
  try {
    await openInApp();
    opened.value = true;
  } catch {
    opened.value = false;
    failed.value = true;
  } finally {
    busy.value = false;
  }
}

async function copy(): Promise<void> {
  copied.value = await copyText(address);
}
</script>

<style scoped>
.connect-app {
  margin-bottom: var(--space-4);
}

.connect-app__address {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}

.connect-app__address code {
  font-family: var(--font-mono);
  overflow-wrap: anywhere;
}
</style>
