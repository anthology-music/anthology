import { flushPromises } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';

import App from '@/App.vue';
import { setPlatform, webPlatform } from '@/platform/platform';
import { CLIENT_VERSION } from '@/version';

import { json, tokens } from './fakeServer';
import { welcome } from './fakeSocket';
import { fakeServices, mountWithApp } from './mount';

async function settings(version: string) {
  const services = fakeServices(
    {
      'POST /api/v1/auth/refresh': () => json(tokens({ role: 'listener' })),
      'GET /api/v1/about': () =>
        json({
          version,
          build_version: 'v0.1.0',
          build_commit: '0123456789abcdef0123',
          license: 'MIT',
          source: 'https://github.com/anthology-music/anthology',
          prerelease: true,
        }),
      'GET /api/v1/about/licenses': () =>
        new Response('# Third-Party Licenses\n\n| `fastapi` | MIT |', {
          headers: { 'Content-Type': 'text/markdown' },
        }),
    },
    { 'anthology.refreshToken': 'device-1.stored' },
  );
  const wrapper = await mountWithApp(App, { path: '/settings', guard: true });
  const socket = services.sockets.latest();
  socket.open();
  await vi.waitFor(() => expect(socket.last('hello')).toBeDefined());
  socket.receive(welcome());
  await flushPromises();
  return wrapper;
}

afterEach(() => {
  vi.unstubAllGlobals();
  setPlatform(webPlatform);
  document.body.innerHTML = '';
});

describe('about', () => {
  it('shows versions, the pre-release notice and the third-party licenses', async () => {
    const wrapper = await settings(CLIENT_VERSION);
    await vi.waitFor(() =>
      expect(wrapper.find('[data-testid="about-server"]').text()).toContain('v0.1.0'),
    );

    expect(wrapper.find('[data-testid="about-server"]').text()).toContain('0123456789ab');
    expect(wrapper.find('[data-testid="about-client"]').text()).toBe(CLIENT_VERSION);
    expect(wrapper.find('[data-testid="about-prerelease"]').text()).toContain('Vorabversion');
    await wrapper.find('[data-testid="about-licenses"]').trigger('click');
    await vi.waitFor(() =>
      expect(
        document.body.querySelector('[data-testid="about-licenses-dialog"]')?.textContent,
      ).toContain('# Third-Party Licenses'),
    );
  });

  it('shows the license texts that the app brings with it', async () => {
    const files: Record<string, string> = {
      '/licenses/LICENSE': 'MIT License of Anthology',
      '/licenses/THIRD_PARTY_NOTICES.txt': 'Apache License, Version 2.0',
    };
    const asked = fetch;
    vi.stubGlobal('fetch', (file: string, init?: RequestInit) =>
      file in files ? Promise.resolve(new Response(files[file])) : asked(file, init),
    );
    setPlatform({ ...webPlatform, appLicenses: 'vue', appLicenseFiles: Object.keys(files) });
    const wrapper = await settings(CLIENT_VERSION);

    await wrapper.find('[data-testid="about-licenses"]').trigger('click');

    await vi.waitFor(() => {
      const shown = document.body.querySelector('[data-testid="about-licenses-texts"]');
      expect(shown?.textContent).toContain('MIT License of Anthology');
      expect(shown?.textContent).toContain('Apache License, Version 2.0');
    });
  });

  it('says when the app is older or newer than the server', async () => {
    const wrapper = await settings('9.9.9');
    await vi.waitFor(() =>
      expect(wrapper.find('[data-testid="about-client"]').text()).toContain('neu laden'),
    );
  });
});
