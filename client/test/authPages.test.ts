import { flushPromises } from '@vue/test-utils';
import { describe, expect, it, vi } from 'vitest';

import App from '@/App.vue';
import { CLOSE_TOKEN_EXPIRED } from '@/sync/connection';

import { json, tokens } from './fakeServer';
import { welcome } from './fakeSocket';
import { fakeServices, mountWithApp } from './mount';

async function fill(wrapper: Awaited<ReturnType<typeof mountWithApp>>, values: string[]) {
  const inputs = wrapper.findAll('input');
  for (const [index, value] of values.entries()) await inputs[index]!.setValue(value);
  await wrapper.find('form').trigger('submit');
  await flushPromises();
}

describe('authentication pages', () => {
  it('sends a fresh installation to the setup page', async () => {
    fakeServices({ 'GET /api/v1/setup': () => json({ required: true }) });

    const wrapper = await mountWithApp(App, { path: '/local', guard: true });

    expect(wrapper.router.currentRoute.value.name).toBe('setup');
    expect(wrapper.find('h1').text()).toBe('Anthology einrichten');
  });

  it('sends a signed-out user to the sign-in page and back after signing in', async () => {
    fakeServices({
      'GET /api/v1/setup': () => json({ required: false }),
      'POST /api/v1/auth/login': () => json(tokens()),
    });
    const wrapper = await mountWithApp(App, { path: '/works', guard: true });
    expect(wrapper.router.currentRoute.value.name).toBe('login');

    await fill(wrapper, ['admin', 'correct horse']);

    await vi.waitFor(() => expect(wrapper.router.currentRoute.value.path).toBe('/works'));
  });

  it('names no server in the web client, which was loaded from it', async () => {
    fakeServices({ 'GET /api/v1/setup': () => json({ required: false }) });

    const wrapper = await mountWithApp(App, { path: '/login', guard: true });

    expect(wrapper.text()).not.toContain('Server wechseln');
    expect(wrapper.find('[data-testid="current-server-change"]').exists()).toBe(false);
  });

  it('shows wrong credentials as an alert with text', async () => {
    fakeServices({
      'GET /api/v1/setup': () => json({ required: false }),
      'POST /api/v1/auth/login': () => json({ detail: 'invalid_credentials' }, 401),
    });
    const wrapper = await mountWithApp(App, { path: '/login', guard: true });

    await fill(wrapper, ['admin', 'wrong password']);

    expect(wrapper.find('[role="alert"]').text()).toContain(
      'Benutzername oder Passwort ist falsch.',
    );
    expect(wrapper.router.currentRoute.value.name).toBe('login');
  });

  it('creates the first account in the setup and opens the library', async () => {
    let body: Record<string, unknown> = {};
    fakeServices({
      'GET /api/v1/setup': () => json({ required: true }),
      'POST /api/v1/setup': async (request) => {
        body = (await request.json()) as Record<string, unknown>;
        return json(tokens(), 201);
      },
    });
    const wrapper = await mountWithApp(App, { path: '/setup', guard: true });

    await fill(wrapper, ['Lukas', 'lukas', 'correct horse']);

    expect(body).toMatchObject({ username: 'lukas', display_name: 'Lukas' });
    await vi.waitFor(() => expect(wrapper.router.currentRoute.value.path).toBe('/local/albums'));
  });

  // @scenario users > Authentication and devices > Device signed out while it is in use
  it('shows the sign-in page as soon as the device is signed out elsewhere', async () => {
    let revoked = false;
    const { sockets } = fakeServices(
      {
        'GET /api/v1/setup': () => json({ required: false }),
        'POST /api/v1/auth/login': () => json(tokens()),
        'POST /api/v1/auth/refresh': () =>
          revoked ? json({ detail: 'invalid_refresh_token' }, 401) : json(tokens()),
      },
      { 'anthology.refreshToken': 'device-1.stored' },
    );
    const wrapper = await mountWithApp(App, { path: '/settings?part=devices', guard: true });
    const route = wrapper.router.currentRoute;
    expect(route.value.name).toBe('settings');
    const socket = sockets.latest();
    socket.open();
    await flushPromises();
    socket.receive(welcome());
    await flushPromises();

    // What the server does when the device is signed out in "My devices" of another one.
    revoked = true;
    socket.serverClose(CLOSE_TOKEN_EXPIRED);

    await vi.waitFor(() => expect(route.value.name).toBe('login'));
    await vi.waitFor(() => expect(wrapper.find('.player-bar').exists()).toBe(false));
    await vi.waitFor(() => expect(wrapper.findAll('input')).toHaveLength(2));
    await fill(wrapper, ['admin', 'correct horse']);
    await vi.waitFor(() => expect(route.value.fullPath).toBe('/settings?part=devices'));
  });

  it('stays on its page while the server cannot be reached', async () => {
    let gone = false;
    const { session } = fakeServices(
      {
        'POST /api/v1/auth/refresh': () => {
          if (gone) throw new TypeError('no connection');
          return json(tokens());
        },
      },
      { 'anthology.refreshToken': 'device-1.stored' },
    );
    const wrapper = await mountWithApp(App, { path: '/settings', guard: true });

    gone = true;
    await expect(session.refresh()).rejects.toThrow('server_unreachable');
    await flushPromises();

    expect(wrapper.router.currentRoute.value.name).toBe('settings');
  });

  it('leaves the choice of the page to the menu when the user signs out', async () => {
    const { session } = fakeServices(
      {
        'GET /api/v1/setup': () => json({ required: false }),
        'POST /api/v1/auth/refresh': () => json(tokens()),
        'POST /api/v1/auth/logout': () => new Response(null, { status: 204 }),
      },
      { 'anthology.refreshToken': 'device-1.stored' },
    );
    const wrapper = await mountWithApp(App, { path: '/settings', guard: true });

    await session.logout();
    await flushPromises();

    // The menu that signs out chooses the page itself.
    expect(wrapper.router.currentRoute.value.name).toBe('settings');
  });

  it('restores a stored session without showing the sign-in page', async () => {
    fakeServices(
      { 'POST /api/v1/auth/refresh': () => json(tokens()) },
      { 'anthology.refreshToken': 'device-1.stored' },
    );

    const wrapper = await mountWithApp(App, { path: '/settings', guard: true });

    expect(wrapper.router.currentRoute.value.name).toBe('settings');
  });
});
