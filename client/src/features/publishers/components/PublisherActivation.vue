<template>
  <section
    class="activation"
    aria-labelledby="publisher-activation-title"
    data-testid="publisher-activation"
  >
    <h3 id="publisher-activation-title" class="activation__title">
      {{ t('publishers.activation.title') }}
    </h3>
    <p data-testid="publisher-activation-state">
      <q-icon :name="publisherIcons[publisher.status]" aria-hidden="true" />
      {{ t(`publishers.status.${publisher.status}`) }}
      <span v-if="!catalogue && publisher.terms_confirmed_at" class="text-muted">
        ·
        {{
          t('publishers.activation.confirmed', {
            date: formatDate(publisher.terms_confirmed_at, locale),
          })
        }}
      </span>
    </p>

    <q-btn
      v-if="publisher.active"
      outline
      no-caps
      :label="t('publishers.activation.deactivate')"
      :loading="busy"
      data-testid="publisher-deactivate"
      @click="deactivate"
    />
    <template v-else>
      <p v-if="reader" class="activation__model" data-testid="publisher-activation-model">
        <q-icon name="info" aria-hidden="true" />
        {{ t('publishers.model.activation', { model: reader.name, host: reader.host }) }}
      </p>
      <q-checkbox
        v-if="needsTerms"
        v-model="confirmed"
        :label="
          reader
            ? t('publishers.model.terms', { model: reader.name, host: reader.host })
            : t('publishers.activation.terms')
        "
        class="activation__terms"
        data-testid="publisher-terms"
      />
      <p v-if="why" class="text-muted" data-testid="publisher-obstacle">
        {{ t(`publishers.activation.obstacles.${why}`) }}
      </p>
      <q-btn
        unelevated
        no-caps
        color="primary"
        :label="t('publishers.activation.activate')"
        :disable="!!why || (needsTerms && !confirmed)"
        :loading="busy"
        data-testid="publisher-activate"
        @click="activate"
      />
    </template>
    <p v-if="error" class="form-error" role="alert">
      <q-icon name="error_outline" aria-hidden="true" />{{ error }}
    </p>
  </section>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';

import { getServices } from '@/services';

import {
  formatDate,
  obstacle,
  publisherIcons,
  type Publisher,
  type TestResult,
} from '../publishers';
import type { Catalogue } from '../catalogue';
import { useLanguageModel } from '../languageModel';

/** Activating after a test search and, for a queried website, the confirmation of its terms
 * of use. */
const props = defineProps<{
  publisher: Publisher;
  test: TestResult | null;
  /** The imported file of a publisher with a catalogue, else null. */
  catalogue: Catalogue | null;
}>();
const emit = defineEmits<{ changed: [] }>();
const i18n = useI18n();
const { t, locale } = i18n;
const confirmed = ref(false);
const busy = ref(false);
const error = ref<string | null>(null);
const { model, needsModel, missing } = useLanguageModel();
/** The model that gets the text of this publisher's pages, else null. */
const reader = computed(() => (needsModel(props.publisher.adapter_type) ? model.value : null));
const why = computed(() =>
  obstacle(props.publisher, props.test, props.catalogue, missing(props.publisher.adapter_type)),
);
const needsTerms = computed(() => !props.catalogue && !props.publisher.terms_confirmed_at);

// Another website has other terms, another adapter may use them otherwise: the check mark
// does not carry over.
watch(
  () => [props.publisher.website, props.publisher.adapter_type].join(' '),
  () => (confirmed.value = false),
);

async function send(action: 'activate' | 'deactivate'): Promise<void> {
  error.value = null;
  busy.value = true;
  const params = { path: { publisher_id: props.publisher.id } };
  const api = getServices().api;
  try {
    const {
      data,
      error: failed,
      response,
    } = action === 'activate'
      ? await api.POST('/api/v1/publishers/{publisher_id}/activate', {
          params,
          body: { terms_confirmed: confirmed.value },
        })
      : await api.POST('/api/v1/publishers/{publisher_id}/deactivate', { params });
    if (!data) {
      const code = (failed as { detail?: unknown } | undefined)?.detail;
      const key = `publishers.activation.refused.${String(code)}`;
      error.value =
        response.status === 409 && i18n.te(key) ? t(key) : t('publishers.errors.failed');
    }
    emit('changed');
  } catch {
    error.value = t('publishers.errors.failed');
  } finally {
    busy.value = false;
  }
}

const activate = () => send('activate');
const deactivate = () => send('deactivate');
</script>

<style scoped>
.activation {
  margin-top: var(--space-6);
}

.activation__title {
  margin: 0 0 var(--space-2);
  font-size: var(--text-md);
  font-weight: var(--weight-medium);
}

.activation__model {
  max-width: 70ch;
}

.activation__terms {
  display: flex;
  min-height: 44px;
  margin-bottom: var(--space-2);
}
</style>
