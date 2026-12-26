<template>
  <div class="authority" data-testid="app-authority">
    <h3 class="authority__title">{{ t('apps.authority.title') }}</h3>
    <p>{{ t('apps.authority.text') }}</p>
    <p v-if="authority.expired" class="authority__expired" role="status">
      <q-icon name="warning" aria-hidden="true" /> {{ t('apps.authority.expired') }}
    </p>
    <dl class="authority__facts">
      <dt>{{ t('apps.authority.name') }}</dt>
      <dd class="mono">{{ authority.name }}</dd>
      <dt>{{ t('apps.authority.validUntil') }}</dt>
      <dd>{{ validUntil }}</dd>
      <dt>{{ t('apps.authority.fingerprint') }}</dt>
      <dd class="mono authority__fingerprint" data-testid="app-authority-fingerprint">
        {{ authority.fingerprint_sha256 }}
      </dd>
    </dl>
    <p class="authority__advice" role="note" data-testid="app-authority-advice">
      <q-icon name="info" aria-hidden="true" />
      <span>{{ t('apps.authority.advice') }}</span>
    </p>
    <div class="authority__actions">
      <q-btn
        outline
        no-caps
        icon="download"
        :label="t('apps.authority.download')"
        data-testid="app-authority-download"
        @click="emit('download')"
      />
      <q-btn
        flat
        no-caps
        icon="content_copy"
        :label="t('apps.authority.copy')"
        data-testid="app-authority-copy"
        @click="copy"
      />
      <span role="status" data-testid="app-authority-copied">
        <template v-if="copied !== null">
          <q-icon :name="copied ? 'check' : 'error'" aria-hidden="true" />
          {{ t(copied ? 'apps.authority.copied' : 'apps.authority.copyFailed') }}
        </template>
      </span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue';
import { useI18n } from 'vue-i18n';

import type { Authority } from '../apps';
import { copyText } from '../clipboard';

const props = defineProps<{ authority: Authority }>();
const emit = defineEmits<{ download: [] }>();
const { t, locale } = useI18n();
const copied = ref<boolean | null>(null);
const validUntil = computed(() =>
  new Date(props.authority.not_valid_after).toLocaleDateString(locale.value, {
    dateStyle: 'medium',
  }),
);

async function copy(): Promise<void> {
  copied.value = await copyText(props.authority.fingerprint_sha256);
}
</script>

<style scoped>
.authority {
  margin-top: var(--space-6);
}

.authority__title {
  margin: 0 0 var(--space-2);
  font-size: var(--text-base);
  font-weight: var(--weight-bold);
}

.authority__expired {
  color: var(--color-status-warning);
}

.authority__facts {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: var(--space-1) var(--space-4);
  margin: 0 0 var(--space-3);
}

.authority__facts dt {
  color: var(--color-text-secondary);
}

.authority__facts dd {
  margin: 0;
}

.authority__fingerprint {
  overflow-wrap: anywhere;
  user-select: all;
}

.authority__advice {
  display: flex;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
  border-radius: var(--radius-sm);
  background: var(--color-active-bg);
}

.authority__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}
</style>
