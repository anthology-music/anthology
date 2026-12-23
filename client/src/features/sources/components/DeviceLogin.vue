<template>
  <div class="device-login" :data-testid="`device-login-${service}`">
    <template v-if="login?.state === 'pending'">
      <p>{{ t('sources.device.open') }}</p>
      <a
        class="device-login__link"
        :href="login.verification_url ?? undefined"
        target="_blank"
        rel="noopener noreferrer"
        :data-testid="`device-link-${service}`"
        >{{ login.verification_url }}</a
      >
      <p v-if="login.user_code" :data-testid="`device-code-${service}`">
        {{ t('sources.device.code') }}
        <span class="mono device-login__code">{{ login.user_code }}</span>
        <q-btn flat dense no-caps :label="t('sources.device.copy')" @click="copy" />
      </p>
      <p class="text-muted" role="status">
        {{ t('sources.device.waiting') }}
        <span v-if="remaining" class="mono" aria-live="off">{{ remaining }}</span>
      </p>
      <p v-if="cancelFailed" role="alert" :data-testid="`device-cancel-failed-${service}`">
        {{ t('sources.device.cancelFailed') }}
      </p>
      <q-btn
        flat
        no-caps
        :label="t('sources.device.cancel')"
        :data-testid="`device-cancel-${service}`"
        @click="cancel"
      />
    </template>
    <template v-else>
      <p v-if="refusal" role="alert" :data-testid="`device-refused-${service}`">
        {{ t(`sources.settings.${refusal}`) }}
      </p>
      <p v-else-if="outcome" role="status" :data-testid="`device-outcome-${service}`">
        {{ withoutEffect ? t('sources.device.noEffect') : t(`sources.device.outcomes.${outcome}`) }}
        <span v-if="login?.message" class="text-muted">{{ login.message }}</span>
      </p>
      <q-btn
        v-if="!loggedIn && (outcome !== 'done' || withoutEffect)"
        unelevated
        no-caps
        color="primary"
        :loading="starting"
        :label="outcome ? t('sources.device.again') : t('sources.device.start')"
        :data-testid="`device-start-${service}`"
        @click="start"
      />
    </template>
  </div>
</template>

<script setup lang="ts">
import type { Schemas } from '@anthology/api-types';
import { copyToClipboard } from 'quasar';
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';

import { getServices } from '@/services';

/** The login of a source service that a person confirms on the provider's page (spec: sources,
 * Device login). The state is only requested while a login is pending and this is shown. */
const props = defineProps<{ service: string; loggedIn: boolean; logoutPending: boolean }>();
/** A login was asked for; `refused`: the service or the server did not start it. */
const emit = defineEmits<{ start: []; refused: [] }>();

const PATH = '/api/v1/sources/services/{service_id}/login/device';
const MIN_INTERVAL_S = 2;
// The service is checked when the login is done; after this it evidently had no effect.
const EFFECT_MS = 10_000;

const { t } = useI18n();
const login = ref<Schemas['DeviceLoginOut'] | null>(null);
const starting = ref(false);
const cancelFailed = ref(false);
/** Why the last start was refused. */
const refused = ref<'busy' | 'other' | null>(null);
const withoutEffect = ref(false);
let effect: ReturnType<typeof setTimeout> | undefined;
const now = ref(Date.now());
let poll: ReturnType<typeof setTimeout> | undefined;
let clock: ReturnType<typeof setInterval> | undefined;
let closed = false;

const params = () => ({ params: { path: { service_id: props.service } } });

const outcome = computed(() => {
  const state = login.value?.state;
  return state && state !== 'none' && state !== 'pending' ? state : null;
});

// An outstanding logout is the reason a start fails, until the server has got it through.
const refusal = computed(() => {
  if (refused.value === 'busy') return 'busy';
  return refused.value && props.logoutPending ? 'oldSession' : null;
});

/** "4:05" until the login expires. */
const remaining = computed(() => {
  if (!login.value?.expires_at) return '';
  const seconds = Math.max(0, Math.round((Date.parse(login.value.expires_at) - now.value) / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
});

function stop(): void {
  clearTimeout(poll);
  clearInterval(clock);
  clock = undefined;
}

function show(next: Schemas['DeviceLoginOut']): void {
  if (closed) return;
  login.value = next;
  clearTimeout(poll);
  clearTimeout(effect);
  withoutEffect.value = false;
  if (next.state === 'done') effect = setTimeout(() => (withoutEffect.value = true), EFFECT_MS);
  if (next.state !== 'pending') return stop();
  now.value = Date.now();
  clock ??= setInterval(() => (now.value = Date.now()), 1000);
  schedule();
}

function schedule(): void {
  const seconds = Math.max(login.value?.interval ?? 0, MIN_INTERVAL_S);
  poll = setTimeout(() => void refresh(), seconds * 1000);
}

async function refresh(): Promise<void> {
  const { data } = await getServices()
    .api.GET(PATH, params())
    .catch(() => ({ data: undefined }));
  if (closed || login.value?.state !== 'pending') return;
  if (data) return show(data);
  // A service that does not answer is asked again, but not beyond the login's time.
  const expiresAt = login.value.expires_at;
  if (expiresAt && Date.parse(expiresAt) <= Date.now()) show({ state: 'expired' });
  else schedule();
}

async function start(): Promise<void> {
  emit('start');
  starting.value = true;
  refused.value = null;
  cancelFailed.value = false;
  const { data, response } = await getServices()
    .api.POST(PATH, params())
    .catch(() => ({ data: undefined, response: undefined }));
  starting.value = false;
  if (data) return show(data);
  refused.value = response?.status === 409 ? 'busy' : 'other';
  show({ state: 'failed' });
  emit('refused');
}

async function cancel(): Promise<void> {
  const pending = login.value;
  cancelFailed.value = false;
  show({ state: 'none' });
  const { response } = await getServices()
    .api.DELETE(PATH, params())
    .catch(() => ({ response: undefined }));
  if (!response?.ok && pending) {
    cancelFailed.value = true;
    show(pending);
  }
}

const copy = () => copyToClipboard(login.value?.user_code ?? '').catch(() => undefined);

// A login that was started before (here or by another admin) is shown again.
onMounted(async () => {
  const { data } = await getServices()
    .api.GET(PATH, params())
    .catch(() => ({ data: undefined }));
  if (data?.state === 'pending' && !login.value) show(data);
});

// The outcome of an earlier login says nothing once the service is logged out.
watch(
  () => props.loggedIn,
  (loggedIn) => {
    if (!loggedIn && outcome.value) login.value = null;
  },
);

onBeforeUnmount(() => {
  closed = true;
  stop();
  clearTimeout(effect);
});
</script>

<style scoped>
.device-login {
  margin-top: var(--space-2);
}

.device-login__link {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  overflow-wrap: anywhere;
}

.device-login__code {
  font-weight: var(--weight-medium);
}
</style>
