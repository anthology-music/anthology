import type { ClientMessage, PublisherRow, Schemas } from '@anthology/api-types';
import { flushPromises } from '@vue/test-utils';
import { describe, expect, it, vi } from 'vitest';

import App from '@/App.vue';

import { json, tokens } from './fakeServer';
import type { FakeSocket } from './fakeSocket';
import { welcome } from './fakeSocket';
import { fakeServices, mountWithApp } from './mount';

type Subscribe = Extract<ClientMessage, { type: 'subscribe' }>;
type Publisher = Schemas['PublisherOut'];
type Result = Schemas['TestOut'];
type Routes = Parameters<typeof fakeServices>[0];

const SITE = 'http://verlag.test';
const BASE = '/api/v1/publishers';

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
  profile_ref: null,
  profile_url: null,
  ...overrides,
});

const row = (overrides: Partial<PublisherRow> = {}): PublisherRow => ({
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
  profile_ref: null,
  ...overrides,
});

const hit = (title: string, link: string | null): Schemas['HitOut'] => ({
  title,
  composers: ['Ada Example'],
  arrangers: ['Ben Sample'],
  original_title: null,
  instrumentation: 'Concert Band',
  grade: '3',
  duration_sec: 270,
  from_model: false,
  order_number: 'FP-001',
  ismn: null,
  iswc: null,
  link,
  excerpts: { composers: 'Ada Example' },
});

const result = (overrides: Partial<Result> = {}): Result => ({
  state: 'ok',
  code: null,
  detail: null,
  job_id: 'j1',
  title: 'Harbor',
  person: null,
  config_version: 1,
  started_at: '2026-12-20T10:00:00+00:00',
  hits: [hit('Harbor Lights', `${SITE}/products/1`), hit('Harbor March', 'javascript:alert(1)')],
  requests: [
    {
      url: `${SITE}/search?q=Harbor&key=…`,
      status: 200,
      outcome: 'page',
      reason: null,
      robots: 'allowed',
      cached: false,
    },
  ],
  ...overrides,
});

const ADAPTERS: Schemas['AdapterOut'][] = [
  {
    type: 'html_selectors',
    reads_catalogue: false,
    fields: [
      { name: 'search_url', kind: 'url_template', required: true, default: null },
      { name: 'item', kind: 'selector', required: true, default: null },
      { name: 'detail_grade', kind: 'selector', required: false, default: null },
      { name: 'plugin_option', kind: 'selector', required: false, default: null },
    ],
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

/** The settings page with a scripted publisher that the handlers change. */
async function page(role: 'admin' | 'editor' | 'listener' = 'admin', extra: Routes = {}) {
  const state = { publisher: publisher(), test: null as Result | null };
  const bodies: unknown[] = [];
  const services = fakeServices(
    {
      'POST /api/v1/auth/refresh': () => json(tokens({ role })),
      [`GET ${BASE}/adapters`]: () => json(ADAPTERS),
      [`GET ${BASE}/p1`]: () => json(state.publisher),
      [`GET ${BASE}/p1/test`]: () => json(state.test),
      ...extra,
    },
    { 'anthology.refreshToken': 'device-1.stored' },
  );
  const wrapper = await mountWithApp(App, { path: '/settings', guard: true });
  const socket = services.sockets.latest();
  socket.open();
  await vi.waitFor(() => expect(socket.last('hello')).toBeDefined());
  socket.receive(welcome());
  await flushPromises();
  return { wrapper, socket, services, state, bodies };
}

const subscriptionTo = (socket: FakeSocket, stream: string) =>
  socket.sent.find(
    (message): message is Subscribe =>
      message.type === 'subscribe' && message.data.stream === stream,
  );

async function serve(socket: FakeSocket, stream: string, rows: object[]) {
  await vi.waitFor(() => expect(subscriptionTo(socket, stream)).toBeDefined());
  const { sub } = subscriptionTo(socket, stream)!;
  socket.receive({
    type: 'snapshot_meta',
    sub,
    seq: 1,
    data: { total: rows.length, counters: {} },
  });
  socket.receive({
    type: 'chunk',
    sub,
    data: { chunk: 0, start: 0, rows: rows as Record<string, unknown>[] },
  });
  await flushPromises();
}

function change(socket: FakeSocket, changed: PublisherRow) {
  const { sub } = subscriptionTo(socket, 'publishers.list')!;
  const { id, key } = changed;
  socket.receive({
    type: 'delta',
    sub,
    seq: 2,
    data: { op: 'upsert', id, key, row: { ...changed }, total: 1 },
  });
}

type Page = Awaited<ReturnType<typeof page>>;

const find = (view: Page, id: string) => view.wrapper.find(`[data-testid="${id}"]`);
const shown = async (view: Page, id: string) => {
  await vi.waitFor(() => expect(find(view, id).exists()).toBe(true));
  return find(view, id);
};

async function open(view: Page, rows = [row()]) {
  await serve(view.socket, 'publishers.list', rows);
  await (await shown(view, 'publisher-Example Winds')).trigger('click');
  await shown(view, 'publisher-config-search_url');
}

const input = (view: Page, id: string) => {
  const element = find(view, id);
  return element.element.tagName === 'INPUT' ? element : element.find('input');
};

describe('publishers', () => {
  it('offers the section to admins only', async () => {
    for (const role of ['editor', 'listener'] as const) {
      const other = await page(role);
      expect(other.wrapper.find('#publishers-title').exists()).toBe(false);
      expect(subscriptionTo(other.socket, 'publishers.list')).toBeUndefined();
    }
    const admin = await page();
    await serve(admin.socket, 'publishers.list', []);
    expect(admin.wrapper.find('#publishers-title').text()).toContain('Verlage');
    expect(find(admin, 'publishers-empty').exists()).toBe(true);
  });

  it('adds a publisher with the fields of the chosen adapter', async () => {
    const view = await page('admin', {
      [`POST ${BASE}`]: async (request) => {
        view.bodies.push(await request.json());
        return view.bodies.length === 1
          ? json(
              {
                detail: {
                  code: 'invalid_config',
                  field: 'search_url',
                  reason: 'missing_placeholder',
                },
              },
              422,
            )
          : json(publisher(), 201);
      },
    });
    await serve(view.socket, 'publishers.list', []);
    await (await shown(view, 'publisher-add')).trigger('click');
    await shown(view, 'publisher-config-search_url');

    await input(view, 'publisher-name').setValue('Example Winds');
    await input(view, 'publisher-website').setValue(SITE);
    await input(view, 'publisher-config-search_url').setValue(`${SITE}/search`);
    await find(view, 'publisher-editor').trigger('submit');
    await vi.waitFor(() =>
      expect(find(view, 'publisher-editor').text()).toContain('Der Platzhalter {query} fehlt.'),
    );

    await input(view, 'publisher-config-search_url').setValue(`${SITE}/search?q={query}`);
    await find(view, 'publisher-editor').trigger('submit');
    await vi.waitFor(() => expect(view.bodies).toHaveLength(2));

    // Without the empty field, and with the website beside the configuration.
    expect(view.bodies[1]).toEqual({
      name: 'Example Winds',
      country: null,
      website: SITE,
      rate_limit_per_min: 6,
      adapter_type: 'structured_data',
      adapter_config: { search_url: `${SITE}/search?q={query}` },
    });
    await shown(view, 'publisher-panel');
  });

  it('labels the fields it knows and shows the others by name', async () => {
    const view = await page();
    view.state.publisher = publisher({ adapter_type: 'html_selectors' });
    await open(view);

    const editor = find(view, 'publisher-editor').text();
    expect(editor).toContain('Produktseite: Schwierigkeitsgrad');
    expect(editor).toContain('plugin_option');
    expect(editor).toContain('mit @Attribut wird ein Attribut gelesen');
  });

  it('sends website and configuration together and shows a duplicate name at the field', async () => {
    const view = await page('admin', {
      [`PATCH ${BASE}/p1`]: async (request) => {
        view.bodies.push(await request.json());
        return json({ detail: 'duplicate_name' }, 409);
      },
    });
    await open(view);

    await input(view, 'publisher-website').setValue('http://neu.test');
    await input(view, 'publisher-config-search_url').setValue('http://neu.test/s?q={query}');
    await find(view, 'publisher-editor').trigger('submit');

    await vi.waitFor(() =>
      expect(find(view, 'publisher-editor').text()).toContain('Diesen Namen gibt es schon.'),
    );
    expect(view.bodies[0]).toMatchObject({
      website: 'http://neu.test',
      adapter_type: 'structured_data',
      adapter_config: { search_url: 'http://neu.test/s?q={query}' },
    });
  });

  // @scenario publishers > Publisher registry > Test search
  it('shows the hits and requests of a test search before the activation', async () => {
    const view = await page('admin', {
      [`POST ${BASE}/p1/test`]: async (request) => {
        view.bodies.push(await request.json());
        view.state.test = result({ state: 'running', hits: [], requests: [] });
        return json(view.state.test, 202);
      },
    });
    await open(view);
    expect(find(view, 'publisher-activate').attributes('disabled')).toBeDefined();
    expect(find(view, 'publisher-obstacle').text()).toContain('erfolgreiche Testsuche');

    await input(view, 'publisher-test-query').setValue('Harbor');
    await find(view, 'publisher-test').find('form').trigger('submit');
    await vi.waitFor(() => expect(view.bodies).toEqual([{ title: 'Harbor', person: null }]));
    await serve(view.socket, 'job.items', [
      {
        id: 'i1',
        key: [0],
        position: 0,
        title: 'Example Winds',
        status: 'running',
        progress: 0.4,
        outcome: null,
        message: 'waiting',
      },
    ]);
    const progress = await shown(view, 'publisher-test-progress');
    expect(progress.text()).toContain('40%');
    expect(progress.text()).toContain('Wartet');

    // The test ends: the row changes and the result is read again.
    view.state.test = result();
    change(view.socket, row({ test_state: 'ok' }));
    await vi.waitFor(() =>
      expect(view.wrapper.findAll('[data-testid="publisher-hit"]')).toHaveLength(2),
    );

    const [first, second] = view.wrapper.findAll('[data-testid="publisher-hit"]');
    expect(first!.text()).toContain('Harbor Lights');
    expect(first!.text()).toContain('Ben Sample');
    expect(first!.text()).toContain('4:30');
    const link = first!.find('a');
    expect(link.attributes('href')).toBe(`${SITE}/products/1`);
    expect(link.attributes('rel')).toBe('noopener noreferrer');
    // A script address is never a link.
    expect(second!.find('a').exists()).toBe(false);
    const request = find(view, 'publisher-request').text();
    expect(request).toContain('key=…');
    expect(request).toContain('200');
    expect(request).toContain('robots.txt erlaubt');
    expect(find(view, 'publisher-test-progress').exists()).toBe(false);
  });

  it('gives the reason of a failed test search', async () => {
    const view = await page();
    view.state.test = result({
      state: 'failed',
      code: 'refused_address',
      detail: 'intern.test',
      hits: [],
      config_version: 0,
    });
    await open(view);

    const state = (await shown(view, 'publisher-test-state')).text();
    expect(state).toContain('fehlgeschlagen');
    expect(state).toContain('interne Adresse');
    expect(state).toContain('intern.test');
    expect(find(view, 'publisher-test-outdated').exists()).toBe(true);
  });

  it('activates after the terms are confirmed and deactivates again', async () => {
    const view = await page('admin', {
      [`POST ${BASE}/p1/activate`]: async (request) => {
        view.bodies.push(await request.json());
        view.state.publisher = publisher({
          status: 'active',
          active: true,
          terms_confirmed_at: '2026-12-20T10:00:00+00:00',
        });
        return json(view.state.publisher);
      },
      [`POST ${BASE}/p1/deactivate`]: () => {
        view.state.publisher = { ...view.state.publisher, status: 'inactive', active: false };
        return json(view.state.publisher);
      },
    });
    view.state.test = result();
    await open(view);
    const button = () => find(view, 'publisher-activate');
    await vi.waitFor(() => expect(find(view, 'publisher-obstacle').exists()).toBe(false));
    expect(button().attributes('disabled')).toBeDefined();

    await find(view, 'publisher-terms').trigger('click');
    expect(button().attributes('disabled')).toBeUndefined();
    await button().trigger('click');
    await shown(view, 'publisher-deactivate');
    expect(view.bodies).toEqual([{ terms_confirmed: true }]);
    expect(find(view, 'publisher-activation-state').text()).toContain('Aktiv');

    await find(view, 'publisher-deactivate').trigger('click');
    await shown(view, 'publisher-activate');
    // The stored confirmation counts: no new check mark.
    expect(find(view, 'publisher-terms').exists()).toBe(false);
    expect(button().attributes('disabled')).toBeUndefined();
  });

  it('says before deleting that editions stay and suggestions are closed', async () => {
    const view = await page();
    await open(view);
    await (await shown(view, 'publisher-delete')).trigger('click');
    await flushPromises();

    expect(document.body.textContent).toContain('Ausgaben von Werken bleiben');
    expect(document.body.textContent).toContain('offenen Vorschläge');
  });

  it('shows a publisher without its adapter as unavailable', async () => {
    const view = await page();
    view.state.publisher = publisher({ adapter_type: 'gone', status: 'unavailable' });
    view.state.test = result();
    await serve(view.socket, 'publishers.list', [
      row({ adapter_type: 'gone', status: 'unavailable' }),
    ]);
    const entry = await shown(view, 'publisher-Example Winds');
    expect(entry.text()).toContain('Nicht verfügbar');
    await entry.trigger('click');
    await shown(view, 'publisher-test');

    await input(view, 'publisher-test-query').setValue('Harbor');
    expect((await shown(view, 'publisher-test-start')).attributes('disabled')).toBeDefined();
    expect(find(view, 'publisher-activate').attributes('disabled')).toBeDefined();
    expect(find(view, 'publisher-obstacle').text()).toContain('nicht installiert');
  });
});

describe('publishers read by a language model', () => {
  // The server's list decides which adapters need the model, not their names.
  const READER = 'shop_reader';
  const adapters: Schemas['AdapterOut'][] = [
    ...ADAPTERS,
    {
      type: READER,
      reads_catalogue: false,
      fields: [{ name: 'search_url', kind: 'url_template', required: true, default: null }],
    },
  ];
  const configured = { name: 'qwen', host: 'modelbox:11434' };

  async function modelPage(
    model: typeof configured | null,
    overrides: Partial<Publisher> = {},
    extra: Routes = {},
  ) {
    const view = await page('admin', {
      [`GET ${BASE}/adapters`]: () =>
        json(model ? adapters : adapters.filter((entry) => entry.type !== READER)),
      [`GET ${BASE}/language-model`]: () => json({ model, adapters: [READER] }),
      ...extra,
    });
    view.state.publisher = publisher({ adapter_type: READER, ...overrides });
    return view;
  }

  // @scenario publishers > Language model of the installation > Self-hosted model
  it('offers the adapter and names the model and its host in the form', async () => {
    const view = await modelPage(configured, { adapter_type: 'structured_data' });
    await open(view);
    expect(find(view, 'publisher-read-by').exists()).toBe(false);

    const select = view.wrapper.findAllComponents({ name: 'QSelect' }).find((entry) => {
      const element = entry.element as HTMLElement;
      const inside = '[data-testid="publisher-adapter"]';
      return !!(element.closest(inside) ?? element.querySelector(inside));
    })!;
    const offered = (select.props('options') as { value: string }[]).map((o) => o.value);
    expect(offered).toContain(READER);
    select.vm.$emit('update:modelValue', READER);
    await flushPromises();

    expect(find(view, 'publisher-read-by').text()).toBe('Gelesen von qwen auf modelbox:11434');
  });

  it('names model and host where the publisher is activated', async () => {
    const view = await modelPage(configured);
    view.state.test = result({ hits: [{ ...hit('Harbor Lights', null), from_model: true }] });
    await open(view);

    expect(find(view, 'publisher-hit-model').text()).toBe('Vom Sprachmodell gelesen');
    expect(find(view, 'publisher-activation-model').text()).toContain(
      'Der Text der Seiten dieses Verlags wird an das Sprachmodell qwen auf modelbox:11434',
    );
    expect(find(view, 'publisher-terms').text()).toContain('an qwen auf modelbox:11434 zu geben');
    expect(find(view, 'publisher-activate').attributes('disabled')).toBeDefined();
  });

  it('shows a publisher whose model is gone as such', async () => {
    const view = await modelPage(null, { status: 'unavailable' });
    view.state.test = result();
    await serve(view.socket, 'publishers.list', [
      row({ adapter_type: READER, status: 'unavailable' }),
    ]);
    expect((await shown(view, 'publisher-model-missing')).text()).toBe(
      'Kein Sprachmodell konfiguriert',
    );
    await find(view, 'publisher-Example Winds').trigger('click');

    expect((await shown(view, 'publisher-unavailable')).text()).toContain(
      'Kein Sprachmodell konfiguriert',
    );
    expect(find(view, 'publisher-unavailable').text()).not.toContain('nicht installiert');
    expect(find(view, 'publisher-test-no-model').text()).toContain('Kein Sprachmodell');
    expect(find(view, 'publisher-test-start').attributes('disabled')).toBeDefined();
    expect(find(view, 'publisher-obstacle').text()).toBe('Kein Sprachmodell konfiguriert.');
    expect(find(view, 'publisher-activate').attributes('disabled')).toBeDefined();
  });

  it('says why a profile that needs a model cannot be imported', async () => {
    const view = await modelPage(
      null,
      {},
      {
        [`POST ${BASE}/profiles/read`]: () =>
          json({ detail: { code: 'model_missing', adapter_type: READER } }, 422),
      },
    );
    await serve(view.socket, 'publishers.list', []);
    await (await shown(view, 'publisher-import')).trigger('click');
    await input(view, 'publisher-import-url').setValue('https://profiles.test/p.json');
    await find(view, 'publisher-import-form').find('form').trigger('submit');

    expect((await shown(view, 'publisher-import-error')).text()).toContain(
      'Das Profil braucht ein Sprachmodell, und keines ist konfiguriert.',
    );
  });

  // @scenario publishers > Test search with a language model > Only other titles
  it('tells the admin to search for a title the publisher has', async () => {
    const view = await modelPage(configured);
    view.state.test = result({
      state: 'nothing_found',
      code: 'no_similar_title',
      hits: [{ ...hit('Quiet Meadow', null), excerpts: {} }],
    });
    await open(view);

    const state = find(view, 'publisher-test-state').text();
    expect(state).toContain('nichts gefunden');
    expect(state).toContain('Suche nach einem Titel, den der Verlag führt.');
    expect(find(view, 'publisher-obstacle').text()).toContain('erfolgreiche Testsuche');
    expect(find(view, 'publisher-activate').attributes('disabled')).toBeDefined();
  });
});
