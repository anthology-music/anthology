import { useQuasar } from 'quasar';
import { computed, type ComputedRef, ref } from 'vue';

/** Below it there is no drawer: the navigation is at the bottom. */
export const DRAWER_BREAKPOINT = 840;

/** Whether the window is as narrow as a phone or a small tablet (0: not measured yet). */
export function useNarrow(): ComputedRef<boolean> {
  const $q = useQuasar();
  return computed(() => $q.screen.width > 0 && $q.screen.width <= DRAWER_BREAKPOINT);
}

/** How many PhoneActions are shown; meanwhile they stand in for player and navigation. */
export const phoneActions = ref(0);
