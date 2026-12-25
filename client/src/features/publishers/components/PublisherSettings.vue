<template>
  <section class="settings-section" aria-labelledby="publishers-title">
    <h2 id="publishers-title" class="settings-section__title">
      {{ t('publishers.title') }}
      <span v-if="subscription.total !== null" class="mono text-muted">
        {{ subscription.total }}
      </span>
    </h2>
    <p class="text-muted publishers__hint">{{ t('publishers.hint') }}</p>
    <p v-if="subscription.total === 0" class="text-muted" data-testid="publishers-empty">
      {{ t('publishers.empty') }}
    </p>
    <div v-else class="publishers__list" :style="{ height: listHeight }">
      <VirtualList :subscription="subscription" :label="t('publishers.title')" :row-height="ROW">
        <template #default="{ row }">
          <button
            type="button"
            class="publishers__row"
            :aria-expanded="selected === row.id"
            :data-testid="`publisher-${publisher(row).name}`"
            @click="toggle(row.id)"
          >
            <q-icon :name="publisherIcons[publisher(row).status]" size="20px" aria-hidden="true" />
            <span class="item-list__main">
              <span class="publishers__name">
                {{ publisher(row).name }}
                <span v-if="publisher(row).country" class="text-muted">
                  · {{ publisher(row).country }}
                </span>
              </span>
              <span
                v-if="publisher(row).website"
                class="mono text-muted item-list__sub publishers__name"
              >
                {{ publisher(row).website }}
              </span>
              <span v-else class="text-muted item-list__sub publishers__name">
                {{ adapterLabel(publisher(row).adapter_type) }}
              </span>
            </span>
            <span class="publishers__state">
              <span data-testid="publisher-status">
                {{ t(`publishers.status.${publisher(row).status}`) }}
              </span>
              <span
                v-if="missing(publisher(row).adapter_type)"
                class="text-muted item-list__sub"
                data-testid="publisher-model-missing"
              >
                {{ t('publishers.model.missing') }}
              </span>
              <span v-else class="text-muted item-list__sub">{{ lastTest(publisher(row)) }}</span>
            </span>
          </button>
        </template>
      </VirtualList>
    </div>

    <q-btn
      v-if="selected !== NEW"
      outline
      no-caps
      icon="add"
      :label="t('publishers.add')"
      class="publishers__add"
      data-testid="publisher-add"
      @click="add"
    />
    <q-btn
      v-if="!importing"
      flat
      no-caps
      icon="file_open"
      :label="t('publishers.profile.import')"
      class="publishers__add"
      data-testid="publisher-import"
      @click="importing = true"
    />

    <PublisherImport v-if="importing" @read="useDraft" @closed="importing = false" />
    <PublisherEditor
      v-if="selected === NEW"
      :key="`${NEW}-${drafts}`"
      v-bind="draft ? { draft } : {}"
      @saved="(id) => (selected = id)"
      @closed="selected = null"
    />
    <PublisherPanel
      v-else-if="selected"
      :key="selected"
      :publisher-id="selected"
      :row="selectedRow"
      @closed="selected = null"
    />

    <PublisherPlugins />
  </section>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';
import { useI18n } from 'vue-i18n';

import VirtualList from '@/components/VirtualList.vue';
import type { Row } from '@/sync/subscription';
import { useSubscription } from '@/sync/useSubscription';

import { useFieldNames } from '../fields';
import { provideLanguageModel } from '../languageModel';
import type { ProfileRead } from '../profiles';
import { publisherIcons, type PublisherRow } from '../publishers';
import PublisherEditor from './PublisherEditor.vue';
import PublisherImport from './PublisherImport.vue';
import PublisherPanel from './PublisherPanel.vue';
import PublisherPlugins from './PublisherPlugins.vue';

/** The publisher registry for admins (spec: publishers, Publisher registry). */
const ROW = 64;
const NEW = 'new';

const { t } = useI18n();
const { adapterLabel } = useFieldNames();
const { missing } = provideLanguageModel();
const subscription = useSubscription('publishers.list', {}, [0, 100]);
const selected = ref<string | null>(null);
const importing = ref(false);
/** The profile that fills the form of the new publisher; `drafts` mounts the form afresh. */
const draft = ref<ProfileRead | null>(null);
const drafts = ref(0);
const publisher = (row: Row) => row as unknown as PublisherRow;
const listHeight = computed(() => `${Math.min(subscription.value.total ?? 3, 6) * ROW + 2}px`);
const selectedRow = computed(() => {
  const row = [...subscription.value.rows.values()].find((entry) => entry.id === selected.value);
  return row ? publisher(row) : null;
});

function toggle(id: string): void {
  selected.value = selected.value === id ? null : id;
}

function add(): void {
  draft.value = null;
  drafts.value += 1;
  selected.value = NEW;
}

function useDraft(profile: ProfileRead): void {
  importing.value = false;
  draft.value = profile;
  drafts.value += 1;
  selected.value = NEW;
}

function lastTest(row: PublisherRow): string {
  if (!row.test_state) return t('publishers.test.never');
  return t('publishers.test.last', { state: t(`publishers.test.states.${row.test_state}`) });
}
</script>

<style scoped>
.publishers__hint {
  margin: 0 0 var(--space-3);
  max-width: 70ch;
}

.publishers__list {
  margin-bottom: var(--space-3);
}

.publishers__row {
  display: flex;
  flex: 1;
  align-items: center;
  gap: var(--space-3);
  min-width: 0;
  height: 100%;
  padding: 0;
  color: inherit;
  font: inherit;
  text-align: left;
  background: none;
  border: 0;
  cursor: pointer;
}

.publishers__name {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.publishers__state {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
}

.publishers__add {
  min-height: 44px;
  margin-right: var(--space-2);
}
</style>
