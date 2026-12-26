<template>
  <router-view />
</template>

<script setup lang="ts">
import { useVersionStore } from '@/features/client-apps/versionStore';
import { useAppWindow } from '@/features/client-apps/window';

useAppWindow();
useVersionStore().bind();
</script>
