<template>
  <div>
    <h1 class="auth-form__title">{{ t('server.title') }}</h1>
    <!-- Back to where the app belongs: the guard chooses the page. -->
    <ServerForm @done="router.replace('/')" />
  </div>
</template>

<script setup lang="ts">
import { useI18n } from 'vue-i18n';
import { useRouter } from 'vue-router';

import ServerForm from '../components/ServerForm.vue';

const { t } = useI18n();
const router = useRouter();
</script>
