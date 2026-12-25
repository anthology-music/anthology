<template>
  <form class="editor" novalidate data-testid="publisher-editor" @submit.prevent="save">
    <h3 class="editor__title">
      {{ publisher ? t('publishers.editor.edit', { name: publisher.name }) : t('publishers.add') }}
    </h3>
    <q-input
      v-model="form.name"
      dense
      outlined
      maxlength="255"
      :label="t('publishers.fields.name')"
      v-bind="errorProps('name')"
      data-testid="publisher-name"
    />
    <q-input
      v-model="form.country"
      dense
      outlined
      maxlength="64"
      :label="t('publishers.fields.country')"
      v-bind="errorProps('country')"
      data-testid="publisher-country"
    />
    <q-input
      v-model="form.website"
      dense
      outlined
      type="url"
      :label="t('publishers.fields.website')"
      :disable="unavailable"
      v-bind="errorProps('website')"
      data-testid="publisher-website"
    />
    <q-input
      v-model="form.rate"
      dense
      outlined
      type="number"
      min="1"
      max="60"
      :label="t('publishers.fields.rate_limit_per_min')"
      v-bind="errorProps('rate_limit_per_min')"
      data-testid="publisher-rate"
    />
    <q-select
      v-model="form.adapterType"
      :options="adapterOptions"
      emit-value
      map-options
      dense
      outlined
      :label="t('publishers.fields.adapter_type')"
      v-bind="errorProps('adapter_type')"
      data-testid="publisher-adapter"
    />
    <p v-if="unavailable" class="text-muted editor__wide">
      {{ t('publishers.editor.unavailable') }}
    </p>
    <q-input
      v-for="field in fields"
      :key="`${form.adapterType}-${field.name}`"
      :model-value="form.config[field.name] ?? ''"
      dense
      outlined
      autocomplete="off"
      spellcheck="false"
      :type="field.kind === 'integer' ? 'number' : 'text'"
      :class="{ editor__wide: field.kind === 'url_template' }"
      :label="fieldLabel(field)"
      :hint="fieldHint(field)"
      :placeholder="field.default === null ? '' : String(field.default)"
      v-bind="errorProps(field.name)"
      :data-testid="`publisher-config-${field.name}`"
      @update:model-value="(value) => (form.config[field.name] = String(value ?? ''))"
    />
    <p v-if="failed" class="form-error editor__wide" role="alert">
      <q-icon name="error_outline" aria-hidden="true" />{{ t('publishers.errors.failed') }}
    </p>
    <p v-if="savedNotice" class="editor__wide" role="status" data-testid="publisher-saved">
      <q-icon name="check_circle" aria-hidden="true" />
      {{ t('publishers.editor.saved') }}
    </p>
    <div class="editor__actions">
      <q-btn
        type="submit"
        unelevated
        no-caps
        color="primary"
        :label="t('publishers.editor.save')"
        :loading="saving"
        data-testid="publisher-save"
      />
      <q-btn flat no-caps :label="t('publishers.editor.close')" @click="emit('closed')" />
      <q-space />
      <q-btn
        v-if="publisher"
        flat
        no-caps
        color="negative"
        icon="delete"
        :label="t('publishers.editor.delete')"
        data-testid="publisher-delete"
        @click="confirming = true"
      />
    </div>

    <q-dialog v-model="confirming">
      <q-card class="editor__dialog">
        <q-card-section>
          <h3 class="settings-section__title">
            {{ t('publishers.editor.deleteTitle', { name: publisher?.name }) }}
          </h3>
          <p>{{ t('publishers.editor.deleteText') }}</p>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat no-caps :label="t('publishers.editor.cancel')" @click="confirming = false" />
          <q-btn
            unelevated
            no-caps
            color="negative"
            :label="t('publishers.editor.delete')"
            data-testid="publisher-delete-confirm"
            @click="remove"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </form>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';

import { getServices } from '@/services';

import type { Adapter, ConfigField, Publisher } from '../publishers';

const props = defineProps<{ publisher?: Publisher }>();
const emit = defineEmits<{ saved: [id: string]; deleted: []; closed: [] }>();
const i18n = useI18n();
const { t } = i18n;

const adapters = ref<Adapter[] | null>(null);
const form = reactive<{
  name: string;
  country: string;
  website: string;
  rate: string | number | null;
  adapterType: string;
  config: Record<string, string>;
}>({ name: '', country: '', website: '', rate: '6', adapterType: '', config: {} });
const errors = reactive<Record<string, string>>({});
const saving = ref(false);
const failed = ref(false);
const savedNotice = ref(false);
const confirming = ref(false);

function fill(publisher: Publisher): void {
  form.name = publisher.name;
  form.country = publisher.country ?? '';
  form.website = publisher.website;
  form.rate = publisher.rate_limit_per_min;
  form.adapterType = publisher.adapter_type;
  form.config = Object.fromEntries(
    Object.entries(publisher.adapter_config).map(([key, value]) => [key, String(value)]),
  );
}

if (props.publisher) fill(props.publisher);
// Another admin or this one saved: take the stored values, but keep what is being typed
// when only the test search or the status changed.
watch(
  () => props.publisher,
  (now, before) => {
    if (now && JSON.stringify(stored(now)) !== JSON.stringify(before && stored(before))) fill(now);
  },
);

function stored(publisher: Publisher) {
  const { name, country, website, rate_limit_per_min, adapter_type, adapter_config } = publisher;
  return [name, country, website, rate_limit_per_min, adapter_type, adapter_config];
}

const selected = computed(() => adapters.value?.find((entry) => entry.type === form.adapterType));
const fields = computed(() => selected.value?.fields ?? []);
/** The stored adapter is not installed: its configuration cannot be edited. */
const unavailable = computed(
  () => adapters.value !== null && !!form.adapterType && !selected.value,
);

function adapterLabel(type: string): string {
  return i18n.te(`publishers.adapters.${type}`) ? t(`publishers.adapters.${type}`) : type;
}

const adapterOptions = computed(() =>
  (adapters.value ?? []).map((entry) => ({ value: entry.type, label: adapterLabel(entry.type) })),
);

/** Translated for the fields the client knows, else the field's name. */
function fieldName(name: string): string {
  return i18n.te(`publishers.fields.${name}`) ? t(`publishers.fields.${name}`) : name;
}

function fieldLabel(field: ConfigField): string {
  const label = field.name.startsWith('detail_')
    ? t('publishers.fields.detail', { field: fieldName(field.name.slice('detail_'.length)) })
    : fieldName(field.name);
  return field.required ? `${label} *` : label;
}

function fieldHint(field: ConfigField): string {
  if (field.kind === 'url_template') return t('publishers.hints.url_template');
  if (field.name === 'link') return t('publishers.hints.link');
  if (field.name === 'result_link') return t('publishers.hints.result_link');
  return field.kind === 'selector' ? t('publishers.hints.selector') : '';
}

function errorProps(field: string) {
  return errors[field] ? { error: true, errorMessage: errors[field] } : {};
}

function clearErrors(): void {
  for (const key of Object.keys(errors)) delete errors[key];
  failed.value = false;
}

/** Shows the server's answer at the field it names. */
function showError(status: number | undefined, detail: unknown): void {
  if (status === 409 && detail === 'duplicate_name') {
    errors.name = t('publishers.errors.duplicate_name');
    return;
  }
  const invalid = detail as { code?: string; field?: string; reason?: string } | undefined;
  if (invalid?.code === 'invalid_config' && invalid.field) {
    const known = `publishers.errors.reasons.${invalid.reason}`;
    const text = i18n.te(known) ? t(known) : String(invalid.reason);
    const shown = ['name', 'website', 'adapter_type', ...fields.value.map((field) => field.name)];
    if (shown.includes(invalid.field)) errors[invalid.field] = text;
    else failed.value = true;
    return;
  }
  failed.value = true;
}

/** Only the chosen adapter's fields, without the empty ones: a PATCH replaces them all. */
function configuration(): Record<string, string | number> {
  return Object.fromEntries(
    fields.value
      .map((field) => [field, (form.config[field.name] ?? '').trim()] as const)
      .filter(([, value]) => value !== '')
      .map(([field, value]) => [field.name, field.kind === 'integer' ? Number(value) : value]),
  );
}

async function save(): Promise<void> {
  clearErrors();
  savedNotice.value = false;
  const rate = Number(form.rate);
  if (!form.name.trim()) errors.name = t('publishers.errors.reasons.required');
  if (!form.website.trim()) errors.website = t('publishers.errors.reasons.required');
  if (!form.adapterType) errors.adapter_type = t('publishers.errors.reasons.required');
  if (!Number.isInteger(rate) || rate < 1 || rate > 60) {
    errors.rate_limit_per_min = t('publishers.errors.rate');
  }
  if (Object.keys(errors).length) return;

  const general = {
    name: form.name.trim(),
    country: form.country.trim() || null,
    rate_limit_per_min: rate,
  };
  // Website and configuration go together: the search URL belongs to the website.
  const site = {
    website: form.website.trim(),
    adapter_type: form.adapterType,
    adapter_config: configuration(),
  };
  saving.value = true;
  try {
    const api = getServices().api;
    const { data, error, response } = props.publisher
      ? await api.PATCH('/api/v1/publishers/{publisher_id}', {
          params: { path: { publisher_id: props.publisher.id } },
          body: unavailable.value ? general : { ...general, ...site },
        })
      : await api.POST('/api/v1/publishers', { body: { ...general, ...site } });
    if (data) {
      savedNotice.value = !!props.publisher;
      emit('saved', data.id);
    } else {
      showError(response.status, (error as { detail?: unknown } | undefined)?.detail);
    }
  } catch {
    failed.value = true;
  } finally {
    saving.value = false;
  }
}

async function remove(): Promise<void> {
  confirming.value = false;
  clearErrors();
  if (!props.publisher) return;
  const { response } = await getServices()
    .api.DELETE('/api/v1/publishers/{publisher_id}', {
      params: { path: { publisher_id: props.publisher.id } },
    })
    .catch(() => ({ response: undefined }));
  if (response?.ok) emit('deleted');
  else failed.value = true;
}

onMounted(async () => {
  const { data } = await getServices()
    .api.GET('/api/v1/publishers/adapters')
    .catch(() => ({ data: undefined }));
  if (!data) {
    failed.value = true;
    return;
  }
  adapters.value = data;
  // Structured data needs the least configuration.
  form.adapterType ||=
    (data.find((entry) => entry.type === 'structured_data') ?? data[0])?.type ?? '';
});
</script>

<style scoped>
.editor {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: var(--space-3);
  align-items: start;
  margin-top: var(--space-4);
}

.editor__title,
.editor__wide,
.editor__actions {
  grid-column: 1 / -1;
  margin: 0;
}

.editor__title {
  font-size: var(--text-md);
  font-weight: var(--weight-medium);
}

.editor__actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.editor__dialog {
  width: min(520px, 100vw);
}
</style>
