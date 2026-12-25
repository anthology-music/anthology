<template>
  <section v-if="rows.length" class="work-search" data-testid="work-publisher-search">
    <h2 class="work-search__heading">{{ t('publishers.workSearch.title') }}</h2>
    <q-btn
      outline
      no-caps
      icon="travel_explore"
      :label="t('publishers.workSearch.start')"
      :disable="running || starting"
      data-testid="publisher-search-start"
      @click="start"
    />
    <span v-if="running" class="work-search__running" role="status" data-testid="search-running">
      <q-spinner size="1em" aria-hidden="true" /> {{ t('publishers.workSearch.running') }}
    </span>
    <p v-if="problem" class="work-search__problem" role="alert">
      {{ t(`publishers.workSearch.problem.${problem}`) }}
    </p>
    <ul class="work-search__list">
      <li v-for="row in rows" :key="row.id" class="work-search__row" data-testid="search-outcome">
        <span class="work-search__publisher">{{ row.publisher }}</span>
        <span class="work-search__state" :data-outcome="row.outcome ?? 'never'">
          <q-icon :name="ICONS[row.outcome ?? 'never']" aria-hidden="true" />
          {{ outcome(row) }}
        </span>
        <span v-if="row.searched_at" class="text-muted work-search__date">
          {{ formatDate(row.searched_at, locale) }}
        </span>
      </li>
    </ul>
  </section>
</template>

<script setup lang="ts">
import type { PublisherSearchRow } from '@anthology/api-types';
import { computed, ref } from 'vue';
import { useI18n } from 'vue-i18n';

import { useSubscription } from '@/sync/useSubscription';

import { type SearchProblem, startSearch } from '../editions';
import { formatDate } from '../publishers';

/** "Search publishers" with the last outcome per active publisher (spec: publishers,
 * Searching a work). Only for editors and admins; nothing without an active publisher. */
const props = defineProps<{ workId: string }>();

const LIMIT = 100;
const ICONS = {
  found: 'check_circle',
  nothing_found: 'search_off',
  failed: 'error_outline',
  never: 'remove',
} as const;
const { t, locale } = useI18n();
const subscription = useSubscription('publishers.searches', { work_id: props.workId }, [0, LIMIT]);
const starting = ref(false);
const problem = ref<SearchProblem | null>(null);

const rows = computed(() => {
  const total = Math.min(subscription.value.total ?? 0, LIMIT);
  return [...Array(total).keys()]
    .map((position) => subscription.value.rows.get(position))
    .filter((row) => row !== undefined) as unknown as PublisherSearchRow[];
});
const running = computed(() => rows.value.some((row) => row.job_id !== null));

// A code without a text of its own is shown as it is.
const reason = (code: string | null) => t(`publishers.workSearch.codes.${code}`, code ?? '');

function outcome(row: PublisherSearchRow): string {
  if (row.outcome === 'failed') {
    return t('publishers.workSearch.outcomes.failed', { reason: reason(row.code) });
  }
  if (row.outcome === 'found') {
    const n = row.matches ?? 0;
    return t('publishers.workSearch.outcomes.found', { n }, n);
  }
  return t(`publishers.workSearch.outcomes.${row.outcome ?? 'never'}`);
}

async function start(): Promise<void> {
  starting.value = true;
  problem.value = null;
  try {
    problem.value = await startSearch(props.workId);
  } finally {
    starting.value = false;
  }
}
</script>

<style scoped>
.work-search {
  margin-top: var(--space-5);
}

.work-search__heading {
  margin: 0 0 var(--space-2);
  font-size: var(--text-lg);
  font-weight: var(--weight-medium);
}

.work-search__running {
  margin-left: var(--space-3);
}

.work-search__list {
  margin: var(--space-2) 0 0;
  padding: 0;
  list-style: none;
}

.work-search__row {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-3);
  padding: var(--space-2) 0;
  border-bottom: 1px solid var(--color-border);
}

.work-search__publisher {
  flex: 1;
  min-width: 12ch;
  font-weight: var(--weight-medium);
}

.work-search__state[data-outcome='failed'],
.work-search__problem {
  color: var(--color-status-error);
}
</style>
