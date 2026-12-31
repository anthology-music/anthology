<template>
  <q-layout view="lHh LpR lFf">
    <q-drawer
      v-model="drawerOpen"
      show-if-above
      :width="220"
      :breakpoint="DRAWER_BREAKPOINT"
      class="sidebar"
    >
      <div class="sidebar__inner">
        <div class="sidebar__brand">
          <q-icon name="library_music" size="24px" aria-hidden="true" />
          <span>{{ t('app.name') }}</span>
        </div>

        <nav :aria-label="t('nav.main')" class="sidebar__nav">
          <router-link
            v-for="item in visibleNavigation"
            :key="item.name"
            :to="{ name: item.name }"
            class="sidebar__link"
            active-class="sidebar__link--active"
          >
            <q-icon :name="item.icon" size="20px" aria-hidden="true" />
            <span class="sidebar__label">{{ t(`nav.${item.name}`) }}</span>
            <ReviewNavCount v-if="item.name === 'review'" />
            <ReviewNavCount v-if="item.name === 'conflicts'" stream="tagging.conflicts" />
          </router-link>
        </nav>

        <div class="sidebar__footer">
          <ConnectionState :state="sync.connection" :server-older="versions.older === 'server'" />
          <q-btn
            v-if="auth.account"
            flat
            no-caps
            align="left"
            class="sidebar__user"
            data-testid="user-menu"
            :aria-label="t('userMenu')"
          >
            <div class="sidebar__user-text">
              <span>{{ auth.account.display_name }}</span>
              <span class="text-muted">{{ t(`roles.${auth.account.role}`) }}</span>
            </div>
            <q-menu anchor="top left" self="bottom left">
              <q-list>
                <q-item v-close-popup clickable data-testid="logout" @click="logout">
                  <q-item-section avatar><q-icon name="logout" /></q-item-section>
                  <q-item-section>{{ t('auth.logout') }}</q-item-section>
                </q-item>
              </q-list>
            </q-menu>
          </q-btn>
          <div v-else class="sidebar__user">{{ t('user.signedOut') }}</div>
        </div>
      </div>
    </q-drawer>

    <q-dialog v-model="confirmLogout">
      <q-card data-testid="logout-confirm">
        <q-card-section>{{ t('offline.logout.text') }}</q-card-section>
        <q-card-actions align="right">
          <q-btn v-close-popup flat no-caps autofocus :label="t('offline.logout.cancel')" />
          <q-btn
            v-close-popup
            outline
            no-caps
            :label="t('offline.logout.confirm')"
            data-testid="logout-confirm-yes"
            @click="signOut"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <q-page-container>
      <OfflineNotice v-if="offline.offline" />
      <router-view />
    </q-page-container>

    <q-footer v-if="auth.account" class="main-footer">
      <VersionNotice />
      <SignInNotKept dismissible />
      <LocalNetworkWatch />
      <DownloadNotice />
      <div id="phone-actions" />
      <!-- Hidden, not removed: the player stops when its bar goes. -->
      <div v-show="!phoneActions" data-testid="player-and-nav">
        <PlayerBar />
        <PhoneNav
          v-if="narrow"
          :items="visibleNavigation"
          :account="auth.account"
          :connection="sync.connection"
          :server-older="versions.older === 'server'"
          @logout="logout"
        />
      </div>
    </q-footer>
  </q-layout>
</template>

<script setup lang="ts">
// Drawer width matches --sidebar-width in docs/design/tokens.css.
import { computed, ref } from 'vue';
import { useI18n } from 'vue-i18n';
import { useRouter } from 'vue-router';

import ConnectionState from '@/components/ConnectionState.vue';
import { DRAWER_BREAKPOINT, phoneActions, useNarrow } from '@/components/narrow';
import LocalNetworkWatch from '@/features/client-apps/components/LocalNetworkWatch.vue';
import SignInNotKept from '@/features/client-apps/components/SignInNotKept.vue';
import VersionNotice from '@/features/client-apps/components/VersionNotice.vue';
import { useVersionStore } from '@/features/client-apps/versionStore';
import DownloadNotice from '@/features/library/components/DownloadNotice.vue';
import OfflineNotice from '@/features/offline/components/OfflineNotice.vue';
import { useOfflineState } from '@/features/offline/state';
import PlayerBar from '@/features/playback/components/PlayerBar.vue';
import { usePlayerStore } from '@/features/playback/store';
import ReviewNavCount from '@/features/review/components/ReviewNavCount.vue';
import { useAuthStore } from '@/features/users/store';
import { platform } from '@/platform/platform';
import { useSyncStore } from '@/sync/store';

import { navigation } from './navigation';
import PhoneNav from './PhoneNav.vue';

const { t } = useI18n();
const auth = useAuthStore();
const sync = useSyncStore();
const versions = useVersionStore();
const offline = useOfflineState();
const router = useRouter();
const narrow = useNarrow();

const confirmLogout = ref(false);

/** Without a connection, signing out cannot be taken back before the server is there again. */
async function logout() {
  if (platform().offlineFiles) {
    const { useOffline } = await import('@/features/offline/controller');
    if (await useOffline().check()) {
      confirmLogout.value = true;
      return;
    }
  }
  await signOut();
}

async function signOut() {
  await usePlayerStore().signingOut();
  await auth.logout();
  await router.replace({ name: 'login' });
}
const drawerOpen = ref(false);

// The review list is offered to editors and admins only (spec: review, Access).
// The offline page only where there is offline content.
const visibleNavigation = computed(() =>
  navigation.filter(
    (item) =>
      (!('editors' in item) || auth.canEdit) && (item.name !== 'offline' || offline.content),
  ),
);
</script>

<style scoped>
.sidebar {
  background: var(--color-sidebar);
  border-right: 1px solid var(--color-border);
}

.sidebar__inner {
  display: flex;
  flex-direction: column;
  height: 100%;
  padding: var(--space-5) var(--space-3);
}

.sidebar__brand {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: 0 var(--space-3) var(--space-5);
  font-size: var(--text-lg);
  font-weight: var(--weight-bold);
  color: var(--color-accent-strong);
}

.sidebar__nav {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.sidebar__link {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  min-height: var(--touch-target);
  padding: 0 var(--space-3);
  border-radius: var(--radius-sm);
  color: var(--color-text-secondary);
  text-decoration: none;
}

.sidebar__link:hover {
  background: var(--color-hover);
}

.sidebar__link--active {
  background: var(--color-hover);
  color: var(--color-text);
  font-weight: var(--weight-medium);
}

.sidebar__footer {
  margin-top: auto;
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
  padding: var(--space-3);
}

.sidebar__user {
  font-size: var(--text-sm);
  color: var(--color-text-muted);
}

.sidebar__user-text {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  line-height: 1.3;
}
</style>
