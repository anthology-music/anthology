<template>
  <div class="update" data-testid="update">
    <!-- What is happening. -->
    <div v-if="updates.busy" class="update__work" role="status" data-testid="update-progress">
      <span>{{ t(`update.steps.${updates.step.name}`) }}</span>
      <ProgressBar
        v-if="updates.step.name === 'downloading' && updates.step.total"
        class="update__bar"
        :value="percent(updates.step.received / updates.step.total)"
        :label="t('update.progress')"
      />
      <q-linear-progress
        v-else-if="!['installing', 'confirming'].includes(updates.step.name)"
        class="update__bar"
        indeterminate
        :aria-label="t('update.progress')"
      />
    </div>

    <template v-else>
      <p v-if="updates.step.name === 'failed'" class="update__failed" role="alert">
        <q-icon name="error" aria-hidden="true" />
        {{ t('update.failed') }} {{ t(updates.reasonKey(updates.step.reason)) }}
      </p>
      <p v-else-if="updates.step.name === 'saved'" role="status" data-testid="update-saved">
        {{ t('update.saved') }}
      </p>

      <p v-if="blocked === 'not_installed'" data-testid="update-move">{{ t('update.move') }}</p>
      <p v-else-if="updates.files.length" data-testid="update-by-hand">
        {{ t(blocked === 'linux' ? 'update.linux' : 'update.insecure') }}
        <a :href="manual" target="_blank" rel="noopener noreferrer" data-testid="update-manual">
          {{ t('update.manual') }}
        </a>
      </p>
      <p v-else-if="updates.installs && asksForSignIn" data-testid="update-keychain">
        {{ t('update.keychain') }}
      </p>

      <div class="update__buttons">
        <q-btn
          v-for="id in updates.files"
          :key="id"
          outline
          no-caps
          icon="download"
          :label="t(`update.files.${id}`)"
          :data-testid="`update-save-${id}`"
          @click="updates.save(id)"
        />
        <q-btn
          v-if="updates.installs"
          unelevated
          no-caps
          color="primary"
          text-color="dark"
          :label="t(updates.step.name === 'failed' ? 'update.retry' : 'update.install')"
          data-testid="update-install"
          @click="update()"
        />
        <!-- Without packages, or if the app cannot say what it can do. -->
        <a
          v-if="!versions.ability || updates.step.name === 'failed'"
          :href="RELEASES"
          target="_blank"
          rel="noopener noreferrer"
          data-testid="version-releases"
        >
          {{ t('versions.releases') }}
        </a>
        <slot />
      </div>
    </template>

    <!-- Explained first: the system's setting opens only after it. -->
    <q-dialog v-model="explaining">
      <q-card data-testid="update-permission">
        <q-card-section class="update__permission">
          <h2 class="update__title">{{ t('update.permission.title') }}</h2>
          <p>{{ t('update.permission.text') }}</p>
          <a :href="manual" target="_blank" rel="noopener noreferrer" data-testid="update-manual">
            {{ t('update.manual') }}
          </a>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn v-close-popup flat no-caps :label="t('update.permission.cancel')" />
          <q-btn
            v-close-popup
            unelevated
            no-caps
            color="primary"
            text-color="dark"
            :label="t('update.permission.open')"
            data-testid="update-allow"
            @click="allowInstalls()"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';
import { useI18n } from 'vue-i18n';

import ProgressBar from '@/features/jobs/components/ProgressBar.vue';
import { percent } from '@/features/jobs/jobs';
import { platform } from '@/platform/platform';

import { useUpdateStore } from '../updateStore';
import { useVersionStore } from '../versionStore';

/** What an app that is older than its server offers and shows (spec: client-apps, Updating the
 * app from the server). The slot takes further buttons. */
const RELEASES = 'https://github.com/anthology-music/anthology/releases';
const MANUAL = 'https://anthology-music.github.io/anthology/';
const { t, locale } = useI18n();
const versions = useVersionStore();
const updates = useUpdateStore();
const blocked = computed(() => versions.ability?.blocked ?? null);
const asksForSignIn = platform().appUpdate?.asksForSignIn ?? false;
const allowInstalls = () => platform().appUpdate?.allowInstalls?.();
/** The page about the app of this device. */
const page = platform().handheld ? 'android-app' : 'desktop-app';
const manual = computed(() => `${MANUAL}${locale.value === 'de' ? 'de/' : ''}guide/${page}#update`);
const explaining = ref(false);

async function update(): Promise<void> {
  // The permission may have been given or withdrawn meanwhile.
  await versions.recheckAbility();
  if (versions.ability?.blocked === 'permission') explaining.value = true;
  else await updates.install();
}
</script>

<style scoped>
.update {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.update p {
  margin: 0;
}

.update__work {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}

.update__bar {
  flex: 1;
  min-width: 160px;
}

.update__permission {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.update__title {
  margin: 0;
  font-size: 1.1rem;
  line-height: 1.4;
}

.update__failed {
  color: var(--color-status-error);
}

.update__buttons {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}
</style>
