/**
 * Screenshots of the manual (ADR 0023): a walkthrough against the end-to-end server, once to
 * prepare the data (setup, imports, an order, a cover, a playlist, plays), then once per interface
 * language. Each screenshot has a stable name: manual/public/screenshots/<language>/<name>.png,
 * shown by <Screenshot name="…" />. Only generated data appears (library generator, tones,
 * generated cover).
 */
import { mkdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import {
  type Browser,
  type BrowserContextOptions,
  devices,
  expect,
  type Page,
  test,
} from '@playwright/test';

const ADMIN = { name: 'Lukas', username: 'lukas', password: 'correct horse battery' };
const OUT = fileURLToPath(new URL('../public/screenshots/', import.meta.url));
const FAKE_RAUMFELD = `http://127.0.0.1:${process.env.ANTHOLOGY_E2E_FAKE_RAUMFELD_PORT ?? 8431}`;
const SERVER = `http://localhost:${process.env.ANTHOLOGY_E2E_SERVER_PORT ?? 8490}`;
const FAKE_PUBLISHER = `http://127.0.0.1:${process.env.ANTHOLOGY_E2E_FAKE_PUBLISHER_PORT ?? 8432}`;
const LANGUAGES = ['en', 'de'] as const;
type Language = (typeof LANGUAGES)[number];

test.describe.configure({ mode: 'serial' });

let release = '';
let medley = '';
let harbor = '';

async function shoot(page: Page, language: Language, name: string): Promise<void> {
  mkdirSync(`${OUT}${language}`, { recursive: true });
  // Let lazy images and animations settle.
  await page.waitForLoadState('networkidle').catch(() => undefined);
  await page.waitForTimeout(300);
  await page.screenshot({ path: `${OUT}${language}/${name}.png` });
}

/** A band's list of its sheet music (generated). */
const CATALOGUE = Buffer.from(
  [
    'Titel;Komponist;Arrangeur;Bestellnummer;Grad',
    'Morning Ferry;Ada Example;Ben Sample;BA-1;2',
    'Paper Kites;Ada Example;Cleo Sample;BA-2;4',
    'Evening Tide;Ada Example;Ben Sample;BA-3;3',
  ].join('\r\n'),
);

/** A publisher profile for the fake publisher site. */
function publisherProfile(version: number, name: string, rate: number, language = ''): string {
  return JSON.stringify({
    format: 1,
    id: name.toLowerCase().replaceAll(' ', '-'),
    version,
    name,
    country: 'CH',
    website: FAKE_PUBLISHER,
    adapter_type: 'structured_data',
    adapter_config: { search_url: `${FAKE_PUBLISHER}/search?q={query}${language}` },
    rate_limit_per_min: rate,
  });
}

function profileFile(document: string) {
  return { name: 'profile.json', mimeType: 'application/json', buffer: Buffer.from(document) };
}

async function signIn(page: Page): Promise<void> {
  await page.goto('/login');
  await page.locator('input[autocomplete="username"]').fill(ADMIN.username);
  await page.locator('input[type="password"]').fill(ADMIN.password);
  await page.locator('button[type="submit"]').click();
  await expect(page).toHaveURL(/\/local\/albums$/);
}

async function inLanguage(
  browser: Browser,
  language: Language,
  options: BrowserContextOptions = {},
): Promise<Page> {
  const context = await browser.newContext({
    viewport: { width: 1280, height: 800 },
    colorScheme: 'dark',
    locale: language === 'de' ? 'de-CH' : 'en-GB',
    ...options,
  });
  await context.addInitScript((value) => {
    globalThis.localStorage.setItem('anthology.language', value);
  }, language);
  return context.newPage();
}

/** A generated cover: a gradient with circles, drawn in the browser. */
async function generatedCover(page: Page): Promise<Buffer> {
  const data = await page.evaluate(() => {
    const canvas = document.createElement('canvas');
    canvas.width = canvas.height = 600;
    const context = canvas.getContext('2d')!;
    const gradient = context.createLinearGradient(0, 0, 600, 600);
    gradient.addColorStop(0, '#1d3557');
    gradient.addColorStop(1, '#e76f51');
    context.fillStyle = gradient;
    context.fillRect(0, 0, 600, 600);
    for (let index = 0; index < 6; index += 1) {
      context.beginPath();
      context.arc(300, 300, 40 + index * 45, 0, Math.PI * 2);
      context.strokeStyle = `rgba(255, 255, 255, ${0.5 - index * 0.07})`;
      context.lineWidth = 8;
      context.stroke();
    }
    return canvas.toDataURL('image/png').split(',')[1]!;
  });
  return Buffer.from(data, 'base64');
}

test('prepare: setup, imports, an order, a cover, a playlist and plays', async ({ page }) => {
  await page.goto('/');
  await expect(page).toHaveURL(/\/setup$/);
  await page.getByLabel('Anzeigename').fill(ADMIN.name);
  await page.getByLabel('Benutzername').fill(ADMIN.username);
  await page.getByLabel('Passwort').fill(ADMIN.password);
  await page.getByRole('button', { name: 'Konto anlegen' }).click();
  await expect(page).toHaveURL(/\/local\/albums$/);

  // Two folder imports: the album, and a remaster that the review list asks about.
  for (const folder of ['Kassette 1985', 'Remaster 1999']) {
    await page.goto('/streaming');
    await page.getByTestId('import-folder').click();
    const dialog = page.getByTestId('import-dialog');
    await dialog.getByRole('button', { name: 'imports öffnen' }).click();
    await dialog.getByRole('button', { name: `${folder} öffnen` }).click();
    await dialog.getByTestId('import-scan').click();
    await page.getByTestId('import-confirm').click({ timeout: 30_000 });
    await expect(page.getByTestId('import-status').first()).toContainText('Fertig', {
      timeout: 30_000,
    });
  }

  // An order from the fake source service.
  await page.getByTestId('source-query').fill('https://fake.example/album/2');
  await page.getByTestId('source-submit').click();
  await expect(page.getByTestId('resolved')).toContainText('Bergwind');
  await page.getByTestId('source-order').click();
  await expect(
    page.locator('[data-testid^="order-"]').filter({ hasText: 'Bergwind' }).first(),
  ).toContainText('Fertig', { timeout: 90_000 });

  // A cover, a favorite, a shared playlist with the album, and plays for the history.
  await page.goto('/local/albums');
  const kassette = page.locator('[data-testid^="release-"]').filter({ hasText: 'Kassette 1985' });
  release = (await kassette.first().getAttribute('data-testid'))!.replace('release-', '');
  await kassette.first().click();
  await page.getByTestId('cover-upload').setInputFiles({
    name: 'cover.png',
    mimeType: 'image/png',
    buffer: await generatedCover(page),
  });
  await expect(page.getByTestId('album-cover').locator('img')).toBeVisible();
  await page.getByTestId(`favorite-release-${release}`).click();
  await page.getByTestId('release-to-playlist').click();
  await page.getByTestId('add-to-new-name').fill('Sommerabend');
  await page.getByTestId('add-to-new').click();
  await expect(page.getByTestId('playlist-message')).toContainText('Sommerabend');
  await page.getByTestId('play-release').click();
  await expect(page.getByTestId('player-title')).toHaveText('Frühling');
  // The first track (8 s) counts after half of it.
  await page.waitForTimeout(6_000);
  await page.getByTestId('player-next').click();
  await page.waitForTimeout(5_000);
  await page.getByTestId('player-toggle').click();

  // Works: two originals by a composer and a medley of them, arranged for wind band.
  const login = await page.request.post(`${SERVER}/api/v1/auth/login`, {
    data: {
      username: ADMIN.username,
      password: ADMIN.password,
      device: { name: 'Walkthrough', type: 'web' },
    },
  });
  const headers = { Authorization: `Bearer ${(await login.json()).access_token}` };
  const createWork = async (data: Record<string, unknown>) =>
    (await (await page.request.post(`${SERVER}/api/v1/works`, { headers, data })).json())
      .id as string;
  const composer = [{ role: 'composer', name: 'Ola Nord' }];
  const spring = await createWork({ title: 'Frühling', credits: composer });
  const winter = await createWork({ title: 'Winter', credits: composer });
  medley = await createWork({
    title: 'Jahreszeiten-Medley',
    type: 'medley',
    grade: '3',
    instrumentation: 'Harmoniemusik',
    duration_sec: 510,
    credits: [{ role: 'arranger', name: 'Jacob de Haan' }],
  });
  for (const target of [spring, winter]) {
    await page.request.post(`${SERVER}/api/v1/works/${medley}/relations`, {
      headers,
      data: { target_id: target, type: 'medley_contains' },
    });
  }
  // A publisher: the fake publisher site, tested and activated.
  const publisher = (await (
    await page.request.post(`${SERVER}/api/v1/publishers`, {
      headers,
      data: {
        name: 'Example Winds',
        country: 'CH',
        website: FAKE_PUBLISHER,
        adapter_type: 'structured_data',
        adapter_config: { search_url: `${FAKE_PUBLISHER}/search?q={query}` },
        rate_limit_per_min: 60,
      },
    })
  ).json()) as { id: string };
  const registry = `${SERVER}/api/v1/publishers/${publisher.id}`;
  await page.request.post(`${registry}/test`, { headers, data: { title: 'Harbor' } });
  await expect
    .poll(
      async () => (await (await page.request.get(`${registry}/test`, { headers })).json()).state,
      {
        timeout: 30_000,
      },
    )
    .toBe('ok');
  const activated = await page.request.post(`${registry}/activate`, {
    headers,
    data: { terms_confirmed: true },
  });
  expect(activated.ok()).toBe(true);

  // A publisher imported from a profile, for the update of the profile.
  await page.request.post(`${SERVER}/api/v1/publishers`, {
    headers,
    data: {
      name: 'Harbor Editions',
      country: 'CH',
      website: FAKE_PUBLISHER,
      adapter_type: 'structured_data',
      adapter_config: { search_url: `${FAKE_PUBLISHER}/search?q={query}` },
      rate_limit_per_min: 6,
      profile: { document: publisherProfile(1, 'Harbor Editions', 6) },
    },
  });

  // A publisher whose pages the (fake) language model reads: tested, not activated.
  const plain = (await (
    await page.request.post(`${SERVER}/api/v1/publishers`, {
      headers,
      data: {
        name: 'Plain Winds',
        country: 'CH',
        website: FAKE_PUBLISHER,
        adapter_type: 'language_model',
        adapter_config: { search_url: `${FAKE_PUBLISHER}/search?q={query}&kind=labelled` },
        rate_limit_per_min: 60,
      },
    })
  ).json()) as { id: string };
  const plainTest = `${SERVER}/api/v1/publishers/${plain.id}/test`;
  await page.request.post(plainTest, { headers, data: { title: 'Harbor' } });
  await expect
    .poll(async () => (await (await page.request.get(plainTest, { headers })).json()).state, {
      timeout: 30_000,
    })
    .toBe('ok');

  // A band's own list as a catalogue file: imported, not activated.
  const archive = (await (
    await page.request.post(`${SERVER}/api/v1/publishers`, {
      headers,
      data: { name: 'Band Archive', adapter_type: 'catalogue_file' },
    })
  ).json()) as { id: string };
  const catalogue = `${SERVER}/api/v1/publishers/${archive.id}/catalogue`;
  const uploaded = (await (
    await page.request.post(`${catalogue}/files?name=archive.csv`, {
      headers: { ...headers, 'Content-Type': 'application/octet-stream' },
      data: CATALOGUE,
    })
  ).json()) as { upload: string };
  const imported = await page.request.post(`${catalogue}/import`, {
    headers,
    data: {
      upload: uploaded.upload,
      heading_row: 1,
      columns: { title: 0, composers: 1, arrangers: 2, order_number: 3, grade: 4 },
    },
  });
  expect(imported.ok()).toBe(true);
  await expect
    .poll(async () => (await (await page.request.get(catalogue, { headers })).json()).imported_at, {
      timeout: 30_000,
    })
    .not.toBeNull();

  // An arrangement the publisher sells, searched twice: one suggestion is accepted below (the
  // edition on the work page), one stays open in the review list.
  const arrangement = {
    title: 'Harbor Lights',
    type: 'arrangement',
    credits: [{ role: 'composer', name: 'Ada Example' }],
  };
  harbor = await createWork(arrangement);
  // No composer: a name alone would create a second person of this name.
  const waiting = await createWork({ ...arrangement, credits: [] });
  for (const id of [harbor, waiting]) {
    await page.request.post(`${SERVER}/api/v1/works/${id}/publisher-search`, { headers });
  }
  await page.goto('/review');
  const entry = (id: string) => page.getByTestId(`review-row-${id}`).getByRole('button');
  await expect(entry(waiting)).toBeVisible({ timeout: 60_000 });
  await entry(harbor).click({ timeout: 60_000 });
  await page.getByTestId('review-accept').click();
  await expect(page.getByTestId('review-message')).toBeVisible();

  await page.goto(`/works/${spring}`);
  await page.getByTestId('recording-link').click();
  await page.getByTestId('pick-track-query').fill('Frühling');
  await page.locator('[data-testid="pick-track-Frühling"]').first().click();
  await expect(page.getByTestId('work-recordings')).toContainText('Frühling');
});

for (const language of LANGUAGES) {
  test(`screenshots (${language})`, async ({ browser }) => {
    const page = await inLanguage(browser, language);

    await page.goto('/login');
    await shoot(page, language, 'sign-in');
    await signIn(page);

    // Library
    await expect(page.locator('[data-testid^="release-"]').first()).toBeVisible();
    await shoot(page, language, 'library-albums');
    await page.goto('/local/artists');
    await expect(page.locator('[role="listitem"]').first()).toBeVisible();
    await shoot(page, language, 'library-artists');
    await page.goto(`/local/releases/${release}`);
    await expect(page.getByTestId('album-cover').locator('img')).toBeVisible();
    await shoot(page, language, 'release');
    await page.goto(`/local/search?q=${encodeURIComponent('Frühling')}`);
    await page.waitForTimeout(1_000);
    await shoot(page, language, 'search');

    // Listening
    await page.goto(`/local/releases/${release}`);
    await page.getByTestId('play-release').click();
    await expect(page.getByTestId('player-title')).toBeVisible();
    await page.getByTestId('player-toggle').click();
    await shoot(page, language, 'player');
    await page.getByTestId('player-queue').click();
    await shoot(page, language, 'queue');
    await page.getByTestId('player-queue').click();

    // Speakers
    await page.getByTestId('output-picker').click();
    await expect(page.getByTestId('output-zone-Wohnzimmer')).toBeVisible();
    await shoot(page, language, 'output-picker');
    await page.getByTestId('output-manage').click();
    await expect(page.getByTestId('zone-manager')).toBeVisible();
    await shoot(page, language, 'zone-manager');
    await page.keyboard.press('Escape');

    // Covers and editing
    await page.getByTestId('open-gallery').click();
    await expect(page.getByTestId('gallery')).toBeVisible();
    await shoot(page, language, 'gallery');
    await page.keyboard.press('Escape');
    await page.getByTestId('mode-edit').click();
    await page.getByTestId('edit-release').click();
    await page.waitForTimeout(500);
    await shoot(page, language, 'tag-editor');
    await page.keyboard.press('Escape');
    await page.getByTestId('mode-listen').click();

    // Playlists, favorites, history
    await page.goto('/local/playlists');
    await expect(page.getByTestId('playlist-Sommerabend')).toBeVisible();
    await shoot(page, language, 'playlists');
    await page.getByTestId('playlist-Sommerabend').click();
    await expect(page.locator('[data-testid^="entry-"][draggable="true"]').first()).toBeVisible();
    await shoot(page, language, 'playlist');
    await page.goto('/local/favorites');
    await shoot(page, language, 'favorites');
    await page.goto('/local/history');
    await shoot(page, language, 'history');

    // Review and conflicts
    await page.goto('/review');
    await page.waitForTimeout(1_000);
    await shoot(page, language, 'review');
    await page
      .locator('[data-testid^="review-row-"]', { hasText: 'Example Winds' })
      .first()
      .getByRole('button')
      .click();
    await expect(page.getByTestId('assignment-changes')).toBeVisible();
    await page.getByTestId('review-detail').evaluate((element) => element.scrollIntoView());
    await shoot(page, language, 'review-edition');
    await page.goto('/conflicts');
    await page.waitForTimeout(1_000);
    await shoot(page, language, 'conflicts');

    // Works
    await page.goto('/works');
    await expect(page.getByTestId('work-Jahreszeiten-Medley')).toBeVisible();
    await shoot(page, language, 'works');
    await page.goto(`/works/${medley}`);
    await expect(page.getByTestId('original-play-Frühling')).toBeVisible();
    await shoot(page, language, 'work');
    await page.getByTestId('work-edit').click();
    await expect(page.getByTestId('work-editor')).toBeVisible();
    await shoot(page, language, 'work-editor');
    await page.keyboard.press('Escape');

    await page.goto(`/works/${harbor}`);
    await expect(page.getByTestId('edition')).toBeVisible();
    await page.getByTestId('work-editions').evaluate((element) => element.scrollIntoView());
    await shoot(page, language, 'work-editions');

    // Acquiring
    await page.goto('/streaming');
    await expect(page.getByTestId('source-none')).toHaveCount(0, { timeout: 30_000 });
    await page.getByTestId('source-query').fill('https://fake.example/album/1');
    await page.getByTestId('source-submit').click();
    await expect(page.getByTestId('resolved')).toBeVisible();
    await shoot(page, language, 'source-search');
    await page.getByTestId('import-folder').click();
    await expect(page.getByTestId('import-dialog')).toBeVisible();
    await shoot(page, language, 'import-dialog');
    await page.keyboard.press('Escape');

    // Settings
    await page.goto('/settings');
    await shoot(page, language, 'settings');
    // The walkthrough's browser says that it runs on Windows; nothing is fetched here.
    await expect(page.getByTestId('apps-preferred')).toBeVisible();
    await page.locator('#apps-title').evaluate((element) => element.scrollIntoView());
    await shoot(page, language, 'apps');
    await page.getByTestId('about-licenses').scrollIntoViewIfNeeded();
    await shoot(page, language, 'about');
    await page.getByTestId('publisher-Example Winds').click();
    await expect(page.getByTestId('publisher-config-search_url')).toBeVisible();
    await page.getByTestId('publisher-editor').evaluate((element) => element.scrollIntoView());
    await shoot(page, language, 'publisher');
    await expect(page.getByTestId('publisher-hit').first()).toBeVisible();
    await page.getByTestId('publisher-test').evaluate((element) => element.scrollIntoView());
    await shoot(page, language, 'publisher-test');

    // A publisher read by a language model: model and host, and the tagged hits.
    await page.getByTestId('publisher-Plain Winds').click();
    await expect(page.getByTestId('publisher-hit-model').first()).toBeVisible();
    await page.getByTestId('publisher-test').evaluate((element) => element.scrollIntoView());
    await shoot(page, language, 'publisher-model');

    // A publisher with a catalogue file: what was imported, and the columns of a new file.
    await page.getByTestId('publisher-Band Archive').click();
    await expect(page.getByTestId('catalogue-facts')).toBeVisible();
    await page.getByTestId('publisher-catalogue').evaluate((element) => element.scrollIntoView());
    await shoot(page, language, 'publisher-catalogue');
    await page.getByTestId('catalogue-file').setInputFiles({
      name: 'archive.csv',
      mimeType: 'text/csv',
      buffer: CATALOGUE,
    });
    await expect(page.getByTestId('catalogue-preview')).toBeVisible();
    await shoot(page, language, 'publisher-catalogue-import');
    await page.keyboard.press('Escape');
    await expect(page.getByTestId('catalogue-dialog')).toHaveCount(0);

    // Profiles: the form filled from one, and what a newer version changes.
    await page.getByTestId('publisher-import').click();
    await page
      .getByTestId('publisher-import-file')
      .setInputFiles(profileFile(publisherProfile(1, 'Alpine Winds', 6)));
    await expect(page.getByTestId('publisher-config-search_url')).toHaveValue(/search/);
    await page.getByTestId('publisher-editor').evaluate((element) => element.scrollIntoView());
    await shoot(page, language, 'publisher-import');
    await page.getByTestId('publisher-Harbor Editions').click();
    await page
      .getByTestId('publisher-profile-file')
      .setInputFiles(profileFile(publisherProfile(2, 'Harbor Editions', 10, '&lang=en')));
    await expect(page.getByTestId('publisher-update')).toBeVisible();
    await shoot(page, language, 'publisher-update');

    await page.context().close();
  });

  // "Apps" as a browser on an Android phone shows it.
  test(`screenshots on a phone (${language})`, async ({ browser }) => {
    const page = await inLanguage(browser, language, {
      userAgent: devices['Pixel 7'].userAgent,
      viewport: { width: 412, height: 860 },
      isMobile: true,
      hasTouch: true,
    });
    await signIn(page);
    await page.goto('/settings');
    await expect(page.getByTestId('apps-preferred')).toContainText('Android');
    await page.locator('#apps-title').evaluate((element) => element.scrollIntoView());
    await shoot(page, language, 'apps-android');
    await page.context().close();
  });
}

test('the fake Raumfeld host is up', async ({ request }) => {
  expect((await request.get(`${FAKE_RAUMFELD}/test/state`)).ok()).toBe(true);
});
