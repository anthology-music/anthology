<template>
  <section
    class="import"
    aria-labelledby="publisher-import-title"
    data-testid="publisher-import-form"
  >
    <h3 id="publisher-import-title" class="import__title">
      {{ t('publishers.profile.importTitle') }}
    </h3>
    <p class="text-muted">{{ t('publishers.profile.importHint') }}</p>
    <label class="import__file">
      <span>{{ t('publishers.profile.file') }}</span>
      <input
        type="file"
        accept=".json,application/json,text/plain"
        :disabled="busy"
        data-testid="publisher-import-file"
        @change="fromFile"
      />
    </label>
    <form class="import__address" novalidate @submit.prevent="fromAddress">
      <q-input
        v-model="address"
        dense
        outlined
        type="url"
        autocomplete="off"
        maxlength="2048"
        class="import__url"
        :label="t('publishers.profile.address')"
        data-testid="publisher-import-url"
      />
      <q-btn
        type="submit"
        outline
        no-caps
        :label="t('publishers.profile.read')"
        :loading="busy"
        :disable="!address.trim()"
        data-testid="publisher-import-read"
      />
    </form>
    <p v-if="problem" class="form-error" role="alert" data-testid="publisher-import-error">
      <q-icon name="error_outline" aria-hidden="true" />{{ problem }}
    </p>
    <q-btn flat no-caps :label="t('publishers.editor.cancel')" @click="emit('closed')" />
  </section>
</template>

<script setup lang="ts">
import { ref } from 'vue';
import { useI18n } from 'vue-i18n';

import { getServices } from '@/services';

import { detailOf, MAX_PROFILE_BYTES, useRefusals, type ProfileRead } from '../profiles';

/** Reading a publisher profile from a file or an address (spec: publishers, Publisher
 * profiles); it only fills the form of a new publisher. */
const emit = defineEmits<{ read: [profile: ProfileRead]; closed: [] }>();
const { t } = useI18n();
const { refusalText } = useRefusals();
const address = ref('');
const busy = ref(false);
const problem = ref<string | null>(null);

async function read(body: { document: string } | { url: string }): Promise<void> {
  busy.value = true;
  problem.value = null;
  try {
    const { data, error } = await getServices().api.POST('/api/v1/publishers/profiles/read', {
      body,
    });
    if (data) emit('read', data);
    else problem.value = refusalText(detailOf(error));
  } catch {
    problem.value = t('publishers.errors.failed');
  } finally {
    busy.value = false;
  }
}

async function fromFile(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  if (!file) return;
  // The same file can be chosen again after a correction.
  input.value = '';
  if (file.size > MAX_PROFILE_BYTES) problem.value = refusalText('too_large');
  else await read({ document: await file.text() });
}

async function fromAddress(): Promise<void> {
  if (address.value.trim()) await read({ url: address.value.trim() });
}
</script>

<style scoped>
.import {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--space-3);
  margin-top: var(--space-4);
}

.import__title {
  margin: 0;
  font-size: var(--text-md);
  font-weight: var(--weight-medium);
}

.import p {
  margin: 0;
  max-width: 70ch;
}

.import__file {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: var(--space-1);
  min-height: 44px;
}

.import__address {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  width: 100%;
}

.import__url {
  flex: 1;
  min-width: 260px;
}
</style>
