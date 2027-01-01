<template>
  <section class="settings-section" aria-labelledby="offline-settings-title">
    <h2 id="offline-settings-title" class="settings-section__title">
      {{ t('offline.settings.title') }}
    </h2>
    <form v-if="!state.offline" class="offline-settings__form" @submit.prevent="save">
      <label class="offline-settings__field">
        <span>{{ t('offline.settings.quality') }}</span>
        <select v-model="quality" :disabled="!settings" data-testid="offline-quality">
          <option value="">{{ t('offline.settings.likeStreaming') }}</option>
          <option v-for="option in BITRATES" :key="option" :value="option">
            {{ t(`playback.settings.bitrates.${option}`) }}
          </option>
        </select>
      </label>
      <label class="offline-settings__field">
        <span>{{ t('offline.settings.limit') }}</span>
        <input
          v-model="limit"
          type="number"
          min="0"
          step="0.1"
          inputmode="decimal"
          :disabled="!settings"
          aria-describedby="offline-limit-hint"
          data-testid="offline-limit"
        />
      </label>
      <p id="offline-limit-hint" class="text-muted">{{ t('offline.settings.limitHint') }}</p>
      <q-btn
        type="submit"
        outline
        no-caps
        :label="t('offline.settings.save')"
        :disable="!settings"
        class="offline-settings__button"
        data-testid="offline-save"
      />
    </form>
    <p v-if="message" role="status" data-testid="offline-settings-message">
      <q-icon :name="message === 'saved' ? 'check_circle' : 'error'" aria-hidden="true" />
      {{ t(`offline.settings.${message}`) }}
    </p>
    <p v-if="storage" data-testid="offline-used">
      {{ t('offline.settings.used', { size: size(storage.used) }) }}
      {{ t('offline.settings.free', { size: size(storage.free) }) }}
    </p>
    <p v-if="state.problem" role="status" class="offline-settings__warning">
      <q-icon name="warning" aria-hidden="true" /> {{ t(`offline.problem.${state.problem}`) }}
    </p>
    <div class="offline-settings__buttons">
      <q-btn
        outline
        no-caps
        icon="sync"
        :label="t('offline.sync')"
        :loading="state.syncing"
        :disable="state.offline"
        class="offline-settings__button"
        data-testid="offline-sync"
        @click="offline.syncNow(true)"
      />
      <q-btn
        outline
        no-caps
        icon="delete"
        :label="t('offline.settings.removeAll')"
        class="offline-settings__button"
        data-testid="offline-remove-all"
        @click="ask('removeAll')"
      />
      <q-btn
        outline
        no-caps
        icon="group_remove"
        :label="t('offline.settings.removeOthers')"
        class="offline-settings__button"
        data-testid="offline-remove-others"
        @click="ask('removeOthers')"
      />
    </div>
    <q-dialog :model-value="asked !== null" @update:model-value="asked = null">
      <q-card data-testid="offline-confirm">
        <q-card-section>{{ asked ? t(`offline.settings.${asked}Confirm`) : '' }}</q-card-section>
        <q-card-actions align="right">
          <q-btn v-close-popup flat no-caps :label="t('offline.settings.cancel')" />
          <q-btn
            unelevated
            no-caps
            color="negative"
            :label="t('offline.settings.confirm')"
            data-testid="offline-confirm-remove"
            @click="remove"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </section>
</template>

<script setup lang="ts">
import type { Schemas } from '@anthology/api-types';
import { onMounted, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';

import { formatSize } from '@/features/library/numbers';
import { getServices } from '@/services';

import { useOffline } from '../controller';
import { useOfflineState } from '../state';

/** Offline content of this computer (spec: offline, Overview of offline content). */
type DeviceSettings = Schemas['DeviceSettingsData'];
type Bitrate = DeviceSettings['audio_bitrate'];

const BITRATES: Bitrate[] = ['original', '320', '256', '192', '128'];
const GB = 1_000_000_000;

const { t, locale } = useI18n();
const state = useOfflineState();
const offline = useOffline();
const settings = ref<DeviceSettings | null>(null);
const quality = ref<Bitrate | ''>('');
const limit = ref<string | number>('');
const storage = ref<{ used: number; free: number } | null>(null);
const message = ref<'saved' | 'failed' | 'removed' | 'needsConnection' | null>(null);
const asked = ref<'removeAll' | 'removeOthers' | null>(null);

const size = (bytes: number) => formatSize(bytes, locale.value);

function show(found: DeviceSettings): void {
  settings.value = found;
  quality.value = found.offline_bitrate ?? '';
  limit.value = found.offline_limit_bytes == null ? '' : found.offline_limit_bytes / GB;
}

async function measure(): Promise<void> {
  storage.value = await offline.storage().catch(() => null);
}

async function save(): Promise<void> {
  if (!settings.value) return;
  const { api } = getServices();
  // The other settings of this device may have changed meanwhile: read them again.
  const current = await api.GET('/api/v1/me/device-settings').catch(() => null);
  const gigabytes = limit.value === '' ? null : Number(limit.value);
  const sent = current?.data
    ? await api
        .PUT('/api/v1/me/device-settings', {
          body: {
            ...current.data,
            offline_bitrate: quality.value || null,
            offline_limit_bytes: gigabytes === null ? null : Math.round(gigabytes * GB),
          },
        })
        .catch(() => null)
    : null;
  if (!sent?.data) {
    message.value = 'failed';
    return;
  }
  show(sent.data);
  message.value = 'saved';
  state.settingsChanged();
}

function ask(what: 'removeAll' | 'removeOthers'): void {
  // Ending marks is something only the server can do.
  if (what === 'removeAll' && state.offline) message.value = 'needsConnection';
  else asked.value = what;
}

async function remove(): Promise<void> {
  const what = asked.value;
  asked.value = null;
  let done = true;
  if (what === 'removeAll') done = await offline.removeAll();
  else await offline.removeOthers().catch(() => (done = false));
  message.value = done ? 'removed' : 'failed';
  await measure();
}

watch(() => state.revision, measure);

onMounted(async () => {
  void measure();
  if (state.offline) return;
  const { data } = await getServices().api.GET('/api/v1/me/device-settings');
  if (data) show(data);
});
</script>

<style scoped>
.offline-settings__form,
.offline-settings__buttons {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-3);
}

.offline-settings__field {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  min-height: var(--touch-target);
}

.offline-settings__field select,
.offline-settings__field input {
  min-height: var(--touch-target);
  padding: 0 var(--space-3);
  background: var(--color-surface);
  color: var(--color-text);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-sm);
  font: inherit;
}

.offline-settings__field input {
  width: 8rem;
  font-family: var(--font-mono);
}

/* A line of its own, so that the button stands below it. */
#offline-limit-hint {
  flex-basis: 100%;
  margin: 0;
}

.offline-settings__button {
  min-height: var(--touch-target);
}

.offline-settings__warning {
  color: var(--color-status-warning);
}
</style>
