<template>
  <Teleport defer to="#phone-actions">
    <div class="phone-actions" role="toolbar" :aria-label="label" data-testid="phone-actions">
      <slot />
    </div>
  </Teleport>
</template>

<script setup lang="ts">
// What can be done with a selection, at the bottom of a narrow window in place of the player and
// the navigation (mockup Mobile-Editieren). The music plays on.
import { onBeforeUnmount, onMounted } from 'vue';

import { phoneActions } from './narrow';

defineProps<{ label: string }>();

onMounted(() => (phoneActions.value += 1));
onBeforeUnmount(() => (phoneActions.value -= 1));
</script>

<style scoped>
.phone-actions {
  display: flex;
  min-height: 56px;
  padding: var(--space-1) var(--space-2);
  background: var(--color-sidebar);
  border-top: 1px solid var(--color-border);
}

.phone-actions > :slotted(*) {
  flex: 1;
  min-width: 0;
}
</style>
