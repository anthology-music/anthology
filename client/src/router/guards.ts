import type { Router } from 'vue-router';

import { useAuthStore } from '@/features/users/store';
import { platform } from '@/platform/platform';

/** Pages need a signed-in account; setup and sign-in pages are public. */
export function installAuthGuard(router: Router): void {
  router.beforeEach(async (to) => {
    const { server } = platform();
    if (to.name === 'server') return server ? true : { name: 'local' };
    // Before the first sign-in, the app asks which server it belongs to.
    if (server && !server.current()) return { name: 'server' };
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

declare module 'vue-router' {
  interface RouteMeta {
    public?: boolean;
    /** Only for editors and admins. */
    editors?: boolean;
  }
}
