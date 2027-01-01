import type { Router } from 'vue-router';

import { useOfflineState } from '@/features/offline/state';
import { useAuthStore } from '@/features/users/store';
import { platform } from '@/platform/platform';
import { getServices } from '@/services';

/** What works without a server (spec: offline, Using the app without a connection). */
const WITHOUT_SERVER = ['offline', 'settings', 'server'];

/** Pages need a signed-in account; setup and sign-in pages are public. */
export function installAuthGuard(router: Router): void {
  router.beforeEach(async (to) => {
    const { server } = platform();
    if (to.name === 'server') return server ? true : { name: 'local' };
    // Before the first sign-in, the app asks which server it belongs to.
    if (server && !server.current()) return { name: 'server' };
    if (platform().offlineFiles) {
      // Loaded only where there is offline content: asks the server first, with a limit.
      const { useOffline } = await import('@/features/offline/controller');
      await useOffline().begin(router);
      if (useOfflineState().offline) {
        return WITHOUT_SERVER.includes(String(to.name)) ? true : { name: 'offline' };
      }
    } else if (to.name === 'offline') {
      return { name: 'local' };
    }
    const auth = useAuthStore();
    const redirect = to.fullPath === '/' ? {} : { redirect: to.fullPath };
    if (to.name === 'unreachable') return auth.signedIn ? { name: 'local' } : true;
    if ((await auth.restore()) === 'unreachable') {
      return { name: 'unreachable', query: redirect };
    }
    const { signedIn } = auth;
    if (to.meta.public) {
      return signedIn && (to.name === 'login' || to.name === 'setup') ? { name: 'local' } : true;
    }
    if (signedIn) return to.meta.editors && !auth.canEdit ? { name: 'local' } : true;
    try {
      if (await auth.setupRequired()) return { name: 'setup' };
    } catch {
      return { name: 'unreachable', query: redirect };
    }
    return { name: 'login', query: redirect };
  });
}

/** A device that was signed out elsewhere shows the sign-in page at once, and after signing in
 * the page it was on. */
export function leaveWhenSignedOut(router: Router): void {
  getServices().session.onEnded(() => {
    const { meta, path, query, hash } = router.currentRoute.value;
    // The guard chooses the page: also the setup, or that of a server out of reach.
    if (!meta.public) void router.replace({ path, query, hash, force: true });
  });
}

declare module 'vue-router' {
  interface RouteMeta {
    public?: boolean;
    /** Only for editors and admins. */
    editors?: boolean;
  }
}
