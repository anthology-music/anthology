<template>
  <q-page class="page offline-page">
    <PageHeader :title="t('offline.title')" :description="t('offline.description')" />
    <p v-if="state.problem" role="status" class="offline-page__warning" data-testid="offline-disk">
      <q-icon name="warning" aria-hidden="true" /> {{ t(`offline.problem.${state.problem}`) }}
    </p>
    <p v-if="state.stopped || state.waiting" role="status" data-testid="offline-downloads">
      <q-icon :name="state.stopped ? 'pause_circle' : 'wifi_off'" aria-hidden="true" />
      {{ t(state.stopped ? 'offline.downloads.stopped' : 'offline.downloads.wifi') }}
    </p>
    <div class="offline-page__tools">
      <label class="offline-page__search">
        <span>{{ t('offline.search.label') }}</span>
        <input v-model="query" type="search" data-testid="offline-search" />
      </label>
      <q-btn
        v-if="!state.offline && state.available"
        flat
        no-caps
        icon="sync"
        :label="t('offline.sync')"
        :loading="state.syncing"
        class="offline-page__button"
        data-testid="offline-sync-now"
        @click="offline.syncNow(true)"
      />
    </div>
    <p v-if="query.trim()" class="text-muted" data-testid="offline-search-hint">
      <q-icon name="info" aria-hidden="true" /> {{ t('offline.search.hint') }}
    </p>
    <header v-if="opened && !query.trim()" class="offline-page__opened">
      <q-btn
        flat
        no-caps
        icon="arrow_back"
        :label="t('offline.back')"
        class="offline-page__button"
        data-testid="offline-back"
        @click="open(null)"
      />
      <h2 class="offline-page__heading">{{ opened.title }}</h2>
      <OfflineAction :target-type="opened.target_type" :target-id="opened.target_id" />
    </header>
    <p v-if="loaded && !rows.length" class="text-muted" data-testid="offline-empty">
      {{ t(query.trim() ? 'offline.search.none' : 'offline.empty') }}
    </p>
    <div v-show="rows.length" class="offline-page__list">
      <VirtualList :subscription="list" :label="label" :row-height="rowHeight">
        <template #default="{ row }">
          <OfflineMarkRow
            v-if="item(row).mark"
            :mark="item(row).mark!"
            :playable="item(row).playable"
            @open="open(item(row).mark!.mark)"
            @play="play(item(row).mark!)"
          />
          <OfflineTrackRow
            v-else
            :track="item(row).track!.row"
            :playable="item(row).playable"
            @play="play(item(row).of!, item(row).track!.track_id)"
          />
        </template>
      </VirtualList>
    </div>
  </q-page>
</template>

<script setup lang="ts">
import { useQuasar } from 'quasar';
import { computed, ref, shallowRef, watch } from 'vue';
import { useI18n } from 'vue-i18n';
import { useRoute, useRouter } from 'vue-router';

import PageHeader from '@/components/PageHeader.vue';
import VirtualList from '@/components/VirtualList.vue';
import { usePlayerStore } from '@/features/playback/store';
import { localList } from '@/sync/localList';

import OfflineAction from '../components/OfflineAction.vue';
import OfflineMarkRow from '../components/OfflineMarkRow.vue';
import OfflineTrackRow from '../components/OfflineTrackRow.vue';
import { useOffline } from '../controller';
import type { IndexedMark, IndexedTrack } from '../db';
import { matches, words } from '../fold';
import { useOfflineState } from '../state';

/** The marked albums and playlists of this account on this computer (spec: offline). */
const { t } = useI18n();
const offline = useOffline();
const state = useOfflineState();
const player = usePlayerStore();
const route = useRoute();
const router = useRouter();
const $q = useQuasar();

interface Item {
  id: string;
  key: [];
  mark?: IndexedMark;
  track?: IndexedTrack;
  /** The mark a track is played in. */
  of?: IndexedMark;
  playable: boolean;
}

type Content = Awaited<ReturnType<typeof offline.content>>;

const content = shallowRef<Content>({ marks: [], tracks: new Map(), stored: new Set() });
const loaded = ref(false);
const query = ref('');
const list = localList();
const item = (row: unknown) => row as Item;

const opened = computed(() => content.value.marks.find((mark) => mark.mark === route.query.mark));
const label = computed(() =>
  opened.value && !query.value.trim()
    ? t('offline.tracksOf', { title: opened.value.title })
    : t('offline.title'),
);

/** The words of every mark and track, folded once for all searches. */
const searchable = computed(() => {
  const { marks, tracks } = content.value;
  const seen = new Set<string>();
  return [
    ...marks.map((mark) => ({ mark, text: words(`${mark.title} ${mark.artist ?? ''}`) })),
    ...marks.flatMap((of) =>
      (tracks.get(of.mark) ?? [])
        .filter((track) => !seen.has(track.track_id) && seen.add(track.track_id))
        .map((track) => ({
          of,
          track,
          text: words(`${track.row.title} ${track.row.artist} ${track.row.album}`),
        })),
    ),
  ];
});

/** A mark takes a line more on a phone; the tracks of an opened one do not. */
const rowHeight = computed(() =>
  $q.screen.lt.sm && (query.value.trim() || !opened.value) ? 76 : 52,
);

/** Without a connection only what is stored can be started. */
const playableTrack = (id: string) => !state.offline || content.value.stored.has(id);
const playableMark = (mark: IndexedMark) =>
  (content.value.tracks.get(mark.mark) ?? []).some((track) => playableTrack(track.track_id));

const rows = computed<Item[]>(() => {
  const typed = words(query.value);
  const markItem = (mark: IndexedMark): Item => ({
    id: mark.mark,
    key: [],
    mark,
    playable: playableMark(mark),
  });
  const trackItem = (of: IndexedMark, track: IndexedTrack): Item => ({
    id: `${of.mark}:${track.position}`,
    key: [],
    of,
    track,
    playable: playableTrack(track.track_id),
  });
  if (query.value.trim()) {
    return searchable.value
      .filter((entry) => typed.length > 0 && matches(typed, entry.text))
      .map((entry) => ('mark' in entry ? markItem(entry.mark) : trackItem(entry.of, entry.track)));
  }
  const found = opened.value;
  if (!found) return content.value.marks.map(markItem);
  return (content.value.tracks.get(found.mark) ?? []).map((track) => trackItem(found, track));
});

watch(rows, (next) => list.set(next as unknown as Parameters<typeof list.set>[0]), {
  immediate: true,
});

function open(mark: string | null): void {
  void router.push({ name: 'offline', query: mark ? { mark } : {} });
}

function play(mark: IndexedMark, track?: string): void {
  void player.playList(
    mark.target_type === 'playlist'
      ? { list: 'playlist', playlist_id: mark.target_id }
      : { list: 'release_tracks', release_id: mark.target_id },
    track,
  );
}

watch(
  () => state.revision,
  async () => {
    content.value = await offline.content();
    loaded.value = true;
  },
  { immediate: true },
);
</script>

<style scoped>
.offline-page {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.offline-page__tools,
.offline-page__opened {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-3);
}

.offline-page__search {
  display: flex;
  flex: 1;
  align-items: center;
  gap: var(--space-3);
}

.offline-page__search input {
  flex: 1;
  min-width: 12rem;
  min-height: var(--touch-target);
  padding: 0 var(--space-3);
  background: var(--color-surface);
  color: var(--color-text);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-sm);
  font: inherit;
}

.offline-page__heading {
  margin: 0;
  font-size: var(--text-lg);
  font-weight: var(--weight-bold);
}

.offline-page__button {
  min-height: var(--touch-target);
}

.offline-page__warning {
  margin: 0;
  color: var(--color-status-warning);
}

/* A bounded height, as the list needs it. */
.offline-page__list {
  height: 60vh;
  min-height: 16rem;
}
</style>
