<template>
  <div class="publisher" data-testid="publisher-panel">
    <p v-if="loadFailed" class="form-error" role="alert">
      <q-icon name="error_outline" aria-hidden="true" />{{ t('publishers.errors.failed') }}
    </p>
    <template v-if="publisher">
      <PublisherEditor
        :publisher="publisher"
        @saved="load"
        @deleted="emit('closed')"
        @closed="emit('closed')"
      />
      <PublisherProfile v-if="publisher.profile_ref" :publisher="publisher" @changed="load" />
      <PublisherCatalogue
        v-if="catalogue"
        :publisher-id="publisher.id"
        :catalogue="catalogue"
        @changed="load"
      />
      <PublisherTest
        :publisher="publisher"
        :test="test"
        :catalogue="catalogue"
        @started="started"
        @settled="load"
      />
      <PublisherActivation
        :publisher="publisher"
        :test="test"
        :catalogue="catalogue"
        @changed="load"
      />
    </template>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue';
import { useI18n } from 'vue-i18n';

import { getServices } from '@/services';

import { readCatalogue, type Catalogue } from '../catalogue';
import type { Publisher, PublisherRow, TestResult } from '../publishers';
import PublisherActivation from './PublisherActivation.vue';
import PublisherCatalogue from './PublisherCatalogue.vue';
import PublisherEditor from './PublisherEditor.vue';
import PublisherProfile from './PublisherProfile.vue';
import PublisherTest from './PublisherTest.vue';

/** One publisher: its settings, the test search and the activation. */
const props = defineProps<{ publisherId: string; row: PublisherRow | null }>();
const emit = defineEmits<{ closed: [] }>();
const { t } = useI18n();
const publisher = ref<Publisher | null>(null);
const test = ref<TestResult | null>(null);
/** Null unless the publisher's adapter reads a catalogue. */
const catalogue = ref<Catalogue | null>(null);
const loadFailed = ref(false);
let latest = 0;

async function load(): Promise<void> {
  const call = ++latest;
  const params = { params: { path: { publisher_id: props.publisherId } } };
  const api = getServices().api;
  const [read, last, adapters] = await Promise.all([
    api.GET('/api/v1/publishers/{publisher_id}', params),
    api.GET('/api/v1/publishers/{publisher_id}/test', params),
    api.GET('/api/v1/publishers/adapters'),
  ]).catch(() => [undefined, undefined, undefined]);
  const type = read?.data?.adapter_type;
  const file = adapters?.data?.some((entry) => entry.type === type && entry.reads_catalogue)
    ? await readCatalogue(props.publisherId).catch(() => null)
    : null;
  // An older answer must not overwrite a newer one.
  if (call !== latest) return;
  loadFailed.value = !read?.data;
  if (!read?.data) return;
  publisher.value = read.data;
  test.value = last?.data ?? null;
  catalogue.value = file;
}

function started(result: TestResult): void {
  latest += 1;
  test.value = result;
}

onMounted(load);
// The row changes with the publisher and at the start and end of a test search.
watch(
  () => props.row,
  (row, before) => {
    if (row && before) void load();
  },
);
</script>

<style scoped>
.publisher {
  margin-top: var(--space-4);
}
</style>
