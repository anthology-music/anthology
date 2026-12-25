/** The page "Server not reachable" of the web client (spec: users). */
import { flushPromises } from '@vue/test-utils';
import { describe, expect, it, vi } from 'vitest';

import App from '@/App.vue';
import { useAuthStore } from '@/features/users/store';
import { AuthSession } from '@/features/users/session';
import { memoryStorage } from '@/platform/storage';

import { fakeFetch, json, tokens } from './fakeServer';
import { BASE, fakeServices, mountWithApp } from './mount';

const stored = { 'anthology.refreshToken': 'device-1.stored' };
const route = (wrapper: Awaited<ReturnType<typeof mountWithApp>>) =>
  wrapper.router.currentRoute.value.name;

describe('server not reachable', () => {
  // @scenario users > Server not reachable > Server restarts
  it('signs the user in again after a restart of the server, without a password', async () => {
    let up = false;
    const { server, session } = fakeServices(
      {
        'POST /api/v1/auth/refresh': () =>
          up ? json(tokens()) : json({ detail: 'restarting' }, 503),
      },
      stored,
    );
    const wrapper = await mountWithApp(App, { path: '/settings', guard: true });
    expect(route(wrapper)).toBe('unreachable');
    expect(wrapper.find('h1').text()).toBe('Server nicht erreichbar');
    // Only the web client: it has no other server to choose.
    expect(wrapper.find('[data-testid="unreachable-change"]').exists()).toBe(false);

    up = true;
    await wrapper.find('[data-testid="unreachable-retry"]').trigger('click');

    await vi.waitFor(() => expect(route(wrapper)).toBe('settings'));
    expect(session.signedIn).toBe(true);
    expect(server.calls.filter((call) => call.endsWith('/login'))).toHaveLength(0);
  });

  it('stays on the page while the server does not answer', async () => {
    fakeServices(
      { 'POST /api/v1/auth/refresh': () => Promise.reject(new TypeError('gone')) },
      stored,
    );
    const wrapper = await mountWithApp(App, { path: '/local', guard: true });

    await wrapper.find('[data-testid="unreachable-retry"]').trigger('click');
    await flushPromises();

    expect(route(wrapper)).toBe('unreachable');
    expect(useAuthStore().restored).toBe(false);
  });

  it('goes on to the sign-in if the server rejects the stored sign-in later', async () => {
    let up = false;
    fakeServices(
      {
        'POST /api/v1/auth/refresh': () =>
          up ? json({ detail: 'invalid' }, 401) : json({ detail: 'down' }, 502),
        'GET /api/v1/setup': () => json({ required: false }),
      },
      stored,
    );
    const wrapper = await mountWithApp(App, { path: '/local', guard: true });

    up = true;
    await wrapper.find('[data-testid="unreachable-retry"]').trigger('click');

    await vi.waitFor(() => expect(route(wrapper)).toBe('login'));
  });

  it('shows the page also without a stored sign-in', async () => {
    fakeServices({ 'GET /api/v1/setup': () => Promise.reject(new TypeError('gone')) });

    const wrapper = await mountWithApp(App, { path: '/', guard: true });

    expect(route(wrapper)).toBe('unreachable');
  });

  // @scenario users > Server not reachable > Signing out during a renewal
  it('stays signed out if the answer of a renewal arrives after signing out', async () => {
    let release!: (answer: Response) => void;
    let renewing = false;
    const server = fakeFetch({
      'POST /api/v1/auth/login': () => json(tokens()),
      'POST /api/v1/auth/logout': () => new Response(null, { status: 204 }),
      'POST /api/v1/auth/refresh': () => {
        renewing = true;
        return new Promise<Response>((resolve) => (release = resolve));
      },
    });
    const storage = memoryStorage();
    const auth = new AuthSession(storage, { baseUrl: BASE, fetch: server.fetch });
    await auth.login('admin', 'secret');
    const renewal = auth.refresh().catch(() => undefined);
    await vi.waitFor(() => expect(renewing).toBe(true));

    await auth.logout();
    release(json(tokens()));
    await renewal;

    expect(auth.signedIn).toBe(false);
    // After a restart: a new session over the same storage.
    const restarted = new AuthSession(storage, { baseUrl: BASE, fetch: server.fetch });
    expect(await restarted.restore()).toBe('signed-out');
    expect(restarted.signedIn).toBe(false);
  });
});
