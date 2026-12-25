<template>
  <p v-if="failed" class="work-editions__problem" role="alert" data-testid="edition-problem">
    {{ t('publishers.editions.failed') }}
  </p>
  <!-- Outside the section: unlinking the last edition hides it. -->
  <p
    v-for="edition in removed"
    :key="edition.id"
    class="work-editions__removed"
    role="status"
    data-testid="edition-removed"
  >
    {{ t('publishers.editions.removed', { title: edition.title }) }}
    <q-btn
      flat
      no-caps
      :label="t('publishers.editions.undo')"
      data-testid="edition-undo"
      @click="undo(edition)"
    />
  </p>
  <section v-if="editions.length" class="work-editions" data-testid="work-editions">
    <h2 class="work-editions__heading">{{ t('publishers.editions.title') }}</h2>
    <ul class="work-editions__list">
      <li
        v-for="edition in editions"
        :key="edition.id"
        class="work-editions__row"
        data-testid="edition"
      >
        <div class="work-editions__main">
          <span class="work-editions__publisher">{{ edition.publisher }}</span>
          <span>{{ edition.title }}</span>
          <dl class="work-editions__facts text-muted">
            <template v-for="fact in facts(edition)" :key="fact.name">
              <dt>{{ t(`publishers.fields.${fact.name}`) }}</dt>
              <dd :class="{ mono: fact.mono }">{{ fact.value }}</dd>
            </template>
          </dl>
          <span class="text-muted work-editions__read">
            {{ t('publishers.editions.read', { date: formatDate(edition.fetched_at, locale) }) }}
          </span>
        </div>
        <a
          v-if="webLink(edition.link)"
          :href="webLink(edition.link)!"
          class="work-editions__link"
          target="_blank"
          rel="noopener noreferrer"
        >
          <q-icon name="open_in_new" aria-hidden="true" /> {{ t('publishers.hit.link') }}
        </a>
        <q-btn
          v-if="editable"
          flat
          round
          dense
          icon="link_off"
          :aria-label="t('publishers.editions.unlink', { title: edition.title })"
          data-testid="edition-unlink"
          @click="unlink(edition)"
        />
      </li>
    </ul>
  </section>
</template>

<script setup lang="ts">
import type { WorkEditionRow } from '@anthology/api-types';
import { computed, ref } from 'vue';
import { useI18n } from 'vue-i18n';

import { useSubscription } from '@/sync/useSubscription';

import { setLinked } from '../editions';
import { formatDate, playingTime, webLink } from '../publishers';

/** The editions of a work (spec: works, Editions on the work page), hidden while it has
 * none; editors can unlink one and undo that. */
const props = defineProps<{ workId: string; editable: boolean }>();

const LIMIT = 100;
const { t, locale } = useI18n();
const subscription = useSubscription('publishers.editions', { work_id: props.workId }, [0, LIMIT]);
const removed = ref<{ id: string; title: string }[]>([]);
const failed = ref(false);

const editions = computed(() => {
  const total = Math.min(subscription.value.total ?? 0, LIMIT);
  return [...Array(total).keys()]
    .map((position) => subscription.value.rows.get(position))
    .filter((row) => row !== undefined) as unknown as WorkEditionRow[];
});

function facts(edition: WorkEditionRow) {
  const values = [
    { name: 'order_number', value: edition.order_number, mono: true },
    { name: 'ismn', value: edition.ismn, mono: true },
    { name: 'instrumentation', value: edition.instrumentation, mono: false },
    { name: 'grade', value: edition.grade, mono: false },
    {
      name: 'duration',
      value: edition.duration_sec === null ? null : playingTime(edition.duration_sec),
      mono: true,
    },
  ];
  return values.filter((fact) => fact.value);
}

async function unlink(edition: WorkEditionRow): Promise<void> {
  failed.value = !(await setLinked(props.workId, edition.id, false));
  if (!failed.value) removed.value.push({ id: edition.id, title: edition.title });
}

async function undo(edition: { id: string }): Promise<void> {
  failed.value = !(await setLinked(props.workId, edition.id, true));
  if (!failed.value) removed.value = removed.value.filter((item) => item.id !== edition.id);
}
</script>

<style scoped>
.work-editions {
  margin-top: var(--space-5);
}

.work-editions__heading {
  margin: 0 0 var(--space-2);
  font-size: var(--text-lg);
  font-weight: var(--weight-medium);
}

.work-editions__list {
  margin: 0;
  padding: 0;
  list-style: none;
}

.work-editions__row {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  align-items: center;
  padding: var(--space-2) 0;
  border-bottom: 1px solid var(--color-border);
}

.work-editions__main {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  overflow-wrap: anywhere;
}

.work-editions__publisher {
  font-weight: var(--weight-medium);
}

.work-editions__facts {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
  margin: 0;
  font-size: var(--text-sm);
}

.work-editions__facts dd {
  margin: 0 var(--space-3) 0 0;
}

.work-editions__read {
  font-size: var(--text-sm);
}

.work-editions__link {
  display: inline-flex;
  gap: var(--space-1);
  align-items: center;
  min-height: var(--touch-target);
}

.work-editions__problem {
  color: var(--color-status-error);
}
</style>
