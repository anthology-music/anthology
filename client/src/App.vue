<template>
  <router-view />
  <ConnectDialog v-if="appLink" />
</template>

<script setup lang="ts">
import { useRouter } from 'vue-router';

import { useBack } from '@/features/client-apps/back';
import ConnectDialog from '@/features/client-apps/components/ConnectDialog.vue';
import { useVersionStore } from '@/features/client-apps/versionStore';
import { useAppWindow } from '@/features/client-apps/window';
import { usePlayerStore } from '@/features/playback/store';
import { platform } from '@/platform/platform';
import { leaveWhenSignedOut } from '@/router/guards';

const { appLink } = platform();
useAppWindow();
const router = useRouter();
useBack(router);
leaveWhenSignedOut(router);
useVersionStore().bind();
usePlayerStore().bind();
</script>
