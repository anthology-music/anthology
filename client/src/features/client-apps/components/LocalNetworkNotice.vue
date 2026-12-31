<template>
  <div class="local-network" role="status" data-testid="local-network">
    <p class="local-network__text">
      <q-icon name="wifi_lock" aria-hidden="true" /> {{ t('localNetwork.why') }}
    </p>
    <p v-if="refused" class="form-error" role="alert" data-testid="local-network-refused">
      <q-icon name="error_outline" aria-hidden="true" /> {{ t('localNetwork.refused') }}
    </p>
    <div class="local-network__buttons">
      <q-btn
        outline
        no-caps
        :loading="busy"
        :label="t('localNetwork.allow')"
        data-testid="local-network-allow"
        @click="allow"
      />
      <q-btn
        v-if="refused"
        flat
        no-caps
        :label="t('localNetwork.settings')"
        data-testid="local-network-settings"
        @click="network.openSettings()"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue';
import { useI18n } from 'vue-i18n';

import { platform } from '@/platform/platform';

/**
 * Says why the app needs the system's permission for the local network, before the system asks
 * (spec: client-apps, Access to the local network). Only where there is such a permission.
 */
const emit = defineEmits<{ allowed: [] }>();
const { t } = useI18n();
const network = platform().server!.localNetwork!;
const refused = ref(false);
const busy = ref(false);

async function allow(): Promise<void> {
  busy.value = true;
  try {
    if (await network.allow()) emit('allowed');
    else refused.value = true;
  } finally {
    busy.value = false;
  }
}

/** Back from the system's settings, where it may have been given. */
async function lookAgain(): Promise<void> {
  // Not `missing()`: before the first choice of a server none is stored.
  if (refused.value && document.visibilityState === 'visible' && (await network.allowed())) {
    emit('allowed');
  }
}
const returned = () => void lookAgain();

onMounted(() => document.addEventListener('visibilitychange', returned));
onBeforeUnmount(() => document.removeEventListener('visibilitychange', returned));
</script>

<style scoped>
.local-network {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.local-network__text {
  margin: 0;
}

.local-network__buttons {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}
</style>
