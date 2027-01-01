import { flushPromises } from '@vue/test-utils';
import { Screen } from 'quasar';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import App from '@/App.vue';

import { json, tokens } from './fakeServer';
import { fakeServices, mountWithApp } from './mount';

function labels(wrapper: Awaited<ReturnType<typeof mountWithApp>>): string[] {
  return wrapper.findAll('nav .sidebar__label').map((label) => label.text());
}

describe('MainLayout', () => {
  beforeEach(() => void fakeServices());

  it('shows the navigation in German by default', async () => {
    const wrapper = await mountWithApp(App);

    // Development builds (and tests) also show the demo list.
    expect(labels(wrapper)).toEqual(['Streaming', 'Lokal', 'Werke', 'Einstellungen', 'Demo-Liste']);
    expect(wrapper.find('nav').attributes('aria-label')).toBe('Hauptnavigation');
  });

  it('shows the navigation in English', async () => {
    const wrapper = await mountWithApp(App, { locale: 'en' });

    expect(labels(wrapper)).toEqual(['Streaming', 'Local', 'Works', 'Settings', 'Demo list']);
  });

  it('marks the current page as active and shows its header', async () => {
    const wrapper = await mountWithApp(App, { path: '/works' });

    expect(wrapper.find('.sidebar__link--active .sidebar__label').text()).toBe('Werke');
    expect(wrapper.find('h1').text()).toBe('Werke');
  });

  it('redirects the start page to the library', async () => {
    const wrapper = await mountWithApp(App, { path: '/' });

    expect(wrapper.router.currentRoute.value.path).toBe('/local/albums');
    expect(wrapper.find('.sidebar__link--active .sidebar__label').text()).toBe('Lokal');
    expect(wrapper.find('h1').text()).toBe('Alben');
  });

  it('shows the connection state as text, not only as colour', async () => {
    const wrapper = await mountWithApp(App);

    expect(wrapper.find('[role="status"]').text()).toBe('Nicht verbunden');
  });
});

describe('MainLayout on a narrow window', () => {
  const wide = window.innerWidth;
  beforeEach(() => {
    window.innerWidth = 390;
  });
  afterEach(async () => {
    window.innerWidth = wide;
    window.dispatchEvent(new Event('resize'));
    // Quasar follows with a timer, which must not fire after jsdom is gone.
    await vi.waitFor(() => expect(Screen.width).toBeGreaterThanOrEqual(wide));
    document.body.innerHTML = '';
  });

  async function narrow() {
    fakeServices(
      {
        'POST /api/v1/auth/refresh': () => json(tokens({ role: 'admin' })),
        'POST /api/v1/auth/logout': () => new Response(null, { status: 204 }),
      },
      { 'anthology.refreshToken': 'device-1.stored' },
    );
    const wrapper = await mountWithApp(App, { path: '/local', guard: true });
    window.dispatchEvent(new Event('resize'));
    await vi.waitFor(() => expect(wrapper.find('.phone-nav').exists()).toBe(true));
    return wrapper;
  }

  it('offers the views as tabs, with the rest and the account under "More"', async () => {
    const wrapper = await narrow();

    expect(wrapper.findAll('.phone-nav__label').map((label) => label.text())).toEqual([
      'Streaming',
      'Lokal',
      'Werke',
      'Einstellungen',
      'Mehr',
    ]);
    await wrapper.find('[data-testid="nav-more"]').trigger('click');
    await flushPromises();
    const menu = document.querySelector('[data-testid="nav-more-menu"]')!;
    expect(menu.textContent).toContain('Prüfliste');
    expect(menu.textContent).toContain('Konflikte');
    expect(menu.querySelector('[data-testid="nav-logout"]')).not.toBeNull();

    menu.querySelector<HTMLElement>('[data-testid="nav-logout"]')!.click();
    await vi.waitFor(() => expect(wrapper.router.currentRoute.value.name).toBe('login'));
  });
});
