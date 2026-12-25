<template>
  <section
    class="catalogue"
    aria-labelledby="publisher-catalogue-title"
    data-testid="publisher-catalogue"
  >
    <h3 id="publisher-catalogue-title" class="catalogue__title">
      {{ t('publishers.catalogue.title') }}
    </h3>
    <p class="text-muted catalogue__hint">{{ t('publishers.catalogue.hint') }}</p>

    <p v-if="!catalogue.imported_at" class="text-muted" data-testid="catalogue-empty">
      {{ t('publishers.catalogue.none') }}
    </p>
    <dl v-else class="catalogue__facts" data-testid="catalogue-facts">
      <dt class="text-muted">{{ t('publishers.catalogue.file') }}</dt>
      <dd class="mono">{{ catalogue.file_name }}</dd>
      <dt class="text-muted">{{ t('publishers.catalogue.products') }}</dt>
      <dd class="mono">{{ n(catalogue.products) }}</dd>
      <dt class="text-muted">{{ t('publishers.catalogue.importedAt') }}</dt>
      <dd>{{ formatDate(catalogue.imported_at, locale) }}</dd>
    </dl>

    <div v-if="catalogue.report" data-testid="catalogue-report">
      <p>{{ t('publishers.catalogue.report.rows', { n: n(catalogue.report.rows) }) }}</p>
      <p v-for="left in leftOut" :key="left.reason" :data-testid="`catalogue-${left.reason}`">
        <q-icon name="warning" aria-hidden="true" />
        {{
          t(`publishers.catalogue.report.${left.reason}`, {
            n: n(left.count),
            rows: left.rows,
          })
        }}
      </p>
    </div>

    <p v-if="catalogue.code" class="form-error" role="alert" data-testid="catalogue-failed">
      <q-icon name="error_outline" aria-hidden="true" />
      {{ t('publishers.catalogue.failed', { reason: reason(catalogue.code, catalogue.limit) }) }}
    </p>

    <template v-if="catalogue.job_id">
      <p role="status" data-testid="catalogue-running">
        <q-icon name="sync" aria-hidden="true" />
        {{ t('publishers.catalogue.running') }}
      </p>
      <PublisherJobProgress
        :key="catalogue.job_id"
        :job-id="catalogue.job_id"
        :label="t('publishers.catalogue.progress')"
        @settled="emit('changed')"
      />
    </template>

    <input
      ref="input"
      type="file"
      accept=".csv,.xlsx,text/csv"
      class="catalogue__input"
      tabindex="-1"
      aria-hidden="true"
      data-testid="catalogue-file"
      @change="upload"
    />
    <q-btn
      outline
      no-caps
      icon="upload_file"
      :label="t('publishers.catalogue.import')"
      :disable="!!catalogue.job_id"
      :loading="uploading"
      class="catalogue__button"
      data-testid="catalogue-import"
      @click="input?.click()"
    />
    <p v-if="error" class="form-error" role="alert" data-testid="catalogue-refused">
      <q-icon name="error_outline" aria-hidden="true" />{{ error }}
    </p>

    <CatalogueImportDialog
      v-if="uploaded"
      :publisher-id="publisherId"
      :upload="uploaded"
      @started="started"
      @closed="uploaded = null"
    />
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';
import { useI18n } from 'vue-i18n';

import { uploadCatalogue, useCatalogueReasons, type Catalogue } from '../catalogue';
import { formatDate } from '../publishers';
import CatalogueImportDialog from './CatalogueImportDialog.vue';
import PublisherJobProgress from './PublisherJobProgress.vue';

/** The imported file of a publisher with a catalogue (spec: publishers, Catalogue import). */
const props = defineProps<{ publisherId: string; catalogue: Catalogue }>();
const emit = defineEmits<{ changed: [] }>();
const { t, n, locale } = useI18n();
const { reason, refusal } = useCatalogueReasons();

const input = ref<HTMLInputElement | null>(null);
const uploading = ref(false);
const uploaded = ref<string | null>(null);
const error = ref<string | null>(null);

/** The rows not taken over, per reason; the server names the first row numbers. */
const leftOut = computed(() =>
  (['no_title', 'duplicate'] as const).flatMap((name) => {
    const left = props.catalogue.report?.[name];
    if (!left?.count) return [];
    const rows = left.rows.join(', ') + (left.count > left.rows.length ? ', …' : '');
    return [{ reason: name, count: left.count, rows }];
  }),
);

async function upload(): Promise<void> {
  const file = input.value?.files?.[0];
  if (!file) return;
  error.value = null;
  uploading.value = true;
  try {
    const { data, error: failed } = await uploadCatalogue(props.publisherId, file);
    if (data) uploaded.value = data.upload;
    else error.value = refusal(failed);
  } catch {
    error.value = t('publishers.errors.failed');
  } finally {
    uploading.value = false;
    // The same file can be chosen again after it was corrected.
    if (input.value) input.value.value = '';
  }
}

function started(): void {
  uploaded.value = null;
  emit('changed');
}
</script>

<style scoped>
.catalogue {
  margin-top: var(--space-6);
}

.catalogue__title {
  margin: 0 0 var(--space-2);
  font-size: var(--text-md);
  font-weight: var(--weight-medium);
}

.catalogue__hint {
  margin: 0 0 var(--space-3);
  max-width: 70ch;
}

.catalogue__facts {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 0 var(--space-3);
}

.catalogue__facts dd {
  margin: 0;
  overflow-wrap: anywhere;
}

.catalogue__input {
  display: none;
}

.catalogue__button {
  min-height: 44px;
}
</style>
