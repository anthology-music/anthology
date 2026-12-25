<template>
  <section class="test" aria-labelledby="publisher-test-title" data-testid="publisher-test">
    <h3 id="publisher-test-title" class="test__title">{{ t('publishers.test.title') }}</h3>
    <p class="text-muted test__hint">
      {{ t(catalogue ? 'publishers.test.catalogueHint' : 'publishers.test.hint') }}
    </p>
    <p v-if="modelMissing" role="status" data-testid="publisher-test-no-model">
      <q-icon name="info" aria-hidden="true" />{{ t('publishers.model.missing') }}
    </p>
    <p v-if="noFile" role="status" data-testid="publisher-test-no-file">
      <q-icon name="info" aria-hidden="true" />{{ t('publishers.catalogue.noFile') }}
    </p>
    <form class="test__form" @submit.prevent="start">
      <q-input
        v-model="query.title"
        dense
        outlined
        maxlength="500"
        :label="t('publishers.test.work')"
        data-testid="publisher-test-query"
      />
      <q-input
        v-model="query.person"
        dense
        outlined
        maxlength="500"
        :label="t('publishers.test.person')"
        data-testid="publisher-test-person"
      />
      <q-btn
        type="submit"
        unelevated
        no-caps
        color="primary"
        icon="travel_explore"
        :label="t('publishers.test.start')"
        :disable="!query.title.trim() || running || noFile || publisher.status === 'unavailable'"
        :loading="starting"
        data-testid="publisher-test-start"
      />
    </form>
    <p v-if="error" class="form-error" role="alert">
      <q-icon name="error_outline" aria-hidden="true" />{{ error }}
    </p>

    <template v-if="test">
      <p class="test__state" role="status" data-testid="publisher-test-state">
        <q-icon :name="ICONS[test.state]" aria-hidden="true" />
        <span>{{ t(`publishers.test.states.${test.state}`) }}</span>
        <span v-if="test.code">{{ reason(test.code, test.detail) }}</span>
        <span class="text-muted">
          {{ test.person ? `${test.title} · ${test.person}` : test.title }} ·
          {{ formatDate(test.started_at, locale) }}
        </span>
      </p>
      <p v-if="outdated" class="text-muted" data-testid="publisher-test-outdated">
        {{ t('publishers.test.outdated') }}
      </p>
      <PublisherJobProgress
        v-if="running && test.job_id"
        :key="test.job_id"
        :job-id="test.job_id"
        :label="t('publishers.test.progress')"
        data-testid="publisher-test-progress"
        @settled="emit('settled')"
      />

      <ul v-if="test.hits.length" class="item-list test__hits">
        <li
          v-for="(hit, index) in test.hits"
          :key="index"
          class="item-list__row test__hit"
          data-testid="publisher-hit"
        >
          <p class="test__hit-title">
            {{ hit.title ?? t('publishers.hit.untitled') }}
            <a
              v-if="webLink(hit.link)"
              :href="webLink(hit.link)!"
              target="_blank"
              rel="noopener noreferrer"
              class="test__link"
            >
              {{ t('publishers.hit.link') }}
            </a>
          </p>
          <p v-if="hit.from_model" class="test__model">
            <span class="badge" data-testid="publisher-hit-model">
              {{ t('publishers.model.tag') }}
            </span>
          </p>
          <dl class="test__facts">
            <template v-for="fact in facts(hit)" :key="fact.name">
              <dt class="text-muted">{{ t(`publishers.fields.${fact.name}`) }}</dt>
              <dd :title="fact.excerpt">{{ fact.value }}</dd>
            </template>
          </dl>
        </li>
      </ul>

      <details v-if="test.requests.length" class="test__requests">
        <summary>{{ t('publishers.requests.title', { n: test.requests.length }) }}</summary>
        <ul class="item-list">
          <li
            v-for="(request, index) in test.requests"
            :key="index"
            class="item-list__row"
            data-testid="publisher-request"
          >
            <span class="item-list__main">
              <span class="mono test__url">{{ request.url }}</span>
              <span class="text-muted item-list__sub">{{ describe(request) }}</span>
            </span>
            <span class="mono">{{ request.status ?? '–' }}</span>
          </li>
        </ul>
      </details>
    </template>
  </section>
</template>

<script setup lang="ts">
import type { Schemas } from '@anthology/api-types';
import { computed, reactive, ref } from 'vue';
import { useI18n } from 'vue-i18n';

import { getServices } from '@/services';

import {
  EXCERPT_KEYS,
  formatDate,
  playingTime,
  webLink,
  type Publisher,
  type TestResult,
} from '../publishers';
import type { Catalogue } from '../catalogue';
import { useLanguageModel } from '../languageModel';
import PublisherJobProgress from './PublisherJobProgress.vue';

/** The test search of a publisher (spec: publishers, Test search). */
const props = defineProps<{
  publisher: Publisher;
  test: TestResult | null;
  /** The imported file of a publisher with a catalogue, else null. */
  catalogue: Catalogue | null;
}>();
const emit = defineEmits<{ started: [result: TestResult]; settled: [] }>();
const i18n = useI18n();
const { t, locale } = i18n;

const ICONS: Record<TestResult['state'], string> = {
  running: 'sync',
  ok: 'check_circle',
  nothing_found: 'search_off',
  failed: 'error',
};

const { missing } = useLanguageModel();
const modelMissing = computed(() => missing(props.publisher.adapter_type));
const query = reactive({ title: props.test?.title ?? '', person: props.test?.person ?? '' });
const starting = ref(false);
const error = ref<string | null>(null);
const noFile = computed(() => !!props.catalogue && !props.catalogue.imported_at);
const running = computed(() => props.test?.state === 'running');
const outdated = computed(
  () => !!props.test && props.test.config_version !== props.publisher.config_version,
);

function reason(code: string, detail: string | null): string {
  const key = `publishers.test.codes.${code}`;
  const text = i18n.te(key) ? t(key) : code;
  return detail ? `${text} (${detail})` : text;
}

function facts(hit: Schemas['HitOut']) {
  return (
    [
      ['composer', hit.composers.join(', ')],
      ['arranger', hit.arrangers.join(', ')],
      ['original', hit.original_title],
      ['instrumentation', hit.instrumentation],
      ['grade', hit.grade],
      ['duration', hit.duration_sec === null ? null : playingTime(hit.duration_sec)],
      ['order_number', hit.order_number],
      ['ismn', hit.ismn],
      ['iswc', hit.iswc],
    ] as const
  )
    .filter(([, value]) => !!value)
    .map(([name, value]) => ({
      name,
      value,
      // The text on the page the value was read from.
      excerpt: hit.excerpts[EXCERPT_KEYS[name] ?? name],
    }));
}

function describe(request: Schemas['RequestOut']): string {
  const word = (key: string, value: string) =>
    i18n.te(`publishers.requests.${key}.${value}`)
      ? t(`publishers.requests.${key}.${value}`)
      : value;
  return [
    word('outcomes', request.outcome),
    request.reason ? word('reasons', request.reason) : null,
    request.robots ? t(`publishers.requests.robots.${request.robots}`) : null,
    request.cached ? t('publishers.requests.cached') : null,
  ]
    .filter(Boolean)
    .join(' · ');
}

function refusal(status: number | undefined, detail: unknown): string {
  if (status === 409 && detail === 'adapter_unavailable') {
    return t('publishers.activation.obstacles.unavailable');
  }
  if (status === 409 && detail === 'model_missing') return t('publishers.model.missing');
  if (status === 409 && detail === 'no_catalogue') return t('publishers.catalogue.noFile');
  if (status === 422) return t('publishers.test.invalid');
  return t('publishers.errors.failed');
}

async function start(): Promise<void> {
  if (!query.title.trim() || noFile.value) return;
  error.value = null;
  starting.value = true;
  try {
    const {
      data,
      error: failed,
      response,
    } = await getServices().api.POST('/api/v1/publishers/{publisher_id}/test', {
      params: { path: { publisher_id: props.publisher.id } },
      body: { title: query.title.trim(), person: query.person.trim() || null },
    });
    if (data) emit('started', data);
    else error.value = refusal(response.status, (failed as { detail?: unknown })?.detail);
  } catch {
    error.value = t('publishers.errors.failed');
  } finally {
    starting.value = false;
  }
}
</script>

<style scoped>
.test {
  margin-top: var(--space-6);
}

.test__title {
  margin: 0 0 var(--space-2);
  font-size: var(--text-md);
  font-weight: var(--weight-medium);
}

.test__hint {
  margin: 0 0 var(--space-3);
  max-width: 70ch;
}

.test__form {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: var(--space-3);
  align-items: center;
}

.test__state {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin: var(--space-3) 0;
}

.test__hit {
  flex-direction: column;
  align-items: stretch;
}

.test__hit-title {
  margin: 0;
  font-weight: var(--weight-medium);
}

.test__link {
  margin-left: var(--space-2);
  color: var(--color-accent-strong);
}

.test__model {
  margin: var(--space-1) 0;
}

.test__facts {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 0 var(--space-3);
  margin: 0;
}

.test__facts dd {
  margin: 0;
  min-width: 0;
  overflow-wrap: anywhere;
}

.test__requests {
  margin-top: var(--space-3);
}

.test__requests summary {
  min-height: 44px;
  cursor: pointer;
}

.test__url {
  overflow-wrap: anywhere;
}
</style>
