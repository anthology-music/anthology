<template>
  <router-view />
  <ConnectDialog v-if="appLink" />
</template>

<script setup lang="ts">
import ConnectDialog from '@/features/client-apps/components/ConnectDialog.vue';
import { useVersionStore } from '@/features/client-apps/versionStore';
import { useAppWindow } from '@/features/client-apps/window';
import { usePlayerStore } from '@/features/playback/store';
import { platform } from '@/platform/platform';

const { appLink } = platform();
useAppWindow();
useVersionStore().bind();
usePlayerStore().bind();
</script>
