<template>
  <q-form class="server-form" @submit.prevent="submit">
    <p class="text-muted">{{ t('server.hint') }}</p>
    <p v-if="current" class="server-form__warning" role="note">
      <q-icon name="warning" aria-hidden="true" /> {{ t('server.changeWarning') }}
    </p>
    <q-input
      v-model="address"
      :label="t('server.address')"
      autocomplete="url"
      autocapitalize="none"
      spellcheck="false"
      autofocus
      outlined
      data-testid="server-address"
      :disable="busy"
      @update:model-value="reset"
    />
    <p v-if="problem" class="form-error" role="alert" data-testid="server-problem">
      <q-icon name="error_outline" aria-hidden="true" /> {{ t(problem) }}
    </p>
    <template v-if="insecure">
      <p class="server-form__warning" role="alert" data-testid="server-insecure">
        <q-icon name="lock_open" aria-hidden="true" />
        {{ t('server.insecure', { url: insecure.url }) }}
      </p>
      <q-btn
        outline
        no-caps
        :label="t('server.useInsecure')"
        :loading="busy"
        data-testid="server-confirm"
        @click="accept(insecure)"
      />
    </template>
    <div class="server-form__buttons">
      <q-btn
        v-if="!insecure"
        type="submit"
        color="primary"
        text-color="dark"
        unelevated
        no-caps
        :loading="busy"
        :disable="!address.trim()"
        :label="t('server.connect')"
      />
      <q-btn
        v-if="current"
        flat
        no-caps
        :label="t('server.cancel')"
        :disable="busy"
        data-testid="server-cancel"
        @click="cancel"
      />
    </div>
  </q-form>
</template>

<script setup lang="ts">
import { ref } from 'vue';
import { useI18n } from 'vue-i18n';

import { platform } from '@/platform/platform';

import { type ChosenServer, chooseServer } from '../server';

const emit = defineEmits<{ done: [] }>();
const { t } = useI18n();
const control = platform().server!;
const current = control.current();

const address = ref('');
const busy = ref(false);
const problem = ref<string | null>(null);
const insecure = ref<ChosenServer | null>(null);
/** A failed change may have signed out already: leaving then needs a fresh start. */
let interrupted = false;

function reset(): void {
  problem.value = null;
  insecure.value = null;
}

async function submit(): Promise<void> {
  // Enter in the field must not skip the confirmation.
  if (busy.value || insecure.value || !address.value.trim()) return;
  busy.value = true;
  reset();
  try {
    const checked = await control.check(address.value.trim());
    if (checked.outcome !== 'ok' || !checked.url) {
      const outcome = checked.outcome === 'ok' ? 'unreachable' : checked.outcome;
      problem.value = `server.outcomes.${outcome}`;
      return;
    }
    const confirmed = current?.url === checked.url && current.insecureConfirmed;
    const next = { url: checked.url, insecureConfirmed: !checked.encrypted };
    if (!checked.encrypted && !confirmed) {
      insecure.value = next;
      return;
    }
    await accept(next);
  } catch {
    problem.value = 'server.failed';
  } finally {
    busy.value = false;
  }
}

async function accept(next: ChosenServer): Promise<void> {
  busy.value = true;
  problem.value = null;
  try {
    if ((await chooseServer(next)) === 'unchanged') emit('done');
  } catch {
    interrupted = true;
    insecure.value = null;
    // Nothing has changed for a first choice; a change may have stopped halfway.
    problem.value = current ? 'server.changeFailed' : 'server.saveFailed';
  } finally {
    busy.value = false;
  }
}

function cancel(): void {
  if (interrupted) platform().reload();
  else emit('done');
}
</script>

<style scoped>
.server-form {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.server-form__warning {
  color: var(--color-status-warning);
  margin: 0;
}

.server-form__buttons {
  display: flex;
  gap: var(--space-2);
}
</style>
