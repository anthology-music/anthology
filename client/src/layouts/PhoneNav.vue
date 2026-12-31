<template>
  <!-- Below the drawer's breakpoint: the main navigation as tabs (mockups Mobile-*.html). -->
  <div class="phone-nav">
    <ConnectionState
      v-if="connection !== 'live'"
      class="phone-nav__connection"
      :state="connection"
      :server-older="serverOlder"
    />
    <nav :aria-label="t('nav.main')" class="phone-nav__tabs">
      <router-link
        v-for="item in tabs"
        :key="item.name"
        :to="{ name: item.name }"
        class="phone-nav__tab"
        active-class="phone-nav__tab--active"
      >
        <q-icon :name="item.icon" size="22px" aria-hidden="true" />
        <span class="phone-nav__label">{{ t(`nav.${item.name}`) }}</span>
      </router-link>
      <!-- What has no tab of its own, and the account. -->
      <button
        type="button"
        class="phone-nav__tab"
        :class="{ 'phone-nav__tab--active': others.some((item) => item.name === route.name) }"
        data-testid="nav-more"
      >
        <q-icon name="more_horiz" size="22px" aria-hidden="true" />
        <span class="phone-nav__label">{{ t('nav.more') }}</span>
        <q-menu anchor="top right" self="bottom right">
          <q-list class="phone-nav__more" data-testid="nav-more-menu">
            <q-item
              v-for="item in others"
              :key="item.name"
              v-close-popup
              :to="{ name: item.name }"
              :data-testid="`nav-${item.name}`"
            >
              <q-item-section avatar><q-icon :name="item.icon" /></q-item-section>
              <q-item-section>{{ t(`nav.${item.name}`) }}</q-item-section>
              <q-item-section v-if="item.name === 'review'" side><ReviewNavCount /></q-item-section>
              <q-item-section v-if="item.name === 'conflicts'" side>
                <ReviewNavCount stream="tagging.conflicts" />
              </q-item-section>
            </q-item>
            <q-separator v-if="others.length" />
            <q-item>
              <q-item-section>
                <span v-if="account">{{ account.display_name }}</span>
                <span v-if="account" class="text-muted">{{ t(`roles.${account.role}`) }}</span>
                <ConnectionState :state="connection" :server-older="serverOlder" />
              </q-item-section>
            </q-item>
            <q-item v-close-popup clickable data-testid="nav-logout" @click="emit('logout')">
              <q-item-section avatar><q-icon name="logout" /></q-item-section>
              <q-item-section>{{ t('auth.logout') }}</q-item-section>
            </q-item>
          </q-list>
        </q-menu>
      </button>
    </nav>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import { useI18n } from 'vue-i18n';
import { useRoute } from 'vue-router';

import ConnectionState from '@/components/ConnectionState.vue';
import ReviewNavCount from '@/features/review/components/ReviewNavCount.vue';
import type { useAuthStore } from '@/features/users/store';
import type { ConnectionState as State } from '@/sync/connection';

import type { NavigationItem } from './navigation';

const props = defineProps<{
  items: readonly NavigationItem[];
  account: ReturnType<typeof useAuthStore>['account'];
  connection: State;
  serverOlder: boolean;
}>();
const emit = defineEmits<{ logout: [] }>();

const { t } = useI18n();
const route = useRoute();

/** The views that have a tab; the rest is under "More". */
const TABS = ['streaming', 'local', 'works', 'settings'];
const tabs = computed(() => props.items.filter((item) => TABS.includes(item.name)));
const others = computed(() => props.items.filter((item) => !TABS.includes(item.name)));
</script>

<style scoped>
.phone-nav {
  background: var(--color-sidebar);
  border-top: 1px solid var(--color-border);
}

.phone-nav__connection {
  justify-content: center;
  padding: var(--space-1);
}

.phone-nav__tabs {
  display: flex;
}

.phone-nav__tab {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  min-width: 0;
  min-height: 56px;
  padding: var(--space-1) 2px;
  border: 0;
  background: none;
  font: inherit;
  font-size: var(--text-xs);
  color: var(--color-text-muted);
  text-decoration: none;
  cursor: pointer;
}

.phone-nav__tab:focus-visible {
  outline: 2px solid var(--color-selection-ring);
  outline-offset: -2px;
}

.phone-nav__tab--active {
  color: var(--color-accent-strong);
  font-weight: var(--weight-medium);
}

.phone-nav__label {
  max-width: 100%;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}

.phone-nav__more {
  min-width: 220px;
}
</style>
