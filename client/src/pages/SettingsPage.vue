<template>
  <q-page class="page">
    <PageHeader :title="t('pages.settings.title')" :description="t('pages.settings.description')" />
    <div class="settings">
      <MyDevices v-if="!withoutServer" />
      <LanguageSettings />
      <template v-if="!withoutServer">
        <PlaybackSettings />
        <OutputSettings />
        <AppsSettings />
        <UserAdministration v-if="auth.isAdmin" />
        <SourceSettings v-if="auth.isAdmin" />
        <PublisherSettings v-if="auth.isAdmin" />
        <IdentificationSettings v-if="auth.isAdmin || auth.user?.role === 'editor'" />
        <QualitySettings v-if="auth.isAdmin || auth.user?.role === 'editor'" />
        <ChangeHistory v-if="auth.canEdit" />
        <AdoptionSettings v-if="auth.isAdmin" />
        <SupersededSettings v-if="auth.isAdmin" />
        <MaintenanceSettings v-if="auth.isAdmin" />
        <ServiceOverview v-if="auth.isAdmin" />
      </template>
      <OfflineSettings v-if="platform().offlineFiles && (offline.available || offline.content)" />
      <ServerSettings v-if="platform().server" />
      <AboutSettings />
    </div>
  </q-page>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent } from 'vue';
import { useI18n } from 'vue-i18n';

import AboutSettings from '@/components/AboutSettings.vue';
import LanguageSettings from '@/components/LanguageSettings.vue';
import PageHeader from '@/components/PageHeader.vue';
import ServiceOverview from '@/components/ServiceOverview.vue';
import AppsSettings from '@/features/client-apps/components/AppsSettings.vue';
import ServerSettings from '@/features/client-apps/components/ServerSettings.vue';
import AdoptionSettings from '@/features/library/components/AdoptionSettings.vue';
import SupersededSettings from '@/features/library/components/SupersededSettings.vue';
import IdentificationSettings from '@/features/library/components/IdentificationSettings.vue';
import MaintenanceSettings from '@/features/library/components/MaintenanceSettings.vue';
import { useOfflineState } from '@/features/offline/state';
import OutputSettings from '@/features/playback/components/OutputSettings.vue';
import PlaybackSettings from '@/features/playback/components/PlaybackSettings.vue';
import PublisherSettings from '@/features/publishers/components/PublisherSettings.vue';
import QualitySettings from '@/features/quality-analysis/components/QualitySettings.vue';
import SourceSettings from '@/features/sources/components/SourceSettings.vue';
import ChangeHistory from '@/features/tagging/components/ChangeHistory.vue';
import MyDevices from '@/features/users/components/MyDevices.vue';
import UserAdministration from '@/features/users/components/UserAdministration.vue';
import { useAuthStore } from '@/features/users/store';
import { platform } from '@/platform/platform';

// Loaded only where the app keeps offline content.
const OfflineSettings = defineAsyncComponent(
  () => import('@/features/offline/components/OfflineSettings.vue'),
);

const { t } = useI18n();
const auth = useAuthStore();
const offline = useOfflineState();
// A page that is open when the connection is lost stays as it is; one opened without it
// shows what works without a server.
const opened = offline.offline;
const withoutServer = computed(() => opened && offline.offline);
</script>
