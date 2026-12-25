import type { PublisherRow, Schemas } from '@anthology/api-types';
import { DOMWrapper, flushPromises } from '@vue/test-utils';
import { QSelect } from 'quasar';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import App from '@/App.vue';
import { createAppI18n } from '@/i18n/setup';

import { json, tokens } from './fakeServer';
import { welcome } from './fakeSocket';
import { fakeServices, mountWithApp } from './mount';

type Publisher = Schemas['PublisherOut'];
type Comparison = Schemas['ProfileCompareOut'];
type Routes = Parameters<typeof fakeServices>[0];

const SITE = 'http://verlag.test';
const BASE = '/api/v1/publishers';
const ADDRESS = 'https://profiles.test/verlag.json?token=secret';

const publisher = (overrides: Partial<Publisher> = {}): Publisher => ({
  id: 'p1',
  name: 'Example Winds',
  country: 'CH',
  website: SITE,
  adapter_type: 'structured_data',
  adapter_config: { search_url: `${SITE}/search?q={query}` },
  rate_limit_per_min: 6,
  status: 'inactive',
  active: false,
  config_version: 1,
  terms_confirmed_by: null,
  terms_confirmed_at: null,
  last_queried_at: null,
  profile_ref: 'example-winds@1',
  profile_url: ADDRESS,
  ...overrides,
});

const row = (): PublisherRow => ({
  id: 'p1',
  key: ['example winds', 'p1'],
  name: 'Example Winds',
  country: 'CH',
  website: SITE,
  adapter_type: 'structured_data',
  status: 'inactive',
  rate_limit_per_min: 6,
  last_queried_at: null,
  test_state: null,
  test_code: null,
  profile_ref: 'example-winds@1',
});

const profileRead = (): Schemas['ProfileReadOut'] => ({
  document: '{"format":1}',
  url: ADDRESS,
  profile: {
    id: 'example-winds',
    version: 3,
    name: 'Example <b>Winds</b>',
    country: 'CH',
    website: SITE,
    adapter_type: 'my_shop',
    adapter_config: { search_url: `${SITE}/search?q={query}` },
    rate_limit_per_min: 12,
  },
  same_profile: ['Old Winds'],
  same_name: ['Example Winds'],
});

const comparison = (overrides: Partial<Comparison> = {}): Comparison => ({
  document: '{"version":2}',
  version: 2,
  current_version: 1,
  token: 't1',
  changes: [
    { field: 'rate_limit_per_min', current: 6, new: 10, conflict: false, take: true },
    {
      field: 'adapter_config.result_link',
      current: '.mine',
      new: null,
      conflict: true,
      take: false,
    },
  ],
  ...overrides,
});

const ADAPTERS: Schemas['AdapterOut'][] = [
  {
    type: 'my_shop',
    reads_catalogue: false,
    fields: [{ name: 'search_url', kind: 'url_template', required: true, default: null }],
  },
  {
    type: 'structured_data',
    reads_catalogue: false,
    fields: [
      { name: 'search_url', kind: 'url_template', required: true, default: null },
      { name: 'result_link', kind: 'selector', required: false, default: null },
    ],
  },
];

/** The settings page with one publisher that has a profile. */
async function page(extra: Routes = {}, rows: PublisherRow[] = [row()]) {
  const state = { publisher: publisher() };
  const bodies: unknown[] = [];
  const services = fakeServices(
    {
      'POST /api/v1/auth/refresh': () => json(tokens()),
      [`GET ${BASE}/adapters`]: () => json(ADAPTERS),
      [`GET ${BASE}/plugins`]: () => json([]),
      [`GET ${BASE}/p1`]: () => json(state.publisher),
      [`GET ${BASE}/p1/test`]: () => json(null),
      ...extra,
    },
    { 'anthology.refreshToken': 'device-1.stored' },
  );
  const wrapper = await mountWithApp(App, { path: '/settings', guard: true });
  app = wrapper;
  const socket = services.sockets.latest();
  socket.open();
  await vi.waitFor(() => expect(socket.last('hello')).toBeDefined());
  socket.receive(welcome());
  const subscription = () =>
    socket.sent.find(
      (message) => message.type === 'subscribe' && message.data.stream === 'publishers.list',
    ) as { sub: string } | undefined;
  await vi.waitFor(() => expect(subscription()).toBeDefined());
  const { sub } = subscription()!;
  socket.receive({
    type: 'snapshot_meta',
    sub,
    seq: 1,
    data: { total: rows.length, counters: {} },
  });
  socket.receive({
    type: 'chunk',
    sub,
    data: { chunk: 0, start: 0, rows: rows as unknown as Record<string, unknown>[] },
  });
  await flushPromises();
  return { wrapper, services, state, bodies };
}

type Page = Awaited<ReturnType<typeof page>>;

// The app is not attached to the document; dialogs are teleported to its body.
let app: Awaited<ReturnType<typeof mountWithApp>>;
const body = () => new DOMWrapper(document.body);
const find = (id: string) => {
  const inside = app.find(`[data-testid="${id}"]`);
  return inside.exists() ? inside : body().find(`[data-testid="${id}"]`);
};
const shown = async (id: string) => {
  await vi.waitFor(() => expect(find(id).exists()).toBe(true));
  return find(id);
};
const text = (id: string) => find(id).text();

async function chooseFile(id: string, content: string): Promise<void> {
  const element = (await shown(id)).element as HTMLInputElement;
  const file = new File([content], 'profile.json', { type: 'application/json' });
  Object.defineProperty(element, 'files', { value: [file], configurable: true });
  await find(id).trigger('change');
}

async function openPublisher(view: Page): Promise<void> {
  await view.wrapper.find('[data-testid="publisher-Example Winds"]').trigger('click');
  await shown('publisher-profile');
}

async function openUpdate(view: Page): Promise<void> {
  await openPublisher(view);
  await find('publisher-profile-look').trigger('click');
  await shown('publisher-update');
}

const radio = (id: string) => find(id).element as HTMLInputElement;

beforeEach(() => {
  document.body.innerHTML = '';
});

describe('publisher profiles', () => {
  it('fills the form of a new publisher from an address and saves it with the profile', async () => {
    const view = await page(
      {
        [`POST ${BASE}/profiles/read`]: async (request) => {
          view.bodies.push(await request.json());
          return json(profileRead());
        },
        [`POST ${BASE}`]: async (request) => {
          view.bodies.push(await request.json());
          return json(publisher(), 201);
        },
      },
      [],
    );
    await find('publisher-import').trigger('click');
    await find('publisher-import-url').setValue(ADDRESS);
    await find('publisher-import-form').find('form').trigger('submit');
    await shown('publisher-draft');

    expect(view.bodies[0]).toEqual({ url: ADDRESS });
    expect(text('publisher-draft')).toContain('example-winds, Version 3');
    const site = find('publisher-draft').find('a');
    expect(site.attributes('href')).toBe(SITE);
    expect(site.attributes('rel')).toBe('noopener noreferrer');
    expect(text('publisher-same-profile')).toContain('Old Winds');
    expect(text('publisher-same-name')).toContain('Example Winds');
    await shown('publisher-config-search_url');
    await find('publisher-editor').trigger('submit');
    await vi.waitFor(() => expect(view.bodies).toHaveLength(2));

    expect(view.bodies[1]).toEqual({
      name: 'Example <b>Winds</b>',
      country: 'CH',
      website: SITE,
      rate_limit_per_min: 12,
      adapter_type: 'my_shop',
      adapter_config: { search_url: `${SITE}/search?q={query}` },
      profile: { document: '{"format":1}', url: ADDRESS },
    });
  });

  // @scenario publishers > Publisher profiles > Invalid profile
  it('shows why a profile is refused and stores nothing', async () => {
    const answers = [
      'not_a_profile',
      { code: 'invalid_profile', field: 'search_url', reason: 'missing_placeholder' },
    ];
    const view = await page(
      { [`POST ${BASE}/profiles/read`]: () => json({ detail: answers.shift() }, 422) },
      [],
    );
    await find('publisher-import').trigger('click');

    await chooseFile('publisher-import-file', '{}');
    await vi.waitFor(() => expect(text('publisher-import-error')).toContain('kein Verlagsprofil'));
    await chooseFile('publisher-import-file', '{}');
    await vi.waitFor(() =>
      expect(text('publisher-import-error')).toContain('Such-URL: Der Platzhalter {query} fehlt.'),
    );

    expect(find('publisher-editor').exists()).toBe(false);
    expect(view.services.server.calls).not.toContain(`POST ${BASE}`);
  });

  // @scenario publishers > Publisher profiles > Adapter of the profile not installed
  it('names the adapter a profile misses', async () => {
    const view = await page(
      {
        [`POST ${BASE}/profiles/read`]: () =>
          json({ detail: { code: 'adapter_missing', adapter_type: 'shop_api' } }, 422),
      },
      [],
    );
    await find('publisher-import').trigger('click');

    await chooseFile('publisher-import-file', '{}');

    await vi.waitFor(() => expect(text('publisher-import-error')).toContain('„shop_api“'));
    expect(view.services.server.calls).not.toContain(`POST ${BASE}`);
  });

  it('does not read a file above the size limit', async () => {
    const view = await page({}, []);
    await find('publisher-import').trigger('click');

    await chooseFile('publisher-import-file', 'x'.repeat(70_000));

    await vi.waitFor(() => expect(text('publisher-import-error')).toContain('64 KB'));
    expect(view.services.server.calls).not.toContain(`POST ${BASE}/profiles/read`);
  });

  // @scenario publishers > Profile updates > Newer version at the address
  it('shows what a newer version at the address changes before applying it', async () => {
    const view = await page({
      [`POST ${BASE}/p1/profile/compare`]: async (request) => {
        view.bodies.push(await request.json());
        return json(comparison());
      },
    });
    await openUpdate(view);

    expect(view.bodies).toEqual([{ document: null }]);
    const rate = text('publisher-change-rate_limit_per_min');
    expect(rate).toContain('Anfragen pro Minute');
    expect(rate).toContain('6');
    expect(rate).toContain('10');
    expect(rate).not.toContain('Konflikt');
    const selector = text('publisher-change-adapter_config.result_link');
    expect(selector).toContain('Konflikt');
    expect(selector).toContain('.mine');
    expect(selector).toContain('nicht gesetzt');
    expect(radio('publisher-new-rate_limit_per_min').checked).toBe(true);
    expect(radio('publisher-current-adapter_config.result_link').checked).toBe(true);
    expect(find('publisher-update-needs-test').exists()).toBe(false);
    await find('publisher-new-adapter_config.result_link').setValue(true);
    expect(text('publisher-update-needs-test')).toContain('Testsuche');
    expect(view.services.server.calls).not.toContain(`POST ${BASE}/p1/profile/update`);
  });

  // @scenario publishers > Profile updates > Newer file
  it('shows the changes of a newer file in the same way and applies the chosen ones', async () => {
    const other: Comparison['changes'][number] = {
      field: 'adapter',
      current: { adapter_type: 'structured_data', adapter_config: { search_url: 'a' } },
      new: { adapter_type: 'my_shop', adapter_config: { search_url: 'b' } },
      conflict: false,
      take: true,
    };
    const website: Comparison['changes'][number] = {
      field: 'website',
      current: SITE,
      new: 'https://neu.test/',
      conflict: false,
      take: true,
    };
    const view = await page({
      [`POST ${BASE}/p1/profile/compare`]: async (request) => {
        view.bodies.push(await request.json());
        return json(comparison({ changes: [website, other] }));
      },
      [`POST ${BASE}/p1/profile/update`]: async (request) => {
        view.bodies.push(await request.json());
        view.state.publisher = publisher({ profile_ref: 'example-winds@2' });
        return json(view.state.publisher);
      },
    });
    await openPublisher(view);
    await chooseFile('publisher-profile-file', '{"version":2}');
    await shown('publisher-update');

    expect(view.bodies[0]).toEqual({ document: '{"version":2}' });
    expect(view.wrapper.findAll('[data-testid^="publisher-change-"]')).toHaveLength(0);
    expect(text('publisher-change-adapter')).toContain('my_shop');
    expect(text('publisher-change-adapter')).toContain('Strukturierte Daten');
    expect(text('publisher-update-needs-test')).toContain('erneut bestätigt');
    await find('publisher-update-apply').trigger('click');

    await vi.waitFor(() =>
      expect(text('publisher-profile-ref')).toContain('example-winds, Version 2'),
    );
    expect(view.bodies[1]).toEqual({
      document: '{"version":2}',
      token: 't1',
      take: ['website', 'adapter'],
    });
    expect(find('publisher-profile-applied').exists()).toBe(true);
  });

  // @scenario publishers > Profile updates > No newer version
  it('reports that there is no newer version and offers nothing to apply', async () => {
    const answers = [{ code: 'not_newer', version: 1 }, 'other_profile'];
    const view = await page({
      [`POST ${BASE}/p1/profile/compare`]: () => json({ detail: answers.shift() }, 409),
    });
    await openPublisher(view);

    await find('publisher-profile-look').trigger('click');
    await vi.waitFor(() =>
      expect(text('publisher-profile-error')).toContain('keine neuere Version'),
    );
    await chooseFile('publisher-profile-file', '{}');
    await vi.waitFor(() => expect(text('publisher-profile-error')).toContain('ein anderes Profil'));
    expect(find('publisher-update').exists()).toBe(false);
  });

  // @scenario publishers > Profile updates > Changed while the update was open
  it('asks to compare again when the publisher was changed meanwhile', async () => {
    const compared = [comparison(), comparison({ token: 't2' })];
    const view = await page({
      [`POST ${BASE}/p1/profile/compare`]: async (request) => {
        view.bodies.push(await request.json());
        return json(compared.shift());
      },
      [`POST ${BASE}/p1/profile/update`]: () => json({ detail: 'changed' }, 409),
    });
    await openUpdate(view);
    await find('publisher-update-apply').trigger('click');

    await vi.waitFor(() => expect(text('publisher-update-stale')).toContain('vergleiche erneut'));
    expect(find('publisher-update-apply').exists()).toBe(false);
    expect(find('publisher-profile-applied').exists()).toBe(false);
    await find('publisher-update-again').trigger('click');

    await vi.waitFor(() => expect(find('publisher-update-apply').exists()).toBe(true));
    expect(view.bodies[1]).toEqual({ document: '{"version":2}' });
    expect(find('publisher-update-stale').exists()).toBe(false);
  });

  it('keeps the update open and shows field and reason when it is refused', async () => {
    const answers = [
      { code: 'invalid_config', field: 'search_url', reason: 'other_origin' },
      { code: 'invalid_config', field: 'name', reason: 'duplicate_name' },
    ];
    const view = await page({
      [`POST ${BASE}/p1/profile/compare`]: () => json(comparison()),
      [`POST ${BASE}/p1/profile/update`]: () => json({ detail: answers.shift() }, 422),
    });
    await openUpdate(view);

    await find('publisher-update-apply').trigger('click');
    await vi.waitFor(() =>
      expect(text('publisher-update-error')).toContain(
        'Such-URL: Die Adresse gehört nicht zur Website des Verlags.',
      ),
    );
    await find('publisher-update-apply').trigger('click');
    await vi.waitFor(() =>
      expect(text('publisher-update-error')).toContain('Name: Diesen Namen gibt es schon.'),
    );
  });

  it('removes a profile after a confirmation', async () => {
    const view = await page({
      [`DELETE ${BASE}/p1/profile`]: () => {
        view.state.publisher = publisher({ profile_ref: null, profile_url: null });
        return json(view.state.publisher);
      },
    });
    await openPublisher(view);

    await find('publisher-profile-remove').trigger('click');
    await shown('publisher-profile-remove-confirm');
    expect(view.services.server.calls).not.toContain(`DELETE ${BASE}/p1/profile`);
    await find('publisher-profile-remove-confirm').trigger('click');

    await vi.waitFor(() => expect(find('publisher-profile').exists()).toBe(false));
    expect(find('publisher-editor').exists()).toBe(true);
  });

  it('offers to look for a newer version only with an address', async () => {
    const view = await page();
    view.state.publisher = publisher({ profile_url: null });
    await openPublisher(view);

    expect(find('publisher-profile-look').exists()).toBe(false);
    expect(find('publisher-profile-file').exists()).toBe(true);
  });

  // @scenario publishers > Code plugins > Plugin installed
  it('offers the adapter of a plugin and shows the plugins with version and license', async () => {
    await page({
      [`GET ${BASE}/plugins`]: () =>
        json([
          {
            name: 'my-shop',
            version: '1.2',
            license: 'Apache-2.0',
            adapters: ['my_shop'],
            state: 'loaded',
            reason: null,
          },
          {
            name: 'broken',
            version: null,
            license: null,
            adapters: [],
            state: 'failed',
            reason: 'import_error',
          },
        ]),
    });
    await shown('publisher-plugins');

    const [loaded, failed] = app.findAll('[data-testid="publisher-plugin"]');
    expect(loaded!.text()).toContain('my-shop');
    expect(loaded!.text()).toContain('1.2');
    expect(loaded!.text()).toContain('Apache-2.0');
    expect(loaded!.text()).toContain('Geladen');
    expect(failed!.text()).toContain('Fehlgeschlagen');
    expect(failed!.text()).toContain('Es kann nicht geladen werden.');
    await find('publisher-add').trigger('click');
    await shown('publisher-config-search_url');
    const adapters = app
      .findAllComponents(QSelect)
      .find((select) => select.props('label') === 'Adapter')!
      .props('options') as { value: string }[];
    expect(adapters.map((option) => option.value)).toContain('my_shop');
  });

  it('shows no plugin list without plugins', async () => {
    const view = await page();

    expect(view.services.server.calls).toContain(`GET ${BASE}/plugins`);
    expect(find('publisher-plugins').exists()).toBe(false);
  });

  it('has a text for every refusal in both languages', () => {
    const codes = [
      'not_a_profile',
      'unsupported_format',
      'too_large',
      'invalid_profile',
      'adapter_missing',
      'invalid_url',
      'https_required',
      'refused_address',
      'unreachable',
      'http_error',
      'too_many_redirects',
      'compressed',
      'no_profile',
      'no_address',
      'other_profile',
      'not_newer',
      'changed',
      'unknown_choice',
    ];
    for (const locale of ['de', 'en'] as const) {
      const { global } = createAppI18n(locale);
      for (const code of codes) {
        expect(global.te(`publishers.profile.errors.${code}`, locale), `${locale} ${code}`).toBe(
          true,
        );
      }
    }
  });
});
