<template>
  <div v-if="player.current" class="player-bar" role="region" :aria-label="t('playback.title')">
    <div class="player-bar__track" data-testid="player-track">
      <CoverImage
        :image-id="player.current.cover"
        :title="player.current.album"
        :artist="player.current.album_artist"
        :px="48"
        testid="player-cover"
      />
      <div class="player-bar__text">
        <span class="player-bar__title" data-testid="player-title">{{ player.current.title }}</span>
        <span class="text-muted player-bar__sub">
          {{ player.current.artist }} · {{ player.current.album }}
        </span>
        <!-- The original's effective quality, also when a transcode plays. -->
        <QualityBadge
          class="player-bar__quality"
          :effective="player.current.effective_quality"
          :status="player.current.quality_status"
        />
        <PlayerWorks
          v-if="player.current.recording_id"
          :key="player.current.recording_id"
          :recording-id="player.current.recording_id"
        />
        <span v-if="zone" class="player-bar__remote" role="status" data-testid="player-remote">
          <q-icon name="speaker_group" aria-hidden="true" />
          {{ t('playback.outputs.remote', { name: zone.name }) }}
        </span>
        <span v-if="problem" class="player-bar__problem" role="status" data-testid="player-problem">
          <q-icon name="info" aria-hidden="true" /> {{ t(`playback.problem.${problem}`) }}
        </span>
      </div>
    </div>

    <div class="player-bar__center">
      <div class="player-bar__controls">
        <q-btn
          flat
          round
          icon="skip_previous"
          :aria-label="t('playback.previous')"
          data-testid="player-previous"
          @click="player.previous()"
        />
        <q-btn
          round
          unelevated
          color="primary"
          :icon="player.playing ? 'pause' : 'play_arrow'"
          :aria-label="player.playing ? t('playback.pause') : t('playback.play')"
          data-testid="player-toggle"
          @click="player.toggle()"
        />
        <q-btn
          flat
          round
          icon="skip_next"
          :aria-label="t('playback.next')"
          data-testid="player-next"
          @click="player.next()"
        />
      </div>
      <div class="player-bar__seek">
        <span class="mono text-muted" data-testid="player-position">
          {{ formatDuration(player.positionMs) }}
        </span>
        <q-slider
          :model-value="player.positionMs"
          :min="0"
          :max="Math.max(player.durationMs, 1)"
          :step="1000"
          :disable="!player.seekable"
          :aria-label="t('playback.seek')"
          class="player-bar__slider"
          data-testid="player-seek"
          @change="(value: number | null) => player.seek(value ?? 0)"
        />
        <span class="mono text-muted" data-testid="player-duration">
          {{ formatDuration(player.durationMs) }}
        </span>
      </div>
    </div>

    <div class="player-bar__end">
      <VolumeControl
        v-if="zone"
        class="player-bar__zone-volume"
        :label="t('playback.outputs.zoneVolume', { name: zone.name })"
        :volume="zone.volume ?? null"
        :muted="zone.muted ?? false"
        :disabled="!zone.online"
        testid="player-zone-volume"
        @change="(change) => setZoneVolume(zone!.id, change)"
      />
      <q-icon
        v-if="!zone && volumeControl"
        name="volume_up"
        class="player-bar__volume-icon"
        aria-hidden="true"
      />
      <q-slider
        v-if="!zone && volumeControl"
        :model-value="player.volume"
        :min="0"
        :max="1"
        :step="0.05"
        :aria-label="t('playback.volume')"
        class="player-bar__volume"
        @update:model-value="(value: number | null) => player.setVolume(value ?? 0)"
      />
      <!-- Without a connection the music plays on this computer. -->
      <OutputPicker v-if="!player.ownQueue" :outputs="outputs" />
      <q-btn
        flat
        round
        icon="queue_music"
        :aria-label="t('playback.queue')"
        :aria-expanded="queueOpen"
        data-testid="player-queue"
        @click="queueOpen = !queueOpen"
      />
    </div>

    <LocalQueuePanel v-if="queueOpen && player.ownQueue" class="player-bar__queue" />
    <QueuePanel
      v-else-if="queueOpen && player.state"
      :key="player.state.generation"
      :generation="player.state.generation"
      class="player-bar__queue"
    />
    <p v-if="player.message" class="player-bar__message" role="status" data-testid="player-message">
      {{ t(`playback.message.${player.message}`) }}
    </p>
  </div>
  <!-- Said also while nothing is loaded, where the bar is not there. -->
  <p
    v-if="!player.current && player.message"
    class="player-bar__message"
    role="status"
    data-testid="player-message"
  >
    {{ t(`playback.message.${player.message}`) }}
  </p>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { useI18n } from 'vue-i18n';

import CoverImage from '@/features/covers/components/CoverImage.vue';
import QualityBadge from '@/features/library/components/QualityBadge.vue';
import { formatDuration } from '@/features/library/format';
import PlayerWorks from '@/features/works/components/PlayerWorks.vue';
import { platform } from '@/platform/platform';

import { setZoneVolume, useOutputs } from '../outputs';
import { usePlayerStore } from '../store';
import LocalQueuePanel from './LocalQueuePanel.vue';
import OutputPicker from './OutputPicker.vue';
import QueuePanel from './QueuePanel.vue';
import VolumeControl from './VolumeControl.vue';

/** The player bar of this device (spec: playback, Player controls; mockup Lokal-Hoeren). */
const { t } = useI18n();
const player = usePlayerStore();
/** Where only the system sets the volume, there is no slider (spec: playback, Player controls). */
const { volumeControl } = platform();
const queueOpen = ref(false);
const problem = computed(() => (player.loaded ? player.problems.get(player.loaded) : undefined));
const outputs = useOutputs();
/** The zone this device controls (remote control, spec: playback, Remote control). */
const zone = computed(() => outputs.value.zones.find((z) => z.id === player.outputZone) ?? null);

onMounted(() => player.start());
onBeforeUnmount(() => player.stop());
</script>

<style scoped>
.player-bar {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 2fr) minmax(0, 1fr);
  align-items: center;
  gap: var(--space-4);
  padding: var(--space-2) var(--space-4);
  background: var(--color-surface-raised);
  border-top: 1px solid var(--color-border);
}

.player-bar__track {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  min-width: 0;
}

.player-bar__text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.player-bar__title,
.player-bar__sub {
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.player-bar__title {
  font-weight: var(--weight-medium);
}

.player-bar__quality {
  align-self: flex-start;
}

.player-bar__remote {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  font-size: var(--text-xs);
  color: var(--color-accent-strong);
}

.player-bar__problem {
  font-size: var(--text-xs);
  color: var(--color-text-secondary);
}

.player-bar__center {
  display: flex;
  flex-direction: column;
  align-items: center;
}

.player-bar__controls {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.player-bar__seek {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  width: 100%;
}

.player-bar__slider {
  flex: 1;
}

.player-bar__end {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: var(--space-2);
}

.player-bar__volume {
  width: 100px;
}

.player-bar__queue {
  grid-column: 1 / -1;
}

.player-bar__message {
  grid-column: 1 / -1;
  margin: 0;
}

@media (max-width: 839px) {
  .player-bar {
    grid-template-columns: minmax(0, 1fr) auto;
  }

  .player-bar__center {
    grid-row: 2;
    grid-column: 1 / -1;
  }

  .player-bar__volume,
  .player-bar__volume-icon {
    display: none;
  }
}
</style>
