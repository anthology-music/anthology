<template>
  <section
    class="profile"
    aria-labelledby="publisher-profile-title"
    data-testid="publisher-profile"
  >
    <h3 id="publisher-profile-title" class="profile__title">
      {{ t('publishers.profile.title') }}
    </h3>
    <p data-testid="publisher-profile-ref">
      {{ t('publishers.profile.reference', profileVersion(publisher.profile_ref ?? '')) }}
    </p>
    <p v-if="publisher.profile_url" class="mono text-muted profile__url">
      {{ publisher.profile_url }}
    </p>
    <div class="profile__actions">
      <q-btn
        v-if="publisher.profile_url"
        outline
        no-caps
        icon="refresh"
        :label="t('publishers.profile.look')"
        :loading="busy"
        data-testid="publisher-profile-look"
        @click="compare(null)"
      />
      <label class="profile__file">
        <span>{{ t('publishers.profile.open') }}</span>
        <input
          type="file"
          accept=".json,application/json,text/plain"
          :disabled="busy"
          data-testid="publisher-profile-file"
          @change="fromFile"
        />
      </label>
      <q-btn
        flat
        no-caps
        color="negative"
        :label="t('publishers.profile.remove')"
        data-testid="publisher-profile-remove"
        @click="confirming = true"
      />
    </div>
    <p v-if="problem" class="form-error" role="alert" data-testid="publisher-profile-error">
      <q-icon name="error_outline" aria-hidden="true" />{{ problem }}
    </p>
    <p v-if="applied" role="status" data-testid="publisher-profile-applied">
      <q-icon name="check_circle" aria-hidden="true" />{{ t('publishers.profile.applied') }}
    </p>

    <PublisherUpdateDialog
      v-if="comparison"
      :key="comparison.token"
      :publisher="publisher"
      :comparison="comparison"
      :comparing="busy"
      @again="compare(comparison.document)"
      @applied="done"
      @closed="comparison = null"
    />

    <q-dialog v-model="confirming">
      <q-card class="profile__dialog">
        <q-card-section>
          <h3 class="settings-section__title">{{ t('publishers.profile.removeTitle') }}</h3>
          <p>{{ t('publishers.profile.removeText') }}</p>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat no-caps :label="t('publishers.editor.cancel')" @click="confirming = false" />
          <q-btn
            unelevated
            no-caps
            color="negative"
            :label="t('publishers.profile.remove')"
            data-testid="publisher-profile-remove-confirm"
            @click="remove"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </section>
</template>

<script setup lang="ts">
import { ref } from 'vue';
import { useI18n } from 'vue-i18n';

import { getServices } from '@/services';

import {
  detailOf,
  MAX_PROFILE_BYTES,
  profileVersion,
  useRefusals,
  type ProfileComparison,
} from '../profiles';
import type { Publisher } from '../publishers';
import PublisherUpdateDialog from './PublisherUpdateDialog.vue';

/** The profile a publisher comes from: newer versions and removing it (spec: publishers,
 * Profile updates). */
const props = defineProps<{ publisher: Publisher }>();
const emit = defineEmits<{ changed: [] }>();
const { t } = useI18n();
const { refusalText } = useRefusals();
const busy = ref(false);
const problem = ref<string | null>(null);
const applied = ref(false);
const comparison = ref<ProfileComparison | null>(null);
const confirming = ref(false);

/** Without a document, the server reads the publisher's address. */
async function compare(document: string | null): Promise<void> {
  busy.value = true;
  problem.value = null;
  applied.value = false;
  try {
    const { data, error } = await getServices().api.POST(
      '/api/v1/publishers/{publisher_id}/profile/compare',
      { params: { path: { publisher_id: props.publisher.id } }, body: { document } },
    );
    comparison.value = data ?? null;
    if (!data) problem.value = refusalText(detailOf(error));
  } catch {
    comparison.value = null;
    problem.value = t('publishers.errors.failed');
  } finally {
    busy.value = false;
  }
}

async function fromFile(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement;
  const file = input.files?.[0];
  if (!file) return;
  input.value = '';
  if (file.size > MAX_PROFILE_BYTES) problem.value = refusalText('too_large');
  else await compare(await file.text());
}

function done(): void {
  comparison.value = null;
  applied.value = true;
  emit('changed');
}

async function remove(): Promise<void> {
  confirming.value = false;
  problem.value = null;
  applied.value = false;
  try {
    const { data, error } = await getServices().api.DELETE(
      '/api/v1/publishers/{publisher_id}/profile',
      { params: { path: { publisher_id: props.publisher.id } } },
    );
    if (!data) problem.value = refusalText(detailOf(error));
    emit('changed');
  } catch {
    problem.value = t('publishers.errors.failed');
  }
}
</script>

<style scoped>
.profile {
  margin-top: var(--space-6);
}

.profile__title {
  margin: 0 0 var(--space-2);
  font-size: var(--text-md);
  font-weight: var(--weight-medium);
}

.profile__url {
  overflow-wrap: anywhere;
}

.profile__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-3);
}

.profile__file {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: var(--space-1);
  min-height: 44px;
}

.profile__dialog {
  width: min(520px, 100vw);
}
</style>
