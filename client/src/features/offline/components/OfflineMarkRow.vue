<template>
  <div class="offline-row offline-row--mark" :data-testid="`offline-mark-${mark.target_id}`">
    <q-btn
      flat
      round
      icon="play_arrow"
      :aria-label="t('offline.play', { title: mark.title })"
      :disable="!playable"
      class="offline-row__button"
      :data-testid="`offline-play-${mark.target_id}`"
      @click="emit('play')"
    />
    <button type="button" class="offline-row__open" @click="emit('open')">
      <span class="offline-row__title">{{ mark.title }}</span>
      <span class="text-muted offline-row__sub">
        {{ t(`offline.kind.${mark.target_type}`) }} · {{ mark.artist ?? mark.owner }}
      </span>
    </button>
    <MarkStatusText :mark="mark.mark" />
    <FavoriteButton
      v-if="mark.target_type === 'release'"
      :id="mark.target_id"
      type="release"
      :name="mark.title"
    />
  </div>
</template>

<script setup lang="ts">
import { useI18n } from 'vue-i18n';

import FavoriteButton from '@/features/personal-data/components/FavoriteButton.vue';

import type { IndexedMark } from '../db';
import MarkStatusText from './MarkStatusText.vue';

defineProps<{ mark: IndexedMark; playable: boolean }>();
const emit = defineEmits<{ open: []; play: [] }>();
const { t } = useI18n();
</script>

<style scoped src="./offlineRow.css"></style>

<style scoped>
/* On a phone what the mark is up to stands below its title, or it would leave the title no room. */
@media (max-width: 599px) {
  .offline-row--mark {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr) auto;
    grid-template-areas:
      'play open favorite'
      'play status favorite';
    align-content: center;
    row-gap: 0;
  }

  .offline-row--mark > :first-child {
    grid-area: play;
  }

  .offline-row--mark > .offline-row__open {
    grid-area: open;
  }

  .offline-row--mark > .mark-status {
    grid-area: status;
  }

  .offline-row--mark > :last-child:not(.mark-status) {
    grid-area: favorite;
  }
}
</style>
