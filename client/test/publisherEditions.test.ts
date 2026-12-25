import type { ClientMessage } from '@anthology/api-types';
import { flushPromises } from '@vue/test-utils';
import { afterEach, describe, expect, it, vi } from 'vitest';

import App from '@/App.vue';
import de from '@/i18n/de';
import en from '@/i18n/en';

import { json, tokens } from './fakeServer';
import type { FakeSocket } from './fakeSocket';
import { welcome } from './fakeSocket';
import { fakeServices, mountWithApp } from './mount';

type Subscribe = Extract<ClientMessage, { type: 'subscribe' }>;

const work = (id: string, title: string, overrides: Record<string, unknown> = {}) => ({
  id,
  key: [title.toLowerCase(), id],
  title,
  type: 'original',
  composers: ['Ola Nord'],
  arrangers: [],
  instrumentation: null,
  grade: null,
  duration_sec: null,
  ...overrides,
});

const medley = {
  ...work('m1', 'Nordlicht-Medley', {
    type: 'medley',
    composers: [],
    arrangers: ['Jacob de Haan'],
    grade: '3',
    instrumentation: 'Harmoniemusik',
    duration_sec: 510,
  }),
  key: ['m1'],
  credits: [{ person_id: 'p1', name: 'Jacob de Haan', role: 'arranger' }],
  iswc: null,
  mb_work_id: null,
  recording_count: 0,
  content_count: 2,
  container_count: 0,
};

interface Call {
  method: string;
  path: string;
  body: unknown;
}

async function setup(path: string, role = 'editor', answers: Record<string, () => Response> = {}) {
  const calls: Call[] = [];
  const record =
    (answer: () => Response = () => new Response(null, { status: 204 })) =>
    async (request: Request) => {
      const text = request.method === 'GET' ? '' : await request.text();
      calls.push({
        method: request.method,
        path: new URL(request.url).pathname,
        body: text ? JSON.parse(text) : null,
      });
      return answer();
    };
  const services = fakeServices(
    {
      'POST /api/v1/auth/refresh': () => json(tokens({ role })),
      'POST /api/v1/works/m1/publisher-search': record(
        answers['search'] ?? (() => json({ job_id: 'job-1' }, 202)),
      ),
      'DELETE /api/v1/works/m1/editions/e1': record(),
      'PUT /api/v1/works/m1/editions/e1': record(),
    },
    { 'anthology.refreshToken': 'device-1.stored' },
  );
  const wrapper = await mountWithApp(App, { path, guard: true });
  const socket = services.sockets.latest();
  socket.open();
  await vi.waitFor(() => expect(socket.last('hello')).toBeDefined());
  socket.receive(welcome());
  await flushPromises();
  return { wrapper, socket, calls };
}

function subscriptions(socket: FakeSocket, stream: string): Subscribe[] {
  return socket.sent.filter(
    (message): message is Subscribe =>
      message.type === 'subscribe' && message.data.stream === stream && message.data.end !== 0,
  );
}

async function serve(
  socket: FakeSocket,
  stream: string,
  rows: Record<string, unknown>[],
  counters: Record<string, number> = {},
) {
  await vi.waitFor(() => expect(subscriptions(socket, stream).length).toBeGreaterThan(0));
  for (const { sub } of subscriptions(socket, stream)) {
    socket.receive({ type: 'snapshot_meta', sub, seq: 1, data: { total: rows.length, counters } });
    if (rows.length) socket.receive({ type: 'chunk', sub, data: { chunk: 0, start: 0, rows } });
  }
  await flushPromises();
}

const sent = (calls: Call[], method: string, path: string) =>
  calls.filter((call) => call.method === method && call.path === path).map((call) => call.body);

afterEach(() => {
  document.body.innerHTML = '';
});

const edition = (overrides: Record<string, unknown> = {}) => ({
  id: 'e1',
  key: ['Nordverlag', 'Harbor Lights', 'e1'],
  publisher: 'Nordverlag',
  title: 'Harbor Lights',
  order_number: 'FP-001',
  ismn: '9790000000018',
  instrumentation: 'Concert Band',
  grade: '3',
  duration_sec: 270,
  link: 'https://publisher.example/products/1',
  fetched_at: '2026-10-23T10:00:00+00:00',
  ...overrides,
});

const searchRow = (publisher: string, overrides: Record<string, unknown> = {}) => ({
  id: publisher,
  key: [publisher.toLowerCase(), publisher],
  publisher,
  outcome: null,
  code: null,
  matches: null,
  searched_at: null,
  job_id: null,
  ...overrides,
});

async function workPage(
  role: string,
  editions: Record<string, unknown>[],
  searches: Record<string, unknown>[] = [],
) {
  const page = await setup('/works/m1', role);
  await serve(page.socket, 'works.work', [medley]);
  await serve(page.socket, 'publishers.editions', editions);
  if (role !== 'listener') await serve(page.socket, 'publishers.searches', searches);
  return page;
}

afterEach(() => {
  document.body.innerHTML = '';
});

describe('editions of a work', () => {
  // @scenario works > Editions on the work page > Edition shown
  it('shows a listener the editions with a link to the product page', async () => {
    const { wrapper } = await workPage('listener', [edition()]);

    const shown = wrapper.find('[data-testid="work-editions"]');
    for (const text of ['Nordverlag', 'Harbor Lights', 'FP-001', '3', 'Concert Band', '4:30']) {
      expect(shown.text()).toContain(text);
    }
    expect(shown.text()).toContain('9790000000018');
    const link = shown.find('a');
    expect(link.attributes('href')).toBe('https://publisher.example/products/1');
    expect(link.attributes('rel')).toBe('noopener noreferrer');
    expect(wrapper.find('[data-testid="edition-unlink"]').exists()).toBe(false);
  });

  it('never makes a link of another kind of address', async () => {
    const { wrapper } = await workPage('listener', [edition({ link: 'javascript:alert(1)' })]);

    expect(wrapper.find('[data-testid="work-editions"] a').exists()).toBe(false);
  });

  // @scenario works > Editions on the work page > No editions
  it('shows no section without an edition', async () => {
    const { wrapper } = await workPage('editor', []);

    expect(wrapper.find('[data-testid="work-title-heading"]').text()).toBe('Nordlicht-Medley');
    expect(wrapper.find('[data-testid="work-editions"]').exists()).toBe(false);
  });

  it('lets an editor unlink an edition and undo that', async () => {
    const { wrapper, socket, calls } = await workPage('editor', [edition()]);

    await wrapper.find('[data-testid="edition-unlink"]').trigger('click');
    await vi.waitFor(() =>
      expect(sent(calls, 'DELETE', '/api/v1/works/m1/editions/e1')).toHaveLength(1),
    );
    const [subscription] = subscriptions(socket, 'publishers.editions');
    socket.receive({
      type: 'delta',
      sub: subscription!.sub,
      seq: 2,
      data: { op: 'remove', id: 'e1', total: 0, counters: {} },
    });
    await flushPromises();
    // The section is hidden now; undoing is still offered.
    expect(wrapper.find('[data-testid="edition-removed"]').text()).toContain('Harbor Lights');
    await wrapper.find('[data-testid="edition-undo"]').trigger('click');
    await vi.waitFor(() =>
      expect(sent(calls, 'PUT', '/api/v1/works/m1/editions/e1')).toHaveLength(1),
    );
    await flushPromises();
    expect(wrapper.find('[data-testid="edition-removed"]').exists()).toBe(false);
  });
});

describe('searching publishers for a work', () => {
  it('starts a search and shows the outcome of each publisher', async () => {
    const { wrapper, calls } = await workPage(
      'editor',
      [],
      [
        searchRow('Nordverlag', {
          outcome: 'found',
          matches: 2,
          searched_at: '2026-10-23T10:00:00+00:00',
        }),
        searchRow('Südverlag', { outcome: 'failed', code: 'server_error' }),
        searchRow('Westverlag', { outcome: 'nothing_found', matches: 0 }),
        searchRow('Zuletzt', {}),
      ],
    );

    const outcomes = wrapper.findAll('[data-testid="search-outcome"]').map((row) => row.text());
    expect(outcomes[0]).toContain('2 Treffer');
    expect(outcomes[1]).toContain('Fehlgeschlagen: Die Website hat einen Serverfehler.');
    expect(outcomes[2]).toContain('Nichts gefunden');
    expect(outcomes[3]).toContain('Noch nicht gesucht');
    await wrapper.find('[data-testid="publisher-search-start"]').trigger('click');
    await vi.waitFor(() =>
      expect(sent(calls, 'POST', '/api/v1/works/m1/publisher-search')).toHaveLength(1),
    );
  });

  // @scenario publishers > Searching a work at publishers > Started twice
  it('shows the running search and starts no second one', async () => {
    const { wrapper, calls } = await workPage(
      'editor',
      [],
      [searchRow('Nordverlag', { job_id: 'job-1' })],
    );

    expect(wrapper.find('[data-testid="search-running"]').text()).toContain('Suche läuft');
    const button = wrapper.find('[data-testid="publisher-search-start"]');
    expect(button.attributes('disabled')).toBeDefined();
    await button.trigger('click');
    await flushPromises();
    expect(sent(calls, 'POST', '/api/v1/works/m1/publisher-search')).toHaveLength(0);
  });

  it('offers no search without an active publisher, and listeners ask for none', async () => {
    const editor = await workPage('editor', [], []);
    expect(editor.wrapper.find('[data-testid="work-publisher-search"]').exists()).toBe(false);
    editor.wrapper.unmount();

    const listener = await workPage('listener', []);
    expect(listener.wrapper.find('[data-testid="work-publisher-search"]').exists()).toBe(false);
    expect(subscriptions(listener.socket, 'publishers.searches')).toHaveLength(0);
  });

  it('has a text for every failure the server reports', () => {
    const codes = [
      'robots_disallowed',
      'robots_unreadable',
      'other_origin',
      'invalid_url',
      'refused_address',
      'compressed',
      'not_metadata',
      'too_large',
      'http_error',
      'server_error',
      'unreachable',
      'too_many_redirects',
      'overloaded',
      'too_slow',
      'page_unreadable',
      'no_catalogue',
      'not_queried',
      'model_missing',
      'model_unavailable',
      'model_rejected',
      'model_context',
      'model_unusable',
      'model_limit',
      'model_changed',
      'mining_reserved',
      'mining_unreadable',
      'no_model',
      'error',
    ];
    for (const messages of [de, en]) {
      expect(Object.keys(messages.publishers.workSearch.codes).sort()).toEqual([...codes].sort());
      // A test search meets the same, and may find no similar title.
      const tested = [...codes, 'no_similar_title'];
      for (const code of tested.filter((code) => code.match(/^(model|mining|no_)/))) {
        expect(messages.publishers.test.codes).toHaveProperty(code);
      }
    }
  });
});
