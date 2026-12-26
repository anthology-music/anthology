<template>
  <div
    class="offline-row"
    :class="{ 'offline-row--unavailable': !playable }"
    :data-testid="`offline-track-${track.id}`"
  >
    <q-btn
      flat
      round
      icon="play_arrow"
      :aria-label="t('playback.playFromHere', { title: track.title })"
      :disable="!playable"
      class="offline-row__button"
      :data-testid="`offline-play-track-${track.id}`"
      @click="emit('play')"
    />
    <span class="offline-row__open">
      <span class="offline-row__title">{{ track.title }}</span>
      <span class="text-muted offline-row__sub">{{ track.artist }} · {{ track.album }}</span>
    </span>
    <span v-if="!playable" class="offline-row__missing">
      <q-icon name="cloud_off" aria-hidden="true" /> {{ t('playback.problem.notStored') }}
    </span>
    <span class="offline-row__time">{{ formatDuration(track.duration_ms) }}</span>
    <FavoriteButton :id="track.recording_id" type="recording" :name="track.title" />
    <q-btn
      flat
      round
      icon="more_vert"
      :aria-label="t('playback.more', { title: track.title })"
      :disable="!playable"
      class="offline-row__button"
      :data-testid="`offline-more-${track.id}`"
    >
      <q-menu>
        <q-list>
          <q-item v-close-popup clickable data-testid="offline-play-next" @click="add('next')">
            <q-item-section>{{ t('playback.playNext') }}</q-item-section>
          </q-item>
          <q-item v-close-popup clickable data-testid="offline-add" @click="add('append')">
            <q-item-section>{{ t('playback.addToQueue') }}</q-item-section>
          </q-item>
        </q-list>
      </q-menu>
    </q-btn>
  </div>
</template>

<script setup lang="ts">
import type { LibraryTrackRow } from '@anthology/api-types';
import { useI18n } from 'vue-i18n';

import { formatDuration } from '@/features/library/format';
import FavoriteButton from '@/features/personal-data/components/FavoriteButton.vue';
import { usePlayerStore } from '@/features/playback/store';

const props = defineProps<{ track: LibraryTrackRow; playable: boolean }>();
const emit = defineEmits<{ play: [] }>();
const { t } = useI18n();
const player = usePlayerStore();

function add(mode: 'next' | 'append'): void {
  void player.enqueue(mode, [props.track.id]);
}
</script>

<style scoped src="./offlineRow.css"></style>
