import { expect, test, type Locator, type Page } from '@playwright/test';

const ADMIN = { name: 'Lukas', username: 'lukas', password: 'correct horse battery' };
const BUDGET_MS = 2_000;
const DEMO_ROWS = Number(process.env.ANTHOLOGY_E2E_DEMO_ROWS ?? 500_000);
const LIBRARY_TRACKS = Number(process.env.ANTHOLOGY_E2E_LIBRARY_TRACKS ?? 20_000);

test.describe.configure({ mode: 'serial' });

/** The adapter list arrives after the editor: a click before it opens no menu and is lost. */
async function chooseAdapter(page: Page, editor: Locator, name: string) {
  await expect(editor.getByText('Strukturierte Daten')).toBeVisible();
  await editor.getByTestId('publisher-adapter').click();
  await page.getByRole('option', { name }).click();
}

async function signIn(page: Page) {
  await page.goto('/login');
  await page.getByLabel('Benutzername').fill(ADMIN.username);
  await page.getByLabel('Passwort').fill(ADMIN.password);
  await page.getByRole('button', { name: 'Anmelden' }).click();
  await expect(page).toHaveURL(/\/local\/albums$/);
}

test('a fresh installation starts with the setup and creates the admin', async ({ page }) => {
  await page.goto('/');
  await expect(page).toHaveURL(/\/setup$/);

  await page.getByLabel('Anzeigename').fill(ADMIN.name);
  await page.getByLabel('Benutzername').fill(ADMIN.username);
  await page.getByLabel('Passwort').fill(ADMIN.password);
  await page.getByRole('button', { name: 'Konto anlegen' }).click();

  await expect(page).toHaveURL(/\/local\/albums$/);
  await expect(page.getByRole('status')).toHaveText('Verbunden · live');
});

test('signing out and in again', async ({ page }) => {
  await signIn(page);

  await page.getByRole('button', { name: 'Konto-Menü' }).click();
  await page.getByRole('menuitem', { name: 'Abmelden' }).or(page.getByText('Abmelden')).click();
  await expect(page).toHaveURL(/\/login$/);

  await signIn(page);
});

test('my devices shows this browser as the current device', async ({ page }) => {
  await signIn(page);
  await page.getByRole('link', { name: 'Einstellungen' }).click();

  const devices = page.locator('#my-devices-title ~ ul li');
  await expect(devices.filter({ hasText: 'Dieses Gerät' })).toHaveCount(1);
});

test('the demo list meets the interaction budget, also for a jump', async ({ page }) => {
  await signIn(page);

  // Measured from the click in the loaded app, not including the dev server's first load.
  const started = Date.now();
  await page.getByRole('link', { name: 'Demo-Liste' }).click();
  await expect(page.getByTestId('demo-total')).toHaveText(
    // The app formats with the UI language (German).
    new Intl.NumberFormat('de').format(DEMO_ROWS),
  );
  await expect(page.locator('[role="listitem"][aria-posinset="1"] .item-list__main')).toBeVisible();
  const firstRows = Date.now() - started;

  const list = page.getByRole('list', { name: 'Demo-Liste' });
  const jumpStarted = Date.now();
  await list.evaluate((element, rows) => {
    const full = rows * 52;
    const ratio = (full - element.clientHeight) / (element.scrollHeight - element.clientHeight);
    element.scrollTop = (250_000 * 52) / Math.max(1, ratio);
  }, DEMO_ROWS);
  const target = page.locator('[role="listitem"][aria-posinset="250001"] .item-list__main');
  await expect(target).toBeVisible();
  const jump = Date.now() - jumpStarted;

  console.log(`first rows ${firstRows} ms, jump ${jump} ms`);
  expect(firstRows).toBeLessThanOrEqual(BUDGET_MS);
  expect(jump).toBeLessThanOrEqual(BUDGET_MS);
});

test('a demo job shows live progress and can be paused and resumed', async ({ page }) => {
  await signIn(page);
  await page.getByRole('link', { name: 'Streaming' }).click();

  await page.getByTestId('start-demo-job').click();
  const job = page.locator('.job-row').first();
  const count = job.getByTestId('job-count');
  const status = job.locator('.job-status__text');
  await expect(count).toHaveText('0 / 12');

  // Each demo item takes one second; finished items must show up within one more second.
  await expect(count).toHaveText('1 / 12', { timeout: 3_000 });
  await expect(count).toHaveText('2 / 12', { timeout: 2_000 });
  await expect(status).toHaveText('Läuft');
  await expect(page.getByTestId('job-counter-running')).toHaveText('1');

  await job.getByTestId('job-pause').click();
  await expect(status).toHaveText('Pausiert');
  const pausedAt = await count.textContent();
  await page.waitForTimeout(1_500);
  await expect(count).toHaveText(pausedAt!);

  await job.getByTestId('job-resume').click();
  await expect(status).toHaveText('Läuft');
  await expect(count).not.toHaveText(pausedAt!, { timeout: 3_000 });

  await job.getByTestId('job-cancel').click();
  await expect(status).toHaveText('Abgebrochen');
  await expect(page.getByTestId('job-counter-total')).toHaveText('1');
});

test('browsing the library from an artist to an album, with reload and scroll restore', async ({
  page,
}) => {
  await signIn(page);
  const count = (section: string) =>
    page.getByTestId(`library-nav-${section}`).locator('.library-nav__count');
  await expect(count('tracks')).toHaveText(new Intl.NumberFormat('de').format(LIBRARY_TRACKS));
  await expect(count('releases')).toHaveText(/^[\d.]+$/);

  // Artist → album; the generated names are not fixed, so follow the links on the page.
  await page.getByTestId('library-nav-artists').click();
  await expect(page).toHaveURL(/\/local\/artists$/);
  const firstArtist = page.locator('[role="listitem"][aria-posinset="1"] [data-testid^="artist-"]');
  const artistName = (await firstArtist.locator('.library-row__title').textContent())!.trim();
  await firstArtist.click();
  await expect(page.getByTestId('artist-name')).toHaveText(artistName);

  await page.locator('[role="listitem"][aria-posinset="1"] [data-testid^="release-"]').click();
  await expect(page).toHaveURL(/\/local\/releases\/[0-9a-f-]+$/);
  const title = page.getByTestId('release-title');
  await expect(title).not.toHaveText('…');
  const albumTitle = await title.textContent();
  await expect(page.locator('[data-testid^="track-"]').first()).toBeVisible();
  await expect(page.locator('.breadcrumb')).toContainText(artistName);

  await page.reload();
  await expect(title).toHaveText(albumTitle!);
  await expect(page.locator('[data-testid^="track-"]').first()).toBeVisible();

  // Scroll the album section to position 1,000, open an album there and come back.
  await page.getByTestId('library-nav-releases').click();
  await expect(page).toHaveURL(/\/local\/albums$/);
  const list = page.getByRole('list', { name: 'Alben' });
  await expect(page.locator('[role="listitem"][aria-posinset="1"] a')).toBeVisible();
  await list.evaluate((element) => {
    const rows = Number(element.querySelector('[role="listitem"]')!.getAttribute('aria-setsize'));
    const full = rows * 52;
    const ratio = Math.max(
      1,
      (full - element.clientHeight) / (element.scrollHeight - element.clientHeight),
    );
    element.scrollTop = (1_000 * 52) / ratio;
  });
  const far = page.locator('[role="listitem"][aria-posinset="1001"] a');
  await expect(far).toBeVisible();
  await far.click();
  await expect(page).toHaveURL(/\/local\/releases\//);
  await page.goBack();
  await expect(page.locator('[role="listitem"][aria-posinset="1001"] a')).toBeVisible();
});

test('importing a server folder and browsing the new album', async ({ page }) => {
  await signIn(page);
  await page.getByRole('link', { name: 'Streaming' }).click();

  await page.getByTestId('import-folder').click();
  const dialog = page.getByTestId('import-dialog');
  await dialog.getByRole('button', { name: 'imports öffnen' }).click();
  await dialog.getByRole('button', { name: 'Kassette 1985 öffnen' }).click();
  // The proposed mode is preselected (the test folders share one file system: a link).
  await expect(dialog.locator('input[name="import-mode"]:checked')).toHaveCount(1);
  await dialog.getByTestId('import-scan').click();

  // Nothing changes before the report is confirmed.
  const confirm = page.getByTestId('import-confirm');
  await expect(confirm).toBeVisible({ timeout: 30_000 });
  await expect(page.getByTestId('import-category-new')).toContainText('2 Dateien');
  await confirm.click();
  await expect(page.getByTestId('import-status').first()).toContainText('Fertig', {
    timeout: 30_000,
  });
  await expect(page.getByTestId('import-result')).toContainText('Importiert: 2');

  // "4 Jahreszeiten" sorts before the generated (alphabetic) names.
  await page.getByRole('link', { name: 'Lokal' }).click();
  await expect(page).toHaveURL(/\/local\/albums$/);
  const first = page.locator('[role="listitem"][aria-posinset="1"] [data-testid^="release-"]');
  await expect(first).toContainText('Kassette 1985');
  await first.click();
  await expect(page.getByTestId('release-title')).toHaveText('Kassette 1985');
  const tracks = page.locator('[data-testid^="track-"]');
  await expect(tracks).toHaveCount(2);
  await expect(tracks.first()).toContainText('Frühling');
  await expect(tracks.nth(1)).toContainText('Sommer');
});

test('a name match in the review list is merged on acceptance', async ({ page }) => {
  await signIn(page);
  await page.getByRole('link', { name: 'Streaming' }).click();

  // "Frühling" again, with other audio: imported as its own recording plus a suggestion.
  await page.getByTestId('import-folder').click();
  const dialog = page.getByTestId('import-dialog');
  await dialog.getByRole('button', { name: 'imports öffnen' }).click();
  await dialog.getByRole('button', { name: 'Remaster 1999 öffnen' }).click();
  await dialog.getByTestId('import-scan').click();
  const confirm = page.getByTestId('import-confirm');
  await expect(confirm).toBeVisible({ timeout: 30_000 });
  await confirm.click();
  await expect(page.getByTestId('import-status').first()).toContainText('Fertig', {
    timeout: 30_000,
  });

  await page.getByRole('link', { name: /Prüfliste/ }).click();
  await expect(page).toHaveURL(/\/review$/);
  const row = page.locator('[data-testid^="review-row-"]').filter({ hasText: 'Frühling' });
  await expect(row).toHaveCount(1);
  await row.getByRole('button').click();
  await expect(page.getByTestId('review-detail')).toContainText('Gleiche Aufnahme?');
  await page.getByTestId('review-accept').click();
  await expect(page.getByTestId('review-message')).toContainText('Angenommen');
  await expect(page.getByTestId('review-empty')).toBeVisible();

  // The decision is recorded with the editor's name.
  await page.getByTestId('review-filter-status').selectOption('accepted');
  await page.locator('[data-testid^="review-row-"]').first().getByRole('button').click();
  await expect(page.getByTestId('review-decided')).toContainText(ADMIN.name);

  // Both albums keep their track: one recording, two contexts.
  await page.getByRole('link', { name: 'Lokal' }).click();
  await page.locator('[data-testid^="release-"]').filter({ hasText: 'Remaster 1999' }).click();
  await expect(page.locator('[data-testid^="track-"]')).toContainText(['Frühling']);
});

test('editing an album and undoing the edit from the history', async ({ page }) => {
  await signIn(page);
  const kassette = page
    .locator('[data-testid^="release-"]')
    .filter({ hasText: 'Kassette 1985' })
    .first();
  await kassette.click();
  await expect(page.getByTestId('release-title')).toHaveText('Kassette 1985');

  // All tracks of the album at once (sent as the list's rule), then the album itself.
  await page.getByTestId('mode-edit').click();
  await page.getByTestId('select-all').click();
  await expect(page.getByTestId('edit-count')).toContainText('2 ausgewählt');
  await page.getByTestId('edit-tags').click();
  await page.getByTestId('tag-field-genres').fill('Blasmusik');
  await page.getByTestId('tag-editor-apply').click();
  await expect(page.getByTestId('edit-message')).toContainText('geändert');

  await page.getByTestId('edit-release').click();
  await expect(page.getByTestId('tag-field-title')).toHaveValue('Kassette 1985');
  await page.getByTestId('tag-field-title').fill('Kassette 1986');
  await page.getByTestId('tag-editor-apply').click();
  await expect(page.getByTestId('release-title')).toHaveText('Kassette 1986');

  // The newest change first; undoing it restores the title.
  await page.getByRole('link', { name: 'Einstellungen' }).click();
  const newest = page.locator('[data-testid^="change-"]').first();
  await expect(newest).toContainText('Titel: Kassette 1986');
  await expect(page.locator('[data-testid^="change-"]').nth(1)).toContainText('Genre: Blasmusik');
  await newest.getByRole('button', { name: 'Rückgängig' }).click();
  await expect(page.getByTestId('history-message')).toContainText('rückgängig');
  await expect(page.locator('[data-testid^="change-"]').first()).toContainText('Rückgängig:', {
    timeout: 30_000,
  });

  await page.getByRole('link', { name: 'Lokal' }).click();
  await page
    .locator('[data-testid^="release-"]')
    .filter({ hasText: 'Kassette 1985' })
    .first()
    .click();
  await expect(page.getByTestId('release-title')).toHaveText('Kassette 1985');
});

test('accepting a group in the conflict list', async ({ page }) => {
  await signIn(page);
  await page.getByRole('link', { name: /Konflikte/ }).click();
  await expect(page).toHaveURL(/\/conflicts$/);

  // The generated conflicts: " (Remaster)" titles from MusicBrainz for the first two albums.
  const firstGroup = page.locator('[data-testid^="group-"]:not([data-testid="group-all"])').first();
  await expect(firstGroup).toBeVisible();
  await firstGroup.click();
  const rows = page.locator('.conflict-row').filter({ hasText: '(Remaster)' });
  await expect(rows.first()).toBeVisible();
  await page.getByTestId('conflicts-accept-group').click();
  await page.getByTestId('conflicts-confirm').click();
  await expect(page.getByTestId('conflicts-message')).toBeVisible();
  // The group's conflicts are decided: it is empty and leaves the group list.
  await expect(page.getByTestId('conflicts-empty')).toBeVisible({ timeout: 30_000 });
  await page.getByTestId('group-all').click();
  await expect(page.getByTestId('conflicts-total')).not.toContainText('0 Konflikte');
});

test('searching, filtering and opening a result', async ({ page }) => {
  await signIn(page);
  await page.goto('/local/albums');
  await page.getByTestId('search-input').fill('Polka');
  await expect(page).toHaveURL(/\/local\/search\?q=Polka$/);

  // Counts per type first, then the first rows.
  await expect(page.getByTestId('search-count-track')).toHaveText(/^[\d.]+\+?$/);
  await expect(page.getByTestId('search-group-track')).toContainText('Polka');

  // A filter chip narrows the search to albums.
  await page.getByTestId('search-add-filter').click();
  await page.getByTestId('search-filter-field').click();
  await page.getByRole('option', { name: 'Art' }).click();
  await page.getByTestId('search-filter-value').fill('album');
  await page.getByTestId('search-filter-add').click();
  await expect(page.getByTestId('search-input')).toHaveValue('Polka type:album');
  await expect(page.getByTestId('search-chip-type')).toBeVisible();
  await expect(page.getByTestId('search-group-track')).toHaveCount(0);

  const release = page.locator('[data-testid="search-group-release"] [data-testid^="release-"]');
  await expect(release.first()).toBeVisible();
  await release.first().click();
  await expect(page).toHaveURL(/\/local\/releases\//);
  await expect(page.getByTestId('release-title')).toBeVisible();
});

test('playing an imported album, seeking and resuming after a reload', async ({ page }) => {
  await signIn(page);
  await page.goto('/local/albums');
  const kassette = page.locator('[data-testid^="release-"]').filter({ hasText: 'Kassette 1985' });
  await kassette.first().click();
  await expect(page.getByTestId('release-title')).toHaveText('Kassette 1985');

  await page.getByTestId('play-release').click();
  await expect(page.getByTestId('player-title')).toHaveText('Frühling');
  // The browser plays the original: the position moves.
  await expect(page.getByTestId('player-position')).not.toHaveText('0:00', { timeout: 15_000 });
  await expect(page.getByTestId('player-duration')).toHaveText('0:08');

  await page.getByTestId('player-next').click();
  await expect(page.getByTestId('player-title')).toHaveText('Sommer');
  const seek = page.getByTestId('player-seek');
  const box = (await seek.boundingBox())!;
  await page.mouse.click(box.x + box.width * 0.75, box.y + box.height / 2);
  await expect(page.getByTestId('player-position')).toHaveText(/0:0[5-8]/);
  await page.getByTestId('player-toggle').click();
  await expect(page.getByTestId('player-toggle')).toHaveAttribute('aria-label', 'Abspielen');
  const paused = await page.getByTestId('player-position').textContent();

  await page.reload();
  await expect(page.getByTestId('player-title')).toHaveText('Sommer');
  await expect(page.getByTestId('player-position')).toHaveText(paused!);
  await expect(page.getByTestId('player-toggle')).toHaveAttribute('aria-label', 'Abspielen');
});

test('playing a FLAC track at 128 kbit/s while it is being transcoded', async ({ page }) => {
  await signIn(page);
  await page.goto('/settings');
  await page.getByTestId('bitrate-128').click();
  await expect(page.getByTestId('bitrate-message')).toContainText('Gespeichert');

  await page.goto('/local/albums');
  const kassette = page.locator('[data-testid^="release-"]').filter({ hasText: 'Kassette 1985' });
  await kassette.first().click();
  const urls = page.waitForResponse(
    (response) => response.url().endsWith('/api/v1/playback/urls') && response.ok(),
  );
  await page.getByTestId('play-release').click();
  const [current] = (await (await urls).json()) as [{ url: string; transcoded: boolean }];

  // The original is FLAC; this device receives AAC at 128 kbit/s, streamed while it is written.
  expect(current.transcoded).toBe(true);
  expect(current.url).toContain('/media/transcodes/');
  expect(current.url).toContain('aac-128');
  await expect(page.getByTestId('player-title')).toHaveText('Frühling');
  await expect(page.getByTestId('player-position')).not.toHaveText('0:00', { timeout: 15_000 });
  await page.getByTestId('player-toggle').click();

  // Back to the original for the other tests.
  await page.goto('/settings');
  await page.getByTestId('bitrate-original').click();
  await expect(page.getByTestId('bitrate-message')).toContainText('Gespeichert');
});

test('ordering an album from a source and playing a downloaded track', async ({ page }) => {
  await signIn(page);
  await page.getByRole('link', { name: 'Streaming' }).click();

  // The fake source service of the end-to-end server (tools/fake-source-service).
  await expect(page.getByTestId('source-none')).toHaveCount(0, { timeout: 30_000 });
  await page.getByTestId('source-query').fill('https://fake.example/album/2');
  await page.getByTestId('source-submit').click();
  await expect(page.getByTestId('resolved')).toContainText('Bergwind');
  await expect(page.getByTestId('status-track:201')).toContainText('Neu');
  await page.getByTestId('source-order').click();
  await expect(page.getByTestId('source-ordered')).toContainText('2 Titel');

  // The order downloads and enters the library.
  const order = page.locator('[data-testid^="order-"]').filter({ hasText: 'Bergwind' }).first();
  await expect(order).toContainText('Fertig', { timeout: 90_000 });

  await page.goto(`/local/search?q=${encodeURIComponent('Bergwind type:album')}`);
  const release = page.locator('[data-testid="search-group-release"] [data-testid^="release-"]');
  await release.first().click();
  await expect(page.getByTestId('release-title')).toHaveText('Bergwind');
  await expect(page.getByTestId('track-source').first()).toHaveText('FK');
  await page.getByTestId('play-release').click();
  await expect(page.getByTestId('player-title')).toHaveText('Abendrot');
  await expect(page.getByTestId('player-position')).not.toHaveText('0:00', { timeout: 15_000 });
  await page.getByTestId('player-toggle').click();
});

// @scenario sources > Device login > Login confirmed
// @scenario sources > Source service logout > Logged out
test('logging a source in by confirming a link, and out again', async ({ page, request }) => {
  await signIn(page);
  await page.goto('/settings');
  const settings = page
    .locator('[data-testid^="source-settings-"]')
    .filter({ hasText: 'Fake Device' });
  await expect(settings).toContainText('Anmeldung fehlt', { timeout: 30_000 });
  await settings.locator('[data-testid^="device-start-"]').click();
  await expect(settings.locator('[data-testid^="device-link-"]')).toHaveAttribute(
    'href',
    /^https:\/\/fake\.example\/link\//,
  );

  // The person confirms on the provider's page.
  const port = process.env.ANTHOLOGY_E2E_FAKE_DEVICE_PORT ?? '8428';
  await request.post(`http://127.0.0.1:${port}/test/device-login`, { data: { outcome: 'done' } });
  await expect(settings).toContainText('Verfügbar', { timeout: 15_000 });

  // Unavailable again for the other tests.
  await settings.locator('[data-testid^="logout-"]').click();
  await expect(settings).toContainText('Anmeldung fehlt');
});

test('downloading a track and an album, untagged while the tagger is absent', async ({ page }) => {
  await signIn(page);
  await page.goto('/local/albums');
  const kassette = page.locator('[data-testid^="release-"]').filter({ hasText: 'Kassette 1985' });
  await kassette.first().click();
  await expect(page.getByTestId('release-title')).toHaveText('Kassette 1985');

  // The end-to-end server runs without the tagger: the original comes with a notice.
  const more = page.locator('[data-testid^="more-"]').first();
  const trackId = (await more.getAttribute('data-testid'))!.replace('more-', '');
  await more.click();
  const trackDownload = page.waitForEvent('download');
  await page.getByTestId(`download-${trackId}`).click();
  expect((await trackDownload).suggestedFilename()).toMatch(/^01 Frühling\.\w+$/);
  await expect(page.getByTestId('download-notice')).toContainText('Ohne Kontext-Tags');
  await page.getByTestId('download-notice-close').click();

  const albumDownload = page.waitForEvent('download');
  await page.getByTestId('download-release').click();
  const zip = await albumDownload;
  expect(zip.suggestedFilename()).toMatch(/Kassette 1985\.zip$/);
  expect(await zip.failure()).toBeNull();
});

test('handing an album to a Raumfeld zone, pausing it, reloading and taking it back', async ({
  page,
  request,
}) => {
  // The fake Raumfeld host started next to the server (e2e/start-server.sh, e2e/raumfeld.json).
  const fake = `http://127.0.0.1:${process.env.ANTHOLOGY_E2E_FAKE_RAUMFELD_PORT ?? 8431}`;
  const zone = async () =>
    (
      (await (await request.get(`${fake}/test/state`)).json()) as {
        zones: Record<string, { state: string; uri: string | null }>;
      }
    ).zones['uuid:zone-wohnzimmer']!;

  await signIn(page);
  await page.goto('/local/albums');
  const kassette = page.locator('[data-testid^="release-"]').filter({ hasText: 'Kassette 1985' });
  await kassette.first().click();
  await page.getByTestId('play-release').click();
  await expect(page.getByTestId('player-title')).toHaveText('Frühling');

  await page.getByTestId('output-picker').click();
  await page.getByTestId('output-zone-Wohnzimmer').click();
  await expect(page.getByTestId('player-remote')).toContainText('Wohnzimmer');
  await expect(page.getByTestId('player-toggle')).toHaveAttribute('aria-label', 'Pause');
  await expect.poll(async () => (await zone()).state, { timeout: 15_000 }).toBe('playing');
  expect((await zone()).uri).toContain('/api/v1/media/');

  await page.getByTestId('player-toggle').click();
  await expect(page.getByTestId('player-toggle')).toHaveAttribute('aria-label', 'Abspielen');
  await expect.poll(async () => (await zone()).state, { timeout: 15_000 }).toBe('paused');
  const title = await page.getByTestId('player-title').textContent();

  await page.reload();
  await expect(page.getByTestId('player-remote')).toContainText('Wohnzimmer');
  await expect(page.getByTestId('player-title')).toHaveText(title!);
  await expect(page.getByTestId('player-toggle')).toHaveAttribute('aria-label', 'Abspielen');

  await page.getByTestId('output-picker').click();
  await page.getByTestId('output-device').click();
  await expect(page.getByTestId('player-remote')).toHaveCount(0);
  await expect(page.getByTestId('player-title')).toHaveText(title!);
  await expect(page.getByTestId('player-toggle')).toHaveAttribute('aria-label', 'Abspielen');
  await expect.poll(async () => (await zone()).state, { timeout: 15_000 }).toBe('stopped');
});

// A generated 1×1 pixel PNG (no copyrighted artwork).
const PIXEL = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
  'base64',
);

test('uploading a cover, seeing it in the list and the player, using the gallery', async ({
  page,
}) => {
  await signIn(page);
  await page.goto('/local/albums');
  const kassette = page.locator('[data-testid^="release-"]').filter({ hasText: 'Kassette 1985' });
  const releaseId = (await kassette.first().getAttribute('data-testid'))!.replace('release-', '');
  await kassette.first().click();
  await expect(page.getByTestId('release-title')).toHaveText('Kassette 1985');

  await page
    .getByTestId('cover-upload')
    .setInputFiles({ name: 'cover.png', mimeType: 'image/png', buffer: PIXEL });
  const cover = page.getByTestId('album-cover').locator('img');
  await expect(cover).toHaveAttribute('src', /\/api\/v1\/media\/images\/[0-9a-f-]+\/256\?/);
  await expect.poll(() => cover.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBe(1);

  await page.getByTestId('play-release').click();
  await expect(page.getByTestId('player-cover').locator('img')).toBeVisible();
  await page.getByTestId('player-toggle').click();

  await page.getByTestId('open-gallery').click();
  await expect(page.getByTestId('gallery-empty')).toBeVisible();
  await page
    .getByTestId('gallery-file')
    .setInputFiles({ name: 'booklet.png', mimeType: 'image/png', buffer: PIXEL });
  await expect(page.getByTestId('gallery-image-0')).toContainText('Booklet');
  await page.keyboard.press('Escape');

  await page.goto('/local/albums');
  await expect(page.getByTestId(`album-cover-${releaseId}`).locator('img')).toBeVisible();
});

test('two users editing a shared playlist, with undo', async ({ page, browser }) => {
  await signIn(page);
  // A second account (listener) for the other person.
  await page.goto('/settings');
  const form = page.locator('form.create-user');
  await form.getByLabel('Anzeigename').fill('Lena');
  await form.getByLabel('Benutzername').fill('lena');
  await form.getByLabel('Passwort').fill('lenas good password');
  await form.getByRole('button', { name: 'Anlegen' }).click();
  await expect(page.locator('.item-list').filter({ hasText: 'Lena' }).first()).toBeVisible();

  // The admin creates and shares a playlist and adds an album.
  await page.goto('/local/playlists');
  await page.getByTestId('playlist-new-name').fill('Party');
  await page.getByTestId('playlist-create').click();
  await expect(page.getByTestId('playlist-title')).toHaveText('Party');
  await page.getByTestId('playlist-share').click();
  await page.goto('/local/albums');
  await page
    .locator('[data-testid^="release-"]')
    .filter({ hasText: 'Kassette 1985' })
    .first()
    .click();
  await page.getByTestId('release-to-playlist').click();
  await page.getByTestId('add-to-Party').click();
  await expect(page.getByTestId('playlist-message')).toContainText('Party');

  // Lena sees it, removes an entry and undoes the removal.
  const other = await browser.newContext();
  const lena = await other.newPage();
  await lena.goto('/login');
  await lena.getByLabel('Benutzername').fill('lena');
  await lena.getByLabel('Passwort').fill('lenas good password');
  await lena.getByRole('button', { name: 'Anmelden' }).click();
  await expect(lena).toHaveURL(/\/local\/albums$/);
  await lena.goto('/local/playlists');
  await lena.getByTestId('playlist-Party').click();
  const entries = lena.locator('[data-testid^="entry-"][draggable="true"]');
  await expect(entries).toHaveCount(2);
  await expect(entries.first()).toContainText('von Lukas');
  const first = await entries.first().getAttribute('data-testid');
  await lena.getByTestId(first!.replace('entry-', 'entry-remove-')).click();
  await expect(entries).toHaveCount(1);
  // The admin sees the removal live.
  await page.goto('/local/playlists');
  await page.getByTestId('playlist-Party').click();
  await expect(page.locator('[data-testid^="entry-"][draggable="true"]')).toHaveCount(1);
  await lena.getByTestId('playlist-undo').click();
  await expect(entries).toHaveCount(2);
  await expect(entries.first()).toHaveAttribute('data-testid', first!);
  await expect(page.locator('[data-testid^="entry-"][draggable="true"]')).toHaveCount(2);
  await other.close();
});

async function createWork(page: Page, title: string, type: string) {
  await page.goto('/works');
  await page.getByTestId('work-create').click();
  const editor = page.getByTestId('work-editor');
  await editor.getByTestId('work-title').fill(title);
  if (type !== 'Original') {
    await editor.getByTestId('work-type').click();
    await page.getByRole('option', { name: type, exact: true }).click();
  }
  await editor.getByTestId('work-save').click();
  await expect(page.getByTestId('work-title-heading')).toHaveText(title);
}

test('a medley with an original from the library and a missing one', async ({ page }) => {
  await signIn(page);
  // "Frühling" is in the library (imported above), "Winter" is not.
  await createWork(page, 'Frühling', 'Original');
  await page.getByTestId('recording-link').click();
  await page.getByTestId('pick-track-query').fill('Frühling');
  await page.locator('[data-testid="pick-track-Frühling"]').first().click();
  await expect(page.getByTestId('work-recordings')).toContainText('Frühling');

  await createWork(page, 'Winter', 'Original');
  await createWork(page, 'Jahreszeiten-Medley', 'Medley');
  for (const title of ['Frühling', 'Winter']) {
    await page.getByTestId('original-add').click();
    await page.getByTestId('pick-work-query').fill(title);
    await page.getByTestId(`pick-work-${title}`).click();
    await expect(page.getByTestId('work-contents')).toContainText(title);
  }
  await expect(page.getByTestId('work-contents')).toContainText('2 Titel · 1 in der Bibliothek');

  // Playing the original from the medley.
  await page.getByTestId('original-play-Frühling').click();
  await expect(page.getByTestId('player-title')).toHaveText('Frühling');
  await page.getByTestId('player-toggle').click();

  // Acquiring the missing one opens the source search, without ordering anything.
  await page.getByTestId('original-acquire-Winter').click();
  await expect(page).toHaveURL(/\/streaming\?source_q=Winter$/);
  await expect(page.getByTestId('source-query')).toHaveValue('Winter');

  // The medley is found in the works list and the search.
  await page.goto('/works?type=medley');
  await expect(page.getByTestId('work-Jahreszeiten-Medley')).toBeVisible();
  await page.goto(`/local/search?q=${encodeURIComponent('work:Frühling')}`);
  await expect(page.getByTestId('search-group-work')).toContainText('Frühling');
});

const SERVER = `http://localhost:${process.env.ANTHOLOGY_E2E_SERVER_PORT ?? 8490}`;
const FAKE_PUBLISHER = `http://127.0.0.1:${process.env.ANTHOLOGY_E2E_FAKE_PUBLISHER_PORT ?? 8432}`;
const FAKE_MODEL_HOST = `127.0.0.1:${process.env.ANTHOLOGY_E2E_FAKE_MODEL_PORT ?? 8433}`;

// @scenario publishers > Publisher registry > Test search
test('adding a publisher, testing it, confirming its terms and activating it', async ({ page }) => {
  await signIn(page);
  await page.goto('/settings');
  await page.getByTestId('publisher-add').click();
  const editor = page.getByTestId('publisher-editor');
  await editor.getByLabel('Name', { exact: true }).fill('Example Winds');
  await editor.getByLabel('Website').fill(FAKE_PUBLISHER);
  await editor.getByLabel('Anfragen pro Minute').fill('60');
  await editor.getByLabel('Such-URL').fill(`${FAKE_PUBLISHER}/search?q={query}`);
  await page.getByTestId('publisher-save').click();

  const activate = page.getByTestId('publisher-activate');
  await expect(activate).toBeDisabled();
  await page.getByTestId('publisher-test').getByLabel('Werktitel').fill('Harbor');
  await page.getByTestId('publisher-test-start').click();
  // At 60 requests per minute: robots.txt, the search and three product pages.
  await expect(page.getByTestId('publisher-hit')).toHaveCount(3, { timeout: 30_000 });
  const first = page.getByTestId('publisher-hit').first();
  await expect(first).toContainText('Harbor Lights');
  await expect(first).toContainText('Ben Sample');
  await expect(first).toContainText('4:30');
  await expect(first.getByRole('link')).toHaveAttribute('rel', 'noopener noreferrer');
  await expect(page.getByTestId('publisher-activation-state')).toContainText('Inaktiv');

  await expect(activate).toBeDisabled();
  await page.getByTestId('publisher-terms').click();
  await activate.click();
  await expect(page.getByTestId('publisher-activation-state')).toContainText('Aktiv');
  await expect(page.getByTestId('publisher-Example Winds')).toContainText('Aktiv');
});

// @scenario publishers > Publisher registry > Only admins
test('editors and listeners get no publisher administration', async ({ browser, page }) => {
  await signIn(page);
  const login = async (username: string, password: string) => {
    const answer = await page.request.post(`${SERVER}/api/v1/auth/login`, {
      data: { username, password, device: { name: 'e2e', type: 'web' } },
    });
    return { Authorization: `Bearer ${(await answer.json()).access_token}` };
  };
  const admin = await login(ADMIN.username, ADMIN.password);

  for (const role of ['editor', 'listener']) {
    const account = { username: `publisher-${role}`, password: 'another good password' };
    const created = await page.request.post(`${SERVER}/api/v1/users`, {
      headers: admin,
      data: { ...account, display_name: role, role },
    });
    expect(created.status()).toBe(201);

    const headers = await login(account.username, account.password);
    for (const answer of [
      await page.request.get(`${SERVER}/api/v1/publishers/adapters`, { headers }),
      await page.request.post(`${SERVER}/api/v1/publishers`, {
        headers,
        data: { name: 'X', website: FAKE_PUBLISHER, adapter_type: 'structured_data' },
      }),
    ]) {
      expect(answer.status()).toBe(403);
    }

    const context = await browser.newContext();
    const other = await context.newPage();
    await other.goto('/login');
    await other.getByLabel('Benutzername').fill(account.username);
    await other.getByLabel('Passwort').fill(account.password);
    await other.getByRole('button', { name: 'Anmelden' }).click();
    await expect(other).toHaveURL(/\/local\/albums$/);
    await other.goto('/settings');
    await expect(other.locator('#my-devices-title')).toBeVisible();
    await expect(other.locator('#publishers-title')).toHaveCount(0);
    await context.close();
  }
});

// @scenario publishers > Searching a work at publishers > Manual search
// @scenario publishers > Publisher suggestions > Accept a suggestion
// @scenario publishers > Publisher suggestions > Known arranger
// @scenario works > Editions on the work page > Edition shown
// @scenario publishers > Searching a work at publishers > Search not for listeners
// @scenario publishers > Searching a work at publishers > No active publisher
test('searching a work at publishers, accepting a suggestion and seeing the edition', async ({
  browser,
  page,
}) => {
  await signIn(page);
  const login = async (username: string, password: string) => {
    const answer = await page.request.post(`${SERVER}/api/v1/auth/login`, {
      data: { username, password, device: { name: 'e2e', type: 'web' } },
    });
    return { Authorization: `Bearer ${(await answer.json()).access_token}` };
  };
  const admin = await login(ADMIN.username, ADMIN.password);
  const post = async (path: string, data: unknown, status: number) => {
    const answer = await page.request.post(`${SERVER}/api/v1${path}`, { headers: admin, data });
    expect(answer.status()).toBe(status);
    return answer.json();
  };
  const openAs = async (role: 'editor' | 'listener') => {
    const account = { username: `edition-${role}`, password: 'another good password' };
    await post('/users', { ...account, display_name: role, role }, 201);
    const context = await browser.newContext();
    const other = await context.newPage();
    await other.goto('/login');
    await other.getByLabel('Benutzername').fill(account.username);
    await other.getByLabel('Passwort').fill(account.password);
    await other.getByRole('button', { name: 'Anmelden' }).click();
    await expect(other).toHaveURL(/\/local\/albums$/);
    return { context, page: other, headers: await login(account.username, account.password) };
  };

  // A second publisher at the same fake site, activated beside the one of the test above.
  const second = await post(
    '/publishers',
    {
      name: 'Second Winds',
      website: FAKE_PUBLISHER,
      adapter_type: 'structured_data',
      adapter_config: { search_url: `${FAKE_PUBLISHER}/search?q={query}` },
      rate_limit_per_min: 60,
    },
    201,
  );
  await post(`/publishers/${second.id}/test`, { title: 'Harbor' }, 202);
  await expect
    .poll(
      async () =>
        (
          await (
            await page.request.get(`${SERVER}/api/v1/publishers/${second.id}/test`, {
              headers: admin,
            })
          ).json()
        ).state,
      { timeout: 30_000 },
    )
    .toBe('ok');
  await post(`/publishers/${second.id}/activate`, { terms_confirmed: true }, 200);

  // An arrangement whose grade a person set, and a piece by the arranger the site will name.
  const work = await post(
    '/works',
    {
      title: 'Harbor Lights',
      type: 'arrangement',
      grade: '2',
      credits: [{ role: 'composer', name: 'Ada Example' }],
    },
    201,
  );
  await post(
    '/works',
    {
      title: 'Evening Tide',
      type: 'arrangement',
      credits: [{ role: 'arranger', name: 'Ben Sample' }],
    },
    201,
  );

  const editor = await openAs('editor');
  await editor.page.goto(`/works/${work.id}`);
  await expect(editor.page.getByTestId('work-editions')).toHaveCount(0);
  await editor.page.getByTestId('publisher-search-start').click();
  const outcomes = editor.page.getByTestId('search-outcome');
  await expect(outcomes).toHaveText([/Example Winds.*1 Treffer/, /Second Winds.*1 Treffer/], {
    timeout: 30_000,
  });

  await editor.page.goto('/review');
  await editor.page
    .getByTestId(`review-row-${work.id}`)
    .filter({ hasText: 'Example Winds' })
    .getByRole('button')
    .click();
  await expect(editor.page.getByTestId('assignment-edition')).toContainText('Example Winds');
  await expect(editor.page.getByTestId('assignment-credit')).toContainText('Ben Sample');
  await expect(editor.page.getByTestId('assignment-credit')).toContainText('vorhanden');
  await expect(editor.page.getByTestId('assignment-original')).toContainText('Lanterns at Sea');
  await expect(editor.page.getByTestId('assignment-original')).toContainText('neues Werk');
  await expect(editor.page.getByTestId('assignment-link')).toHaveAttribute(
    'rel',
    'noopener noreferrer',
  );
  await editor.page.getByTestId('review-accept').click();
  await expect(editor.page.getByTestId('review-message')).toContainText('Angenommen');

  const listener = await openAs('listener');
  await listener.page.goto(`/works/${work.id}`);
  const edition = listener.page.getByTestId('edition').filter({ hasText: 'Example Winds' });
  await expect(edition).toContainText('FP-001');
  await expect(edition).toContainText(/Schwierigkeitsgrad\s*3/);
  await expect(edition.getByRole('link')).toHaveAttribute('href', `${FAKE_PUBLISHER}/products/1`);
  await expect(listener.page.getByTestId('work-publisher-search')).toHaveCount(0);
  const refused = await listener.page.request.post(
    `${SERVER}/api/v1/works/${work.id}/publisher-search`,
    { headers: listener.headers },
  );
  expect(refused.status()).toBe(403);
  // The arranger is credited and the original linked; the grade a person set stays.
  await expect(listener.page.getByTestId('work-kind')).toContainText('Grad 2');
  await expect(listener.page.getByTestId('work-contents')).toContainText('Lanterns at Sea');
  const arranger = listener.page.getByTestId('work-credits').getByRole('link', {
    name: 'Ben Sample',
  });
  const person = await arranger.getAttribute('href');
  await listener.page.goto(person!);
  // One person for both works: accepting created no second one.
  await expect(listener.page.getByText('Evening Tide')).toBeVisible();
  await expect(listener.page.getByText('Harbor Lights').first()).toBeVisible();

  // Without an active publisher no search is offered, and none is accepted.
  await post(`/publishers/${second.id}/deactivate`, undefined, 200);
  await page.goto('/settings');
  await page.getByTestId('publisher-Example Winds').click();
  await page.getByTestId('publisher-deactivate').click();
  await expect(page.getByTestId('publisher-activation-state')).toContainText('Inaktiv');
  await editor.page.goto(`/works/${work.id}`);
  await expect(editor.page.getByTestId('edition')).toHaveCount(1);
  await expect(editor.page.getByTestId('work-publisher-search')).toHaveCount(0);
  const none = await editor.page.request.post(
    `${SERVER}/api/v1/works/${work.id}/publisher-search`,
    { headers: editor.headers },
  );
  expect(none.status()).toBe(409);

  await editor.context.close();
  await listener.context.close();
});

// @scenario publishers > Publisher profiles > Import a ready-made profile
// @scenario publishers > Publisher profiles > Edited before saving
// @scenario publishers > Publisher profiles > Profile removed
// @scenario publishers > Profile updates > Newer file
// @scenario publishers > Profile updates > No newer version
// @scenario publishers > Profile updates > Updated configuration
// @scenario publishers > Profile updates > Local change kept
test('importing a publisher profile and applying newer versions of it', async ({ page }) => {
  const search = `${FAKE_PUBLISHER}/search?q={query}`;
  const profile = (
    version: number,
    config: Record<string, string> = {},
    country = 'CH',
  ): { name: string; mimeType: string; buffer: Buffer } => ({
    name: `profile-winds-${version}.json`,
    mimeType: 'application/json',
    buffer: Buffer.from(
      JSON.stringify({
        format: 1,
        id: 'profile-winds',
        version,
        name: 'Profile Winds',
        country,
        website: FAKE_PUBLISHER,
        adapter_type: 'structured_data',
        adapter_config: { search_url: search, ...config },
        rate_limit_per_min: 30,
      }),
    ),
  });
  const state = page.getByTestId('publisher-activation-state');
  const activate = page.getByTestId('publisher-activate');
  const editor = page.getByTestId('publisher-editor');
  const testSearch = async () => {
    await page.getByTestId('publisher-test').getByLabel('Werktitel').fill('Harbor');
    await page.getByTestId('publisher-test-start').click();
    await expect(page.getByTestId('publisher-activation')).not.toContainText(
      'erfolgreiche Testsuche',
      { timeout: 30_000 },
    );
  };

  await signIn(page);
  await page.goto('/settings');
  await page.getByTestId('publisher-import').click();
  await page.getByTestId('publisher-import-file').setInputFiles(profile(1));
  await expect(page.getByTestId('publisher-draft')).toContainText(FAKE_PUBLISHER);
  await expect(editor.getByLabel('Anfragen pro Minute')).toHaveValue('30');
  await editor.getByLabel('Anfragen pro Minute').fill('60');
  await page.getByTestId('publisher-save').click();

  // The profile's settings with the edit, recorded with its version, and inactive.
  await expect(page.getByTestId('publisher-profile-ref')).toHaveText(
    'Profil profile-winds, Version 1',
  );
  await expect(editor.getByLabel('Name', { exact: true })).toHaveValue('Profile Winds');
  await expect(editor.getByLabel('Such-URL')).toHaveValue(search);
  await expect(editor.getByLabel('Anfragen pro Minute')).toHaveValue('60');
  await expect(state).toContainText('Inaktiv');
  await expect(activate).toBeDisabled();
  await testSearch();
  await expect(activate).toBeDisabled(); // the terms are not confirmed
  await page.getByTestId('publisher-terms').click();
  await activate.click();
  await expect(state).toContainText('Aktiv');

  // A newer file with another search URL: shown first, then the publisher needs a new test.
  const file = page.getByTestId('publisher-profile-file');
  const changed = `${search}&lang=de`;
  await file.setInputFiles(profile(2, { search_url: changed }));
  const update = page.getByTestId('publisher-update');
  await expect(update.getByTestId('publisher-change-adapter_config.search_url')).toContainText(
    changed,
  );
  await expect(update.getByTestId('publisher-update-needs-test')).toBeVisible();
  await expect(editor.getByLabel('Such-URL')).toHaveValue(search);
  await update.getByTestId('publisher-update-apply').click();
  await expect(editor.getByLabel('Such-URL')).toHaveValue(changed);
  await expect(state).toContainText('Inaktiv');
  await expect(page.getByTestId('publisher-obstacle')).toContainText('erfolgreiche Testsuche');
  await testSearch();
  await activate.click();
  await expect(state).toContainText('Aktiv');

  // A selector changed here and in the profile: the own one stays, the rest is applied.
  const links = editor.getByLabel('Produktlinks in der Trefferliste');
  await links.fill('a');
  await page.getByTestId('publisher-save').click();
  await expect(page.getByTestId('publisher-saved')).toBeVisible();
  await file.setInputFiles(profile(3, { search_url: changed, result_link: 'h2 a' }, 'LI'));
  await expect(update.getByTestId('publisher-change-adapter_config.result_link')).toContainText(
    'Konflikt',
  );
  await expect(update.getByTestId('publisher-current-adapter_config.result_link')).toBeChecked();
  await update.getByTestId('publisher-update-apply').click();
  await expect(editor.getByLabel('Land')).toHaveValue('LI');
  await expect(links).toHaveValue('a');
  await expect(editor.getByLabel('Anfragen pro Minute')).toHaveValue('60'); // the own one, too
  await expect(page.getByTestId('publisher-profile-ref')).toContainText('Version 3');

  // The same version again: reported, nothing to apply.
  await file.setInputFiles(profile(3, { search_url: search }));
  await expect(page.getByTestId('publisher-profile-error')).toContainText('keine neuere Version');
  await expect(update).toHaveCount(0);

  await page.getByTestId('publisher-profile-remove').click();
  await page.getByTestId('publisher-profile-remove-confirm').click();
  await expect(page.getByTestId('publisher-profile')).toHaveCount(0);
  await expect(links).toHaveValue('a');
  await expect(editor.getByLabel('Land')).toHaveValue('LI');
  await expect(state).toContainText('Inaktiv');
});

// @scenario publishers > Catalogue import > Columns suggested
// @scenario publishers > Catalogue import > Rows left out
// @scenario publishers > Activation gate > Catalogue without terms
// @scenario publishers > Automatic publisher search > Catalogue activated
// @scenario publishers > Searching a catalogue > Found in the catalogue
test('importing a catalogue file, activating it and accepting a suggestion', async ({ page }) => {
  await signIn(page);
  const login = await page.request.post(`${SERVER}/api/v1/auth/login`, {
    data: {
      username: ADMIN.username,
      password: ADMIN.password,
      device: { name: 'e2e', type: 'web' },
    },
  });
  const headers = { Authorization: `Bearer ${(await login.json()).access_token}` };
  const created = await page.request.post(`${SERVER}/api/v1/works`, {
    headers,
    data: {
      title: 'Paper Kites',
      type: 'arrangement',
      credits: [{ role: 'arranger', name: 'Cleo Sample' }],
    },
  });
  expect(created.status()).toBe(201);
  const work = await created.json();
  // Generated data: two lines of address above the headings, one row without a title.
  const csv = [
    'Band Archive;;;;;',
    'Main Street 1;;;;;',
    'Titel;Komponist;Arrangeur;Bestellnummer;Besetzung;Grad',
    'Paper Kites;Ada Example;Cleo Sample;BA-17;Concert Band;4',
    ';Ada Example;;BA-18;;',
    'Morning Ferry;Ada Example;Cleo Sample;BA-19;Concert Band;2',
  ].join('\r\n');

  await page.goto('/settings');
  await page.getByTestId('publisher-add').click();
  const editor = page.getByTestId('publisher-editor');
  await editor.getByLabel('Name', { exact: true }).fill('Band Archive');
  await chooseAdapter(page, editor, 'Katalogdatei');
  await page.getByTestId('publisher-save').click();

  // No file yet: no test search and no activation.
  await expect(page.getByTestId('publisher-test-no-file')).toBeVisible();
  await expect(page.getByTestId('publisher-activate')).toBeDisabled();

  await page.getByTestId('catalogue-file').setInputFiles({
    name: 'archive.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from(csv, 'utf-8'),
  });
  const preview = page.getByTestId('catalogue-preview');
  await expect(preview.locator('thead th')).toHaveText([
    'Zeile',
    /A\s*Titel/,
    /B\s*Komponist/,
    /C\s*Arrangeur/,
    /D\s*Bestellnummer/,
    /E\s*Besetzung/,
    /F\s*Schwierigkeitsgrad/,
  ]);
  await expect(page.getByTestId('catalogue-dialog')).toContainText('Zeile 3: Titel, Komponist');
  await expect(preview.locator('.import__heading-row')).toContainText('Bestellnummer');
  await expect(preview).toContainText('Paper Kites');
  await page.getByTestId('catalogue-start').click();
  await expect(page.getByTestId('catalogue-report')).toContainText('Übernommene Zeilen: 2', {
    timeout: 30_000,
  });
  await expect(page.getByTestId('catalogue-no_title')).toContainText('(Zeilen 5)');

  await page.getByTestId('publisher-test').getByLabel('Werktitel').fill('Paper Kites');
  await page.getByTestId('publisher-test-start').click();
  await expect(page.getByTestId('publisher-hit')).toContainText('BA-17', { timeout: 30_000 });
  await expect(page.getByTestId('publisher-terms')).toHaveCount(0);
  await page.getByTestId('publisher-activate').click();
  await expect(page.getByTestId('publisher-activation-state')).toContainText('Aktiv');

  // Searched right after the activation: the suggestion appears without a daily run.
  await page.goto('/review');
  const suggestion = page.getByTestId(`review-row-${work.id}`).filter({ hasText: 'Band Archive' });
  await suggestion.getByRole('button').click({ timeout: 30_000 });
  // The grade and the instrumentation of the row are proposed, its order number is shown.
  await expect(page.getByTestId('assignment-edition')).toContainText('Band Archive');
  await expect(page.getByTestId('assignment-instrumentation')).toContainText('Concert Band');
  await expect(page.getByTestId('assignment-grade')).toContainText('4');
  await expect(page.getByTestId('assignment-excerpts')).toContainText('BA-17');
  await page.getByTestId('review-accept').click();
  await expect(page.getByTestId('review-message')).toContainText('Angenommen');

  await page.goto(`/works/${work.id}`);
  await expect(page.getByTestId('edition')).toContainText('BA-17');
  await expect(page.getByTestId('edition').getByRole('link')).toHaveCount(0);
});

// @scenario publishers > Language model of the installation > Self-hosted model
// @scenario publishers > Products read by a language model > Suggestion accepted
test('setting up a publisher read by a language model and accepting its suggestion', async ({
  page,
}) => {
  await signIn(page);
  await page.goto('/settings');
  await page.getByTestId('publisher-add').click();
  const editor = page.getByTestId('publisher-editor');
  await editor.getByLabel('Name', { exact: true }).fill('Plain Winds');
  await editor.getByLabel('Website').fill(FAKE_PUBLISHER);
  await editor.getByLabel('Anfragen pro Minute').fill('60');
  await chooseAdapter(page, editor, 'Sprachmodell');
  await expect(editor.getByTestId('publisher-read-by')).toHaveText(
    `Gelesen von fake-model auf ${FAKE_MODEL_HOST}`,
  );
  // The pages of this kind have no structured data: only a model reads them.
  await editor.getByLabel('Such-URL').fill(`${FAKE_PUBLISHER}/search?q={query}&kind=labelled`);
  await page.getByTestId('publisher-save').click();

  await page.getByTestId('publisher-test').getByLabel('Werktitel').fill('Harbor');
  await page.getByTestId('publisher-test-start').click();
  await expect(page.getByTestId('publisher-test-state')).toContainText('erfolgreich', {
    timeout: 30_000,
  });
  const first = page.getByTestId('publisher-hit').first();
  await expect(first).toContainText('Ben Sample');
  await expect(first.getByTestId('publisher-hit-model')).toHaveText('Vom Sprachmodell gelesen');

  const activate = page.getByTestId('publisher-activate');
  await expect(activate).toBeDisabled();
  await expect(page.getByTestId('publisher-activation')).toContainText(
    `an fake-model auf ${FAKE_MODEL_HOST} zu geben`,
  );
  await page.getByTestId('publisher-terms').click();
  await activate.click();
  await expect(page.getByTestId('publisher-activation-state')).toContainText('Aktiv');

  const login = await page.request.post(`${SERVER}/api/v1/auth/login`, {
    data: {
      username: ADMIN.username,
      password: ADMIN.password,
      device: { name: 'e2e', type: 'web' },
    },
  });
  const headers = { Authorization: `Bearer ${(await login.json()).access_token}` };
  const created = await page.request.post(`${SERVER}/api/v1/works`, {
    headers,
    data: {
      title: 'Harbor Lights Suite',
      type: 'arrangement',
      credits: [{ role: 'arranger', name: 'Cleo Testcase' }],
    },
  });
  expect(created.status()).toBe(201);
  const work = await created.json();

  await page.goto(`/works/${work.id}`);
  await page.getByTestId('publisher-search-start').click();
  await expect(page.getByTestId('search-outcome').filter({ hasText: 'Plain Winds' })).toContainText(
    '1 Treffer',
    { timeout: 30_000 },
  );

  await page.goto('/review');
  await page
    .getByTestId(`review-row-${work.id}`)
    .filter({ hasText: 'Plain Winds' })
    .getByRole('button')
    .click();
  await expect(page.getByTestId('assignment-model')).toContainText('Vom Sprachmodell gelesen');
  await expect(page.getByTestId('assignment-excerpts')).toContainText('Cleo Testcase');
  await page.getByTestId('review-accept').click();
  await expect(page.getByTestId('review-message')).toContainText('Angenommen');

  await page.goto(`/works/${work.id}`);
  await expect(page.getByTestId('edition')).toContainText('FP-004');
  await expect(page.getByTestId('work-kind')).toContainText('Grad 5');
});

// Last: it leaves a job behind, and the tests above count jobs.
// @scenario client-apps > Getting the apps from the server > Windows computer
// @scenario client-apps > Source of the packages > First request
test('getting the app from the server, fetched on first request', async ({ page }) => {
  await signIn(page);
  await page.getByRole('link', { name: 'Einstellungen' }).click();

  // Playwright's desktop Chrome says that it runs on Windows.
  const preferred = page.getByTestId('apps-preferred');
  const row = preferred.getByTestId('app-package-windows-nsis');
  await row.getByTestId('app-fetch').click();
  await expect(row.getByRole('progressbar')).toBeVisible();
  await expect(row.getByTestId('app-download')).toBeVisible({ timeout: 20_000 });

  const download = page.waitForEvent('download');
  await row.getByTestId('app-download').click();
  // The fake release holds the version of the server.
  expect((await download).suggestedFilename()).toMatch(
    /^anthology-desktop-\d+\.\d+\.\d+-windows-x86_64-setup\.exe$/,
  );
});

// No browser runs the installed app here: the test stands in for it and redeems the code the
// link carries. The app's side is proven by e2e/desktop.
// @scenario users > One-time sign-in codes > Code redeemed
test('connecting the app hands a code to it that signs a device in', async ({ page, request }) => {
  await signIn(page);
  await page.getByRole('link', { name: 'Einstellungen' }).click();
  // A link of the app's scheme opens nothing here: note it instead.
  await page.evaluate(() => {
    HTMLAnchorElement.prototype.click = function (this: HTMLAnchorElement) {
      document.body.dataset.opened = this.href;
    };
  });

  await page.getByTestId('connect-app').click();

  await expect(page.getByTestId('connect-opened')).toContainText('Öffnet sich nichts?');
  const origin = new URL(page.url()).origin;
  await expect(page.getByTestId('connect-address')).toHaveText(origin);
  const link = new URL((await page.locator('body').getAttribute('data-opened'))!);
  expect(`${link.protocol}//${link.host}`).toBe('anthology://connect');
  expect(link.searchParams.get('server')).toBe(origin);
  const redeemed = await request.post(`${SERVER}/api/v1/auth/codes/redeem`, {
    data: {
      code: link.searchParams.get('code'),
      device: { name: 'Connected app', type: 'desktop', platform: 'test' },
    },
  });
  expect(redeemed.ok()).toBe(true);
  expect((await redeemed.json()).user.username).toBe(ADMIN.username);

  await page.reload();
  await expect(page.locator('#my-devices-title ~ ul li')).toContainText(['Connected app']);
});
