import type { ClientMessage, PublisherRow, Schemas } from '@anthology/api-types';
import { DOMWrapper, flushPromises } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';

import App from '@/App.vue';

import { json, tokens } from './fakeServer';
import type { FakeSocket } from './fakeSocket';
import { welcome } from './fakeSocket';
import { fakeServices, mountWithApp } from './mount';

type Subscribe = Extract<ClientMessage, { type: 'subscribe' }>;
type Publisher = Schemas['PublisherOut'];
type Catalogue = Schemas['CatalogueOut'];
type Preview = Schemas['CataloguePreviewOut'];
type Routes = Parameters<typeof fakeServices>[0];

const BASE = '/api/v1/publishers';
const FILE = `${BASE}/p1/catalogue/files`;

const publisher = (overrides: Partial<Publisher> = {}): Publisher => ({
  id: 'p1',
  name: 'Band Archive',
  country: null,
  website: null,
  adapter_type: 'catalogue_file',
  adapter_config: {},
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
  key: ['band archive', 'p1'],
  name: 'Band Archive',
  country: null,
  website: null,
  adapter_type: 'catalogue_file',
  status: 'inactive',
  rate_limit_per_min: 6,
  last_queried_at: null,
  test_state: null,
  test_code: null,
  profile_ref: null,
  ...overrides,
});

const catalogue = (overrides: Partial<Catalogue> = {}): Catalogue => ({
  file_name: null,
  products: 0,
  imported_at: null,
  report: null,
  code: null,
  limit: null,
  job_id: null,
  ...overrides,
});

const imported = (overrides: Partial<Catalogue> = {}) =>
  catalogue({
    file_name: 'archive.csv',
    products: 2,
    imported_at: '2026-12-20T10:00:00+00:00',
    report: { rows: 2, no_title: { count: 0, rows: [] }, duplicate: { count: 0, rows: [] } },
    ...overrides,
  });

const ADAPTERS: Schemas['AdapterOut'][] = [
  { type: 'catalogue_file', reads_catalogue: true, fields: [] },
  {
    type: 'structured_data',
    reads_catalogue: false,
    fields: [{ name: 'search_url', kind: 'url_template', required: true, default: null }],
  },
];

const ROWS = [
  ['Music House', '', '', ''],
  ['Main Street 1', '', '', ''],
  ['Titel', 'Komponist', 'Arrangeur', 'Bestellnummer'],
  ['<b>Harbor</b> Lights', 'Ada Example', 'Ben Sample', '4711'],
];

const preview = (overrides: Partial<Preview> = {}): Preview => ({
  file_name: 'archive.xlsx',
  sheets: ['List', 'Old'],
  sheet: 'List',
  rows: ROWS,
  heading_row: 3,
  columns: { title: 0, composers: 1, arrangers: 2, order_number: 3 },
  ...overrides,
});

/** The settings page with a publisher that reads a catalogue; the handlers change `state`. */
async function page(state: { publisher?: Publisher; catalogue?: Catalogue } = {}, extra = {}) {
  const current = { publisher: publisher(), catalogue: catalogue(), ...state };
  const services = fakeServices(
    {
      'POST /api/v1/auth/refresh': () => json(tokens({ role: 'admin' })),
      [`GET ${BASE}/adapters`]: () => json(ADAPTERS),
      [`GET ${BASE}/p1`]: () => json(current.publisher),
      [`GET ${BASE}/p1/test`]: () => json(null),
      [`GET ${BASE}/p1/catalogue`]: () => json(current.catalogue),
      ...(extra as Routes),
    },
    { 'anthology.refreshToken': 'device-1.stored' },
  );
  const wrapper = await mountWithApp(App, { path: '/settings', guard: true });
  const socket = services.sockets.latest();
  socket.open();
  await vi.waitFor(() => expect(socket.last('hello')).toBeDefined());
  socket.receive(welcome());
  await flushPromises();
  mounted.push(wrapper);
  return { wrapper, socket, services, state: current };
}

const mounted: { unmount: () => void }[] = [];
afterEach(() => {
  mounted.splice(0).forEach((wrapper) => wrapper.unmount());
  document.body.innerHTML = '';
});

async function serve(socket: FakeSocket, stream: string, rows: object[]) {
  const subscription = () =>
    socket.sent.find(
      (message): message is Subscribe =>
        message.type === 'subscribe' && message.data.stream === stream,
    );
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
    data: { chunk: 0, start: 0, rows: rows as Record<string, unknown>[] },
  });
  await flushPromises();
}

type Page = Awaited<ReturnType<typeof page>>;

const find = (view: Page, id: string) => view.wrapper.find(`[data-testid="${id}"]`);
const shown = async (view: Page, id: string) => {
  await vi.waitFor(() => expect(find(view, id).exists()).toBe(true));
  return find(view, id);
};
/** In the dialog, which Quasar renders outside the app's element. */
const inDialog = (id: string) => {
  const element = document.body.querySelector(`[data-testid="${id}"]`);
  return element ? new DOMWrapper(element as HTMLElement) : null;
};
const dialogShown = async (id: string) => {
  await vi.waitFor(() => expect(inDialog(id)).not.toBeNull());
  return inDialog(id)!;
};

/** Chooses in a `q-select`, whose menu jsdom cannot open. */
function select(view: Page, id: string, value: unknown) {
  const inside = `[data-testid="${id}"]`;
  const component = view.wrapper.findAllComponents({ name: 'QSelect' }).find((entry) => {
    const element = entry.element as HTMLElement;
    return !!(element.closest(inside) ?? element.querySelector(inside));
  });
  component!.vm.$emit('update:modelValue', value);
}

async function open(view: Page) {
  await serve(view.socket, 'publishers.list', [row()]);
  await (await shown(view, 'publisher-Band Archive')).trigger('click');
  await shown(view, 'publisher-catalogue');
}

async function choose(view: Page, name = 'archive.xlsx') {
  const input = find(view, 'catalogue-file');
  const file = new File(['Titel\r\n'], name);
  Object.defineProperty(input.element, 'files', { value: [file], configurable: true });
  await input.trigger('change');
}

/** An upload, previews by the query and recorded import orders. */
function importing(previews: (query: URLSearchParams) => Preview = () => preview()) {
  const queries: string[] = [];
  const bodies: unknown[] = [];
  const routes: Routes = {
    [`POST ${FILE}`]: () => json({ upload: 'u1', file_name: 'archive.xlsx' }, 201),
    [`GET ${FILE}/u1`]: (request) => {
      const query = new URL(request.url).searchParams;
      queries.push(query.toString());
      return json(previews(query));
    },
    [`POST ${BASE}/p1/catalogue/import`]: async (request) => {
      bodies.push(await request.json());
      return json({ job_id: 'j1' }, 202);
    },
  };
  return { routes, queries, bodies };
}

const startButton = () => inDialog('catalogue-start')!.element as HTMLButtonElement;

describe('publishers with a catalogue file', () => {
  // @scenario publishers > Catalogue file > No file yet
  it('asks for a file before a test search and the activation', async () => {
    const view = await page();
    await open(view);

    expect(find(view, 'publisher-test-no-file').text()).toContain('Importiere zuerst eine Datei.');
    await find(view, 'publisher-test').find('input').setValue('Harbor');
    expect(find(view, 'publisher-test-start').attributes('disabled')).toBeDefined();
    await find(view, 'publisher-test').find('form').trigger('submit');
    await flushPromises();
    expect(view.services.server.calls).not.toContain(`POST ${BASE}/p1/test`);
    expect(find(view, 'publisher-obstacle').text()).toContain('Datei importiert');
    expect(find(view, 'publisher-activate').attributes('disabled')).toBeDefined();
    expect(find(view, 'catalogue-empty').exists()).toBe(true);
  });

  // @scenario publishers > Activation gate > Catalogue without terms
  it('activates without a confirmation of terms of use', async () => {
    const bodies: unknown[] = [];
    const view = await page(
      { catalogue: imported() },
      {
        [`GET ${BASE}/p1/test`]: () =>
          json({
            state: 'ok',
            code: null,
            detail: null,
            job_id: null,
            title: 'Harbor',
            person: null,
            config_version: 1,
            started_at: '2026-12-20T10:00:00+00:00',
            hits: [],
            requests: [],
          }),
        [`POST ${BASE}/p1/activate`]: async (request: Request) => {
          bodies.push(await request.json());
          view.state.publisher = publisher({ status: 'active', active: true });
          return json(view.state.publisher);
        },
      },
    );
    await open(view);

    await vi.waitFor(() => expect(find(view, 'publisher-obstacle').exists()).toBe(false));
    expect(find(view, 'publisher-terms').exists()).toBe(false);
    expect(find(view, 'publisher-test-no-file').exists()).toBe(false);
    await find(view, 'publisher-activate').trigger('click');

    await shown(view, 'publisher-deactivate');
    expect(bodies).toEqual([{ terms_confirmed: false }]);
  });

  it('saves a catalogue publisher without a website', async () => {
    const bodies: unknown[] = [];
    const view = await page(
      {},
      {
        [`POST ${BASE}`]: async (request: Request) => {
          bodies.push(await request.json());
          return json(publisher(), 201);
        },
      },
    );
    await serve(view.socket, 'publishers.list', []);
    await (await shown(view, 'publisher-add')).trigger('click');
    await shown(view, 'publisher-adapter');
    await vi.waitFor(() => expect(find(view, 'publisher-config-search_url').exists()).toBe(true));
    select(view, 'publisher-adapter', 'catalogue_file');
    await shown(view, 'publisher-file-adapter');
    // Nothing is requested, so there is no rate to choose.
    expect(find(view, 'publisher-rate').exists()).toBe(false);
    await find(view, 'publisher-editor').find('input').setValue('Band Archive');
    await find(view, 'publisher-editor').trigger('submit');

    await vi.waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]).toMatchObject({
      name: 'Band Archive',
      website: null,
      adapter_type: 'catalogue_file',
      adapter_config: {},
    });
  });

  // @scenario publishers > Catalogue import > Columns suggested
  it('shows the suggested heading row and columns with the first rows', async () => {
    const api = importing();
    const view = await page({}, api.routes);
    await open(view);
    await choose(view);

    const table = await dialogShown('catalogue-preview');
    expect(table.find('.import__heading-row').text()).toContain('Bestellnummer');
    expect(table.findAll('tbody tr')).toHaveLength(4);
    // Cells are text, never markup.
    expect(table.text()).toContain('<b>Harbor</b> Lights');
    expect(table.find('b').exists()).toBe(false);
    expect(table.findAll('thead th').map((cell) => cell.text())).toEqual([
      'Zeile',
      'ATitel',
      'BKomponist',
      'CArrangeur',
      'DBestellnummer',
    ]);
    expect(inDialog('catalogue-dialog')!.text()).toContain('Zeile 3: Titel');

    startButton().click();
    await vi.waitFor(() =>
      expect(api.bodies).toEqual([
        {
          upload: 'u1',
          sheet: 'List',
          heading_row: 3,
          columns: { title: 0, composers: 1, arrangers: 2, order_number: 3 },
        },
      ]),
    );
    await vi.waitFor(() => expect(inDialog('catalogue-dialog')).toBeNull());
  });

  it('asks for the heading row if none was recognised and follows the choices', async () => {
    const api = importing((query) =>
      query.get('heading_row')
        ? preview({ heading_row: Number(query.get('heading_row')), columns: { title: 0 } })
        : preview({ sheet: query.get('sheet') ?? 'List', heading_row: null, columns: {} }),
    );
    const view = await page({}, api.routes);
    await open(view);
    await choose(view);

    await dialogShown('catalogue-no-heading');
    expect(inDialog('catalogue-no-heading')!.text()).toContain('ergänze eine');
    expect(startButton().disabled).toBe(true);

    select(view, 'catalogue-sheet', 'Old');
    await vi.waitFor(() => expect(api.queries.at(-1)).toBe('sheet=Old'));
    await flushPromises();
    select(view, 'catalogue-heading', 3);
    await vi.waitFor(() => expect(api.queries.at(-1)).toBe('sheet=Old&heading_row=3'));
    await vi.waitFor(() => expect(startButton().disabled).toBe(false));

    // Without a title nothing can be imported.
    select(view, 'catalogue-column-title', null);
    await flushPromises();
    expect(startButton().disabled).toBe(true);
  });

  // @scenario publishers > Catalogue import > Unsupported file
  // @scenario publishers > Catalogue import > Too large
  it.each([
    [422, 'unsupported_file', 'Es können nur CSV- und Excel-Dateien'],
    [413, { code: 'file_too_large', limit: 20 * 1024 * 1024 }, 'größer als 20 MB'],
    [422, { code: 'unpacked_too_large', limit: 200 * 1024 * 1024 }, 'entpackte Datei'],
  ])('says why a file is refused (%i)', async (status, detail, text) => {
    const view = await page({}, { [`POST ${FILE}`]: () => json({ detail }, status) });
    await open(view);
    await choose(view, 'prices.pdf');

    expect((await shown(view, 'catalogue-refused')).text()).toContain(text);
    expect(inDialog('catalogue-dialog')).toBeNull();
  });

  // @scenario publishers > Catalogue import > Rows left out
  it('reports the rows taken over and left out', async () => {
    const view = await page({
      catalogue: imported({
        report: {
          rows: 2,
          no_title: { count: 1, rows: [3] },
          duplicate: { count: 25, rows: [4, 5] },
        },
      }),
    });
    await open(view);

    const facts = find(view, 'catalogue-facts').text();
    expect(facts).toContain('archive.csv');
    expect(facts).toContain('20.12.2026');
    expect(find(view, 'catalogue-report').text()).toContain('Übernommene Zeilen: 2');
    expect(find(view, 'catalogue-no_title').text()).toContain('Zeilen ohne Titel: 1 (Zeilen 3)');
    expect(find(view, 'catalogue-duplicate').text()).toContain(
      'Wiederholte Zeilen: 25 (Zeilen 4, 5, …)',
    );
  });

  // @scenario publishers > Catalogue import > Import fails
  it.each([
    ['no_products', null, 'Keine Zeile der Datei hat einen Titel.'],
    ['cancelled', null, 'abgebrochen'],
    ['unreadable_file', null, 'kann nicht gelesen werden'],
    ['too_many_rows', 100_000, 'mehr als 100.000 Zeilen'],
  ])('shows why the last import failed: %s', async (code, limit, text) => {
    const view = await page({ catalogue: imported({ code, limit }) });
    await open(view);

    expect(find(view, 'catalogue-failed').text()).toContain(text);
    // The previous catalogue is still there.
    expect(find(view, 'catalogue-facts').text()).toContain('archive.csv');
  });

  // @scenario publishers > Catalogue import > Import started twice
  it('offers no second import while one runs and reads the result when it ends', async () => {
    const view = await page({ catalogue: imported({ job_id: 'j1' }) });
    await open(view);

    expect(find(view, 'catalogue-import').attributes('disabled')).toBeDefined();
    expect(find(view, 'catalogue-running').exists()).toBe(true);

    view.state.catalogue = imported({ file_name: 'newer.csv' });
    await serve(view.socket, 'job.items', [
      {
        id: 'i1',
        key: [0],
        position: 0,
        title: 'Band Archive',
        status: 'done',
        progress: 1,
        outcome: null,
        message: 'done',
      },
    ]);

    await vi.waitFor(() => expect(find(view, 'catalogue-facts').text()).toContain('newer.csv'));
    expect(find(view, 'catalogue-running').exists()).toBe(false);
  });

  it('says in the dialog that an import is already running', async () => {
    const api = importing();
    api.routes[`POST ${BASE}/p1/catalogue/import`] = () => json({ detail: 'import_running' }, 409);
    const view = await page({}, api.routes);
    await open(view);
    await choose(view);
    await dialogShown('catalogue-preview');

    startButton().click();

    expect((await dialogShown('catalogue-dialog-error')).text()).toContain('läuft bereits');
  });

  // @scenario publishers > Catalogue file > Website needed
  it('shows that a queried adapter needs a website at the field', async () => {
    const view = await page(
      {},
      {
        [`POST ${BASE}`]: () =>
          json({ detail: { code: 'invalid_config', field: 'website', reason: 'required' } }, 422),
      },
    );
    await serve(view.socket, 'publishers.list', []);
    await (await shown(view, 'publisher-add')).trigger('click');
    await shown(view, 'publisher-config-search_url');
    const inputs = find(view, 'publisher-editor');
    await inputs.find('input').setValue('No Site');

    await inputs.trigger('submit');

    await vi.waitFor(() => expect(inputs.text()).toContain('Bitte ausfüllen'));
    expect(view.services.server.calls).not.toContain(`POST ${BASE}`);
  });
});
