<template>
  <q-dialog :model-value="true" @update:model-value="emit('closed')">
    <q-card class="import" data-testid="catalogue-dialog">
      <q-card-section>
        <h3 class="settings-section__title">{{ t('publishers.catalogue.dialog.title') }}</h3>
        <p v-if="preview" class="mono text-muted import__name">{{ preview.file_name }}</p>

        <template v-if="preview">
          <div class="import__choices">
            <q-select
              v-if="preview.sheets.length"
              :model-value="preview.sheet"
              :options="preview.sheets"
              dense
              outlined
              :label="t('publishers.catalogue.dialog.sheet')"
              data-testid="catalogue-sheet"
              @update:model-value="chooseSheet"
            />
            <q-select
              :model-value="preview.heading_row"
              :options="headingRows"
              emit-value
              map-options
              dense
              outlined
              :label="t('publishers.catalogue.dialog.headingRow')"
              data-testid="catalogue-heading"
              @update:model-value="chooseHeading"
            />
          </div>
          <p v-if="!preview.heading_row" role="status" data-testid="catalogue-no-heading">
            <q-icon name="info" aria-hidden="true" />
            {{ t('publishers.catalogue.dialog.noHeading') }}
          </p>

          <fieldset class="import__fields" :disabled="!preview.heading_row">
            <legend class="text-muted">{{ t('publishers.catalogue.dialog.columns') }}</legend>
            <q-select
              v-for="field in CATALOGUE_FIELDS"
              :key="field"
              :model-value="columns[field] ?? null"
              :options="columnOptions"
              emit-value
              map-options
              dense
              outlined
              clearable
              :disable="!preview.heading_row"
              :label="label(field)"
              :data-testid="`catalogue-column-${field}`"
              @update:model-value="(value) => assign(field, value)"
            />
          </fieldset>

          <div
            class="import__preview"
            tabindex="0"
            role="region"
            :aria-label="t('publishers.catalogue.dialog.preview')"
          >
            <table data-testid="catalogue-preview">
              <thead>
                <tr>
                  <th scope="col">{{ t('publishers.catalogue.dialog.row') }}</th>
                  <th v-for="(assigned, index) in headers" :key="index" scope="col">
                    <span class="mono">{{ columnName(index) }}</span>
                    <span v-if="assigned" class="import__assigned">{{ assigned }}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="(cells, index) in preview.rows"
                  :key="index"
                  :class="{
                    'import__heading-row': index + 1 === preview.heading_row,
                    'text-muted': index + 1 < (preview.heading_row ?? 0),
                  }"
                >
                  <th scope="row" class="mono">{{ index + 1 }}</th>
                  <td v-for="(cell, column) in cells" :key="column">{{ cell }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </template>

        <p v-if="error" class="form-error" role="alert" data-testid="catalogue-dialog-error">
          <q-icon name="error_outline" aria-hidden="true" />{{ error }}
        </p>
      </q-card-section>
      <q-card-actions align="right">
        <p v-if="preview && columns.title === undefined" class="text-muted import__missing">
          {{ t('publishers.catalogue.dialog.titleNeeded') }}
        </p>
        <q-btn flat no-caps :label="t('publishers.editor.cancel')" @click="emit('closed')" />
        <q-btn
          unelevated
          no-caps
          color="primary"
          :label="t('publishers.catalogue.dialog.start')"
          :disable="!ready"
          :loading="starting"
          data-testid="catalogue-start"
          @click="start"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue';
import { useI18n } from 'vue-i18n';

import {
  CATALOGUE_FIELDS,
  columnName,
  FIELD_LABELS,
  importCatalogue,
  previewCatalogue,
  useCatalogueReasons,
  type CatalogueField,
  type CataloguePreview,
} from '../catalogue';

/** Which columns of an uploaded file are which field; the preview follows the choices. All
 * cells are shown as text. */
const props = defineProps<{ publisherId: string; upload: string }>();
const emit = defineEmits<{ started: []; closed: [] }>();
const { t } = useI18n();
const { refusal } = useCatalogueReasons();

const preview = ref<CataloguePreview | null>(null);
const columns = ref<Partial<Record<CatalogueField, number>>>({});
const error = ref<string | null>(null);
const loading = ref(false);
const starting = ref(false);
let latest = 0;

const label = (field: CatalogueField) => t(`publishers.fields.${FIELD_LABELS[field]}`);
const ready = computed(
  () => !loading.value && !!preview.value?.heading_row && columns.value.title !== undefined,
);

const headingRows = computed(() =>
  (preview.value?.rows ?? []).map((cells, index) => ({
    value: index + 1,
    label: t('publishers.catalogue.dialog.rowOption', {
      n: index + 1,
      cells: cells.filter(Boolean).slice(0, 4).join(', '),
    }),
  })),
);

/** The columns, named by their letter and the cell of the heading row. */
const columnOptions = computed(() => {
  const rows = preview.value?.rows ?? [];
  const headings = rows[(preview.value?.heading_row ?? 0) - 1] ?? [];
  return headings.map((heading, index) => ({
    value: index,
    label: heading ? `${columnName(index)} – ${heading}` : columnName(index),
  }));
});

/** The assigned fields of each column, above the preview. */
const headers = computed(() =>
  (preview.value?.rows[0] ?? []).map((_cell, index) =>
    CATALOGUE_FIELDS.filter((field) => columns.value[field] === index)
      .map(label)
      .join(', '),
  ),
);

async function load(choice: { sheet?: string | null; headingRow?: number }): Promise<void> {
  const call = ++latest;
  error.value = null;
  loading.value = true;
  const answer = await previewCatalogue(props.publisherId, props.upload, choice).catch(() => null);
  // An older answer must not overwrite a newer one.
  if (call !== latest) return;
  loading.value = false;
  if (!answer?.data) {
    error.value = refusal(answer?.error);
    return;
  }
  preview.value = answer.data;
  columns.value = { ...answer.data.columns };
}

function chooseSheet(sheet: string): void {
  void load({ sheet });
}

function chooseHeading(headingRow: number): void {
  void load({ sheet: preview.value?.sheet ?? null, headingRow });
}

function assign(field: CatalogueField, column: number | null): void {
  const next = { ...columns.value };
  if (column === null) delete next[field];
  else next[field] = column;
  columns.value = next;
}

async function start(): Promise<void> {
  const shown = preview.value;
  if (!shown?.heading_row || !ready.value) return;
  error.value = null;
  starting.value = true;
  try {
    const { data, error: failed } = await importCatalogue(props.publisherId, {
      upload: props.upload,
      sheet: shown.sheet,
      heading_row: shown.heading_row,
      columns: columns.value as Record<string, number>,
    });
    if (data) emit('started');
    else error.value = refusal(failed);
  } catch {
    error.value = t('publishers.errors.failed');
  } finally {
    starting.value = false;
  }
}

onMounted(() => load({}));
</script>

<style scoped>
.import {
  width: min(960px, 100vw);
  max-width: 100vw;
}

.import__name {
  overflow-wrap: anywhere;
}

.import__choices,
.import__fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: var(--space-3);
  margin-bottom: var(--space-3);
}

.import__fields {
  padding: 0;
  border: 0;
}

.import__preview {
  max-height: 40vh;
  overflow: auto;
}

.import__preview table {
  border-collapse: collapse;
}

.import__preview th,
.import__preview td {
  max-width: 24ch;
  padding: var(--space-1) var(--space-2);
  overflow: hidden;
  text-align: left;
  text-overflow: ellipsis;
  white-space: nowrap;
  border-bottom: 1px solid var(--color-border);
}

.import__assigned {
  display: block;
  color: var(--color-accent-strong);
}

.import__heading-row {
  font-weight: var(--weight-medium);
  background: var(--color-surface-raised);
}

.import__missing {
  margin: 0 auto 0 var(--space-2);
}
</style>
