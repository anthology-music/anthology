<template>
  <div class="assignment" data-testid="work-assignment">
    <router-link :to="{ name: 'work', params: { workId: item.subject_id } }">
      {{ t('review.assignment.openWork') }}
    </router-link>
    <table class="assignment__changes" data-testid="assignment-changes">
      <thead>
        <tr>
          <th />
          <th>{{ t('review.assignment.current') }}</th>
          <th>{{ t('review.assignment.proposed') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr data-testid="assignment-edition">
          <th>{{ t('review.assignment.edition') }}</th>
          <td>{{ proposal.link ? '–' : t('review.assignment.alreadyEdition') }}</td>
          <td>
            {{ item.summary.proposed }} ({{ evidence.publisher }})
            <span v-if="proposal.link" class="badge">{{ t('review.assignment.new') }}</span>
          </td>
        </tr>
        <tr v-for="field in fields" :key="field.name" :data-testid="`assignment-${field.name}`">
          <th>{{ t(`publishers.fields.${field.name}`) }}</th>
          <td>{{ field.current ?? '–' }}</td>
          <td>{{ field.proposed }}</td>
        </tr>
        <tr
          v-for="credit in proposal.credits"
          :key="`${credit.role}-${credit.name}`"
          data-testid="assignment-credit"
        >
          <th>{{ t(`works.roles.${credit.role}`) }}</th>
          <td>–</td>
          <td>
            {{ credit.name }}
            <span class="badge">{{ personState(credit) }}</span>
          </td>
        </tr>
        <tr v-if="proposal.original" data-testid="assignment-original">
          <th>{{ t('publishers.fields.original') }}</th>
          <td>–</td>
          <td>
            <router-link
              v-if="proposal.original.work_id"
              :to="{ name: 'work', params: { workId: proposal.original.work_id } }"
            >
              {{ proposal.original.title }}
            </router-link>
            <template v-else>{{ proposal.original.title }}</template>
            <span class="badge">
              {{
                t(
                  proposal.original.work_id
                    ? 'review.assignment.exists'
                    : 'review.assignment.newWork',
                )
              }}
            </span>
            <template v-if="proposal.original.composer">
              <br />
              {{ t('works.roles.composer') }}: {{ proposal.original.composer.name }}
              <span class="badge">{{ personState(proposal.original.composer) }}</span>
            </template>
          </td>
        </tr>
      </tbody>
    </table>

    <h3 class="assignment__heading">{{ t('review.assignment.excerpts') }}</h3>
    <p v-if="item.origin === 'llm'" class="assignment__model" data-testid="assignment-model">
      <span class="badge">{{ t('publishers.model.tag') }}</span>
      {{ t('review.assignment.readByModel') }}
    </p>
    <!-- Text of a publisher's page: shown as text only. -->
    <dl class="assignment__excerpts" data-testid="assignment-excerpts">
      <template v-for="(text, name) in evidence.excerpts" :key="name">
        <dt class="text-muted">{{ t(`publishers.fields.${excerptField(String(name))}`) }}</dt>
        <dd>{{ text }}</dd>
      </template>
    </dl>
    <a
      v-if="webLink(evidence.link)"
      :href="webLink(evidence.link)!"
      class="assignment__link"
      target="_blank"
      rel="noopener noreferrer"
      data-testid="assignment-link"
    >
      <q-icon name="open_in_new" aria-hidden="true" /> {{ t('publishers.hit.link') }}
    </a>
    <q-btn
      flat
      no-caps
      icon="filter_alt"
      :label="t('review.assignment.allOfPublisher', { name: evidence.publisher })"
      data-testid="assignment-publisher"
      @click="emit('publisher', evidence.publisher_id, evidence.publisher)"
    />
  </div>
</template>

<script setup lang="ts">
import type {
  ReviewItemRow,
  WorkAssignmentEvidence,
  WorkAssignmentProposal,
  WorkDetailRow,
  WorkPerson,
} from '@anthology/api-types';
import { computed } from 'vue';
import { useI18n } from 'vue-i18n';

import { useSubscription } from '@/sync/useSubscription';

import { excerptField, playingTime, webLink } from '../publishers';

/** What accepting a work assignment changes (spec: publishers, Publisher suggestions): the
 * edition, empty fields, persons and the original, next to the work's current values, with
 * the excerpts of the product page. Mounted per entry. */
const props = defineProps<{ item: ReviewItemRow }>();
const emit = defineEmits<{ publisher: [id: string, name: string] }>();

const { t } = useI18n();
const evidence = computed(() => props.item.evidence as unknown as WorkAssignmentEvidence);
const proposal = computed(() => props.item.proposal as unknown as WorkAssignmentProposal);
const header = useSubscription('works.work', { work_id: props.item.subject_id }, [0, 1]);
const work = computed(() => header.value.rows.get(0) as unknown as WorkDetailRow | undefined);

const fields = computed(() => {
  const { instrumentation, grade, duration_sec } = proposal.value.fields;
  const time = (seconds: number | null | undefined) =>
    seconds === null || seconds === undefined ? null : playingTime(seconds);
  return [
    { name: 'instrumentation', current: work.value?.instrumentation, proposed: instrumentation },
    { name: 'grade', current: work.value?.grade, proposed: grade },
    { name: 'duration', current: time(work.value?.duration_sec), proposed: time(duration_sec) },
  ].filter((field) => field.proposed);
});

function personState(person: WorkPerson): string {
  if (person.person_id) return t('review.assignment.exists');
  return t(person.several ? 'review.assignment.newSeveral' : 'review.assignment.newPerson');
}
</script>

<style scoped>
.assignment {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  align-items: flex-start;
}

.assignment__changes {
  width: 100%;
  border-collapse: collapse;
  font-size: var(--text-sm);
}

.assignment__changes th,
.assignment__changes td {
  padding: var(--space-1) var(--space-2);
  border-bottom: 1px solid var(--color-divider);
  text-align: left;
  vertical-align: top;
}

.assignment__changes thead th {
  white-space: nowrap;
}

.assignment__changes td {
  overflow-wrap: anywhere;
}

.assignment__heading {
  margin: 0;
  font-size: var(--text-md);
  font-weight: var(--weight-medium);
}

.assignment__model {
  margin: 0;
}

.assignment__excerpts {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: var(--space-1) var(--space-3);
  margin: 0;
  overflow-wrap: anywhere;
}

.assignment__excerpts dd {
  margin: 0;
}

.assignment__link {
  display: inline-flex;
  gap: var(--space-1);
  align-items: center;
  min-height: var(--touch-target);
}
</style>
