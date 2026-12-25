<template>
  <q-dialog :model-value="true" @update:model-value="(value) => !value && emit('closed')">
    <q-card class="update" data-testid="publisher-update">
      <q-card-section>
        <h3 class="settings-section__title">
          {{ t('publishers.profile.update.title', { name: publisher.name }) }}
        </h3>
        <p>
          {{
            t('publishers.profile.update.versions', {
              current: comparison.current_version,
              version: comparison.version,
            })
          }}
        </p>
        <p v-if="!comparison.changes.length" data-testid="publisher-update-nothing">
          {{ t('publishers.profile.update.nothing') }}
        </p>
        <fieldset
          v-for="change in comparison.changes"
          :key="change.field"
          class="update__change"
          :data-testid="`publisher-change-${change.field}`"
        >
          <legend class="update__field">{{ label(change.field) }}</legend>
          <p v-if="change.conflict" class="update__conflict">
            <q-icon name="warning" aria-hidden="true" />
            {{ t('publishers.profile.update.conflict') }}
          </p>
          <label v-for="option in OPTIONS" :key="option.side" class="update__option">
            <input
              v-model="choices[change.field]"
              type="radio"
              :name="`change-${change.field}`"
              :value="option.take"
              :data-testid="`publisher-${option.side}-${change.field}`"
            />
            <span>
              <span class="text-muted">{{ t(`publishers.profile.update.${option.side}`) }}</span>
              <span
                v-for="(line, index) in lines(change.field, change[option.side])"
                :key="index"
                class="mono update__value"
              >
                {{ line }}
              </span>
            </span>
          </label>
        </fieldset>
        <p v-if="needsTest" role="status" data-testid="publisher-update-needs-test">
          <q-icon name="info" aria-hidden="true" />
          {{ t('publishers.profile.update.needsTest') }}
          <span v-if="newOrigin">{{ t('publishers.profile.update.needsTerms') }}</span>
        </p>
        <p v-if="stale" class="form-error" role="alert" data-testid="publisher-update-stale">
          <q-icon name="error_outline" aria-hidden="true" />
          {{ t('publishers.profile.errors.changed') }}
        </p>
        <p v-else-if="problem" class="form-error" role="alert" data-testid="publisher-update-error">
          <q-icon name="error_outline" aria-hidden="true" />{{ problem }}
        </p>
      </q-card-section>
      <q-card-actions align="right">
        <q-btn flat no-caps :label="t('publishers.editor.cancel')" @click="emit('closed')" />
        <q-btn
          v-if="stale"
          unelevated
          no-caps
          color="primary"
          :label="t('publishers.profile.update.again')"
          :loading="comparing"
          data-testid="publisher-update-again"
          @click="emit('again')"
        />
        <q-btn
          v-else
          unelevated
          no-caps
          color="primary"
          :label="t('publishers.profile.update.apply')"
          :loading="applying"
          data-testid="publisher-update-apply"
          @click="apply"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup lang="ts">
import { computed, reactive, ref } from 'vue';
import { useI18n } from 'vue-i18n';

import { getServices } from '@/services';

import { useFieldNames } from '../fields';
import { detailOf, useRefusals, type ProfileComparison } from '../profiles';
import type { Publisher } from '../publishers';

/** What a newer version of the profile changes, with a choice per value. */
const props = defineProps<{
  publisher: Publisher;
  comparison: ProfileComparison;
  comparing: boolean;
}>();
const emit = defineEmits<{ applied: []; again: []; closed: [] }>();
const OPTIONS = [
  { side: 'current', take: false },
  { side: 'new', take: true },
] as const;

const { t } = useI18n();
const { fieldName, adapterLabel } = useFieldNames();
const { refusalText } = useRefusals();
const choices = reactive<Record<string, boolean>>(
  Object.fromEntries(props.comparison.changes.map((change) => [change.field, change.take])),
);
const applying = ref(false);
const stale = ref(false);
const problem = ref<string | null>(null);

const OPTION = 'adapter_config.';

function label(field: string): string {
  if (field === 'adapter') return t('publishers.fields.adapter_type');
  return fieldName(field.startsWith(OPTION) ? field.slice(OPTION.length) : field);
}

type AdapterChoice = { adapter_type: string; adapter_config: Record<string, string | number> };

/** A value as lines of plain text; a profile's values are never markup. */
function lines(field: string, value: unknown): string[] {
  if (value === null || value === undefined) return [t('publishers.profile.update.notSet')];
  if (field === 'adapter') {
    const choice = value as AdapterChoice;
    return [
      adapterLabel(choice.adapter_type),
      ...Object.entries(choice.adapter_config).map(
        ([name, option]) => `${fieldName(name)}: ${option}`,
      ),
    ];
  }
  return [typeof value === 'string' ? value : JSON.stringify(value)];
}

const taken = computed(() =>
  props.comparison.changes.filter((change) => choices[change.field]).map((change) => change.field),
);
const needsTest = computed(() =>
  taken.value.some(
    (field) => field === 'website' || field === 'adapter' || field.startsWith(OPTION),
  ),
);

function origin(url: unknown): string | null {
  try {
    return new URL(String(url)).origin;
  } catch {
    return null;
  }
}

const newOrigin = computed(() => {
  const website = props.comparison.changes.find((change) => change.field === 'website');
  return !!website && !!choices.website && origin(website.new) !== origin(props.publisher.website);
});

async function apply(): Promise<void> {
  applying.value = true;
  problem.value = null;
  try {
    const { data, error } = await getServices().api.POST(
      '/api/v1/publishers/{publisher_id}/profile/update',
      {
        params: { path: { publisher_id: props.publisher.id } },
        body: {
          document: props.comparison.document,
          token: props.comparison.token,
          take: taken.value,
        },
      },
    );
    if (data) emit('applied');
    else if (detailOf(error) === 'changed') stale.value = true;
    else problem.value = refusalText(detailOf(error));
  } catch {
    problem.value = t('publishers.errors.failed');
  } finally {
    applying.value = false;
  }
}
</script>

<style scoped>
.update {
  width: min(640px, 100vw);
}

.update__change {
  margin: 0 0 var(--space-3);
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
}

.update__field {
  font-weight: var(--weight-medium);
}

.update__conflict {
  margin: 0 0 var(--space-2);
}

.update__option {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  min-height: 44px;
  cursor: pointer;
}

.update__value {
  display: block;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
</style>
