<template>
  <div class="unreachable">
    <h1 class="auth-form__title">{{ t('unreachable.title') }}</h1>
    <p>{{ t('unreachable.text') }}</p>
    <LocalNetworkNotice v-if="reason === 'local_network'" @allowed="retry" />
    <p v-else-if="reason" class="form-error" role="alert" data-testid="unreachable-reason">
      <q-icon name="error_outline" aria-hidden="true" /> {{ t(`server.outcomes.${reason}`) }}
    </p>
    <div class="unreachable__buttons">
      <q-btn
        color="primary"
        text-color="dark"
        unelevated
        no-caps
        :loading="busy"
        :label="t('unreachable.retry')"
        data-testid="unreachable-retry"
        @click="retry"
      />
      <q-btn
        v-if="platform().choosesServer"
        flat
        no-caps
        :label="t('server.change')"
        :to="{ name: 'server' }"
        data-testid="unreachable-change"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { useRoute, useRouter } from 'vue-router';

import LocalNetworkNotice from '@/features/client-apps/components/LocalNetworkNotice.vue';
import { type CheckOutcome, platform } from '@/platform/platform';
import { getServices } from '@/services';

import { useAuthStore } from '../store';

/** The server did not answer; the stored sign-in stays (spec: users, Server not reachable). */
const { t } = useI18n();
const auth = useAuthStore();
const route = useRoute();
const router = useRouter();
const busy = ref(false);
/** What the app's own check found out, e.g. an expired certificate. */
const reason = ref<Exclude<CheckOutcome, 'ok' | 'unreachable'> | null>(null);
let left = false;

function target(): string {
  const { redirect } = route.query;
  return typeof redirect === 'string' && redirect.startsWith('/') ? redirect : '/';
}

async function diagnose(): Promise<void> {
  const { server } = platform();
  const url = server?.current()?.url;
  if (!server || !url) return;
  const outcome = (await server.check(url).catch(() => null))?.outcome;
  reason.value = !outcome || outcome === 'ok' || outcome === 'unreachable' ? null : outcome;
}

async function retry(): Promise<void> {
  busy.value = true;
  try {
    // The guard asks the server again and sends us back here if it still does not answer.
    if ((await auth.restore()) !== 'unreachable') await router.replace(target());
    if (!left) await diagnose();
  } finally {
    busy.value = false;
  }
}

// A renewal in the background got an answer: go on.
const unsubscribe = getServices().session.onChange(() => void router.replace(target()));

onMounted(diagnose);
onBeforeUnmount(() => {
  left = true;
  unsubscribe();
});
</script>

<style scoped>
.unreachable__buttons {
  display: flex;
  gap: var(--space-2);
}
</style>
