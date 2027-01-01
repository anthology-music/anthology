# AGENTS.md – client

Rules for the Vue client. The root `AGENTS.md` applies as well.

## Stack

- **Vue 3** with `<script setup lang="ts">` and the Composition API, **TypeScript** strict.
- **Quasar** (UI, PWA, build modes), **Pinia** (state), **Vue Router**, **vue-i18n** (German default, English).
- Desktop: **Tauri 2** (`src-tauri/`, ADR 0025). Mobile: **Capacitor** (`src-capacitor/`), Android only. Native code in `src-tauri/` uses only permissively licensed crates, and MPL-2.0 ones unchanged (ADR 0025; CD ripping: ADR 0018).
- Sheet music: **Verovio** (LGPL-3.0) is loaded as a separate, unmodified, lazily loaded asset – never import it into application chunks (ADR 0014).
- Lists: the in-house `src/components/VirtualList.vue` on a subscription – never `QVirtualScroll` or other virtualizers for server lists: browsers cap element heights (Firefox ≈ 17.9 million px), so the list compresses its scroll area. Give its container a bounded height.
- Local cache: **Dexie** (IndexedDB) on web and desktop, also for the index of offline content;
  the files of offline content belong to the native part of the desktop app.
- Tests: **Vitest** + **Vue Test Utils**, E2E with **Playwright**. Lint: **ESLint** + **Prettier**. Package manager: **pnpm**.

## Structure

```
src/
  features/<domain>/   components, composables and stores per domain (same names as the specs)
  sync/                WebSocket connection, subscriptions, delta handling, local cache
  platform/            the only place that knows the platform (web, desktop app, Android app)
  components/          shared UI components
  i18n/                translations
  styles/              design tokens
```

API types come from `@anthology/api-types` (REST: `paths`/`components` from OpenAPI; WebSocket: `ClientMessage`/`ServerMessage` from the sync protocol schema); never hand-write request/response or message types. Regenerate with `pnpm api-types` at the repository root after server changes and commit the result (CI checks it).

## Setup and commands

- pnpm workspace at the repository root: `pnpm install`, `pnpm lint` (ESLint, Prettier, vue-tsc), `pnpm test` (Vitest), `pnpm build`; `pnpm --filter client dev` for the dev server.
- Web/SPA, the desktop app in `src-tauri/` and the Android app in `src-capacitor/` (ADR 0028).
- Desktop app: `pnpm --filter client exec tauri dev` (with the server running) and `tauri build`
  need Rust (version in `src-tauri/rust-toolchain.toml`) and the system libraries of
  [Tauri](https://v2.tauri.app/start/prerequisites/). Without them, lint, test and build it in the
  container of `tools/desktop-check/` (commands at the top of its `linux.sh`), which also starts it
  with `check.py`. Rust: `cargo fmt --check`, `cargo clippy --all-targets -- -D warnings`,
  `cargo test`.
- The desktop build (`ANTHOLOGY_TARGET=desktop`, set by `scripts/desktop-client.mjs`) uses hash
  routing and writes to `dist/desktop`; `dist/spa` belongs to the web client and the server image.
- Android app (change `android-app`): `src-capacitor/` has a `package.json` and lock file of its own
  (`npm ci`, Node 24); `android/` is committed, its native parts are Kotlin plugins, without
  third-party plugins or Google Play services. `@capacitor/*` is imported only by
  `src/platform/android*`. `node scripts/android-client.mjs` builds the interface
  (`ANTHOLOGY_TARGET=android`, hash routing, `dist/android`) and copies it into the project;
  `--proof` and the Gradle property `-Pproof` add what the tests drive, never in a release.
- Build, unit tests, Android lint and the tests of the installed app (`e2e/android/`) run in the
  image of `tools/android-check/` (commands at the top of its `linux.sh`). The image holds the
  Android SDK: never push it. In it also: `./gradlew ktlint assembleRelease` in
  `src-capacitor/android/` (style: `.editorconfig` there).
  The Gradle build puts the license texts into the `.apk` (`tools/licenses/generate.py
--android-notices`): it needs `python3` 3.11 or newer and the installed client, and fails for a
  component without a text.
- Gradle dependencies: after a change, write `app/gradle.lockfile` and
  `gradle/verification-metadata.xml` anew in that image, with an empty `GRADLE_USER_HOME`, so that
  every file is recorded:

  ```
  ./gradlew -Pproof --write-verification-metadata sha256 --write-locks \
    testDebugUnitTest lintDebug assembleDebug assembleRelease ktlint
  ```

  Check the new entries, then run `tools/licenses/generate.py` (section 4). A new Gradle version
  also needs its `distributionSha256Sum` in `gradle-wrapper.properties`. `@capacitor/core` has one
  version in `package.json` and `src-capacitor/package.json`.

- Every command of the app is named twice: in `src-tauri/build.rs` and in
  `src-tauri/capabilities/`.
- Updates and links (change `app-delivery`) are native; the interface reaches them only through
  `platform().appLink` and `platform().appUpdate` (features/client-apps) and gets no permission
  for the updater plugin itself. `link_take` returns the last link
  `anthology://connect?server=…&code=…` as `{server, code}` once, else `null`; the event
  `connect-link` (no content) says that one arrived while the app runs. `update_state` returns
  `{package, blocked}` (`blocked`: `linux`, `insecure`, `not_installed` or `null`);
  `update_download({token})` asks the stored server (with the app's version and that server's
  origin) and returns `{version}` of a verified
  download or `null`, with the event `update-progress` `{received, total}`; `update_install`
  installs it and restarts, after the interface has taken its way out. Failure codes of the two:
  `not_installable`, `update_failed`, `update_refused`, `unavailable`. The update offer, its
  progress and the way out before installing are in `updateStore.ts`; it asks `GET /apps`
  repeatedly instead of subscribing, so that it also works after a refused protocol.
- Android's update (change `android-app`, decision 9) is the plugin `Update`
  (`platform/androidUpdate.ts`, `UpdatePlugin.kt`) behind the same `platform().appUpdate`:
  `state` returns `{package: 'android-apk', blocked}` (`blocked`: `permission` while the system
  does not let the app install, else `null`), asked again when the app returns to the foreground;
  `allowInstalls` opens that setting. `download({token})` asks the stored server as the desktop
  app does and returns `{version}` of a file that passed the checks (same package, same
  certificates, the announced version, a higher version code) or `{}`, with the event `progress`
  `{received, total}`. `install` hands the file to the system, which asks the user: it answers
  only if nothing is installed, with `cancelled` when the user declines. Failure codes otherwise
  as above (`unavailable`: no server chosen). The interface neither announces anything nor stops
  the music there (`systemAsks`): it has the player report the position before the question.
  In the emulator the cases of an update install what `tools/android-check/linux.sh` builds into
  `.cache/android/update/`, offered by a server that is a release for them
  (`tools/android-check/proof_release.py`, a key made on the spot).
- Offline content (change `offline-sync`, ADR 0027) is native; the interface reaches it only
  through `platform().offlineFiles` (`null` in the web client). The native part keeps one folder
  per server and names files by file key or image ID. Commands: `offline_address` (the address of
  the file service, to which a file name is appended), `offline_refresh`, `offline_list`
  (`{complete, partial}` of `{name, size}`), `offline_download({name, path})` (answers when the
  file is complete; resumes a part), `offline_cancel({name})`, `offline_remove({playing})`
  (deletes what no account's list names, except `playing` and running downloads),
  `offline_free_space` (bytes usable while 5 GiB stay free), `offline_clear`,
  `offline_account_list_get`/`_set({account, list})`, `offline_other_lists_remove({account})`
  (outboxes stay) and `offline_outbox_get`/`_set({account, outbox})` (`null` removes it). The
  event `offline-progress` `{name, received, total}` reports all downloads. Failure codes:
  `unavailable`, `write_failed`, `disk_full`, `refused_path`, `redirected`, `http_status`,
  `connection_lost`, `not_ready` (the server named no length yet: try later), `changed` (the part
  was discarded: try again), `busy`, `cancelled`.
  - `offline_clear` also removes the outboxes: never use it for "Remove everything".
  - Ask for the address before each track, never keep it; call `refresh` before probing whether
    the server can be reached. Both set the proxy of the web engine right on Linux.
- Offline content on Android (change `android-offline`): the package `offline/` of
  `src-capacitor/` and `platform/androidOffline.ts`; `offlineFiles` is set only in the proof build
  until the app plays offline content too. The store follows `store.rs` (both run
  `shared/offline-download-cases.json`) and keeps 1 GiB free. The plugin `Offline` has the methods
  of `OfflineFiles`; lists and outboxes cross the bridge as JSON text. Files for the web view are
  `/_offline/<file key or image ID>` of the app's own origin (`OfflineWebClient`).
  - The app downloads only by an order: `order(order, resume)` replaces the one before (also an
    empty one), `orderState` and the event `order` say what became of it. The account's list is
    written before the order. `runSync` hands over and ends; the controller reads the end of an
    order in a run that orders nothing, or a failed file would be asked for without end.
  - `Downloads` (plain Kotlin, unit-tested) holds the rules, the order (`order.json` next to the
    files, the ticket sealed with the Keystore) and "Stop", which holds until the process is
    started anew or "Sync now". It runs as a user-initiated job from Android 14 on and as a
    foreground service `dataSync` below. Every connection and name lookup is bound to the job's
    network (`bound`). Signing out (`SignInPlugin.delete`) and another server (`ServerPlugin.set`)
    end the order in the native part.
    A lost connection is tried again within the run before the job is left to the system: with the
    screen off, the system may start a rescheduled job minutes after its delay (seen on API 35).
  - The player (`player/`) plays stored files: `StoredQueueSource` stands between the core and the
    server, reads the account's list through `OfflineStore` (`AccountStore`) and answers from the
    device without a connection. `file:` addresses open only names of the store's folder
    (`StoredFileSource`). The queue without a connection is changed with the plugin's `*Stored`
    methods; its rules are those of `localQueue.ts` (`shared/offline-queue-cases.json`, read by
    both test suites). Without stored files of the account the player asks and does as it did.
- The Cargo feature `proof` lets the installed app act without a person for
  `tools/desktop-check/proof.py`. Release packages never have it (`release.py check`).
- Colours come from `docs/design/tokens.css`: `src/styles/tokens.css` imports it and `quasar.config.ts` reads the brand colours from it at build time. Never copy hex values.
- Fonts (Ubuntu, Ubuntu Mono) are self-hosted via `@fontsource`; the app makes no requests to third parties.
- i18n: `src/i18n/de.ts` is the reference, `en.ts` must have the same keys (tested). `src/i18n/setup.ts` creates the instance; boot files only call it, so tests can use it without Quasar CLI.
- Tests mount the whole app (`test/mount.ts`: Quasar, i18n, routes); `test/setup.ts` stubs browser APIs missing in jsdom.
- Install scripts of dependencies must be allowed explicitly in `pnpm-workspace.yaml` (`allowBuilds`).
- A Vitest or Playwright test names the scenarios it proves in `// @scenario <spec> > <requirement> > <scenario>` comments directly above it (`docs/testing.md`); line coverage: `pnpm --filter client test --coverage`.
- End-to-end tests (Playwright, `e2e/`): `ANTHOLOGY_E2E_DATABASE_URL=postgresql+asyncpg://…/<test database> pnpm --filter client e2e`. They start the real server (via uv, ports 8490) on a fresh database with the demo list (`ANTHOLOGY_E2E_DEMO_ROWS`, default 500,000) and a generated library (`ANTHOLOGY_E2E_LIBRARY_TRACKS`, default 20,000), and the client dev server (port 9090); the database must be dedicated to tests. Once per machine: `pnpm --filter client exec playwright install --with-deps chromium`.

## UI rules (from the mockups in docs/design)

- Font **Ubuntu**, numbers/bitrates/paths in **Ubuntu Mono**. Dark theme first, light theme supported. Colors only via design tokens.
- Source shown as an icon at the far left of a row; quality as a badge showing the **effective** quality.
- Status colors always come with an icon or label – never color alone. Selected rows use their own selection background, distinct from status colors.
- Edit mode: checkbox per row, highlighted selection, sticky action bar with the **count** of selected items.
- Touch targets ≥ 44 px; real `<button>`, `<a>`, `<input>`/`<label>` elements; text contrast ≥ 4.5:1.

## Covers

Show covers only with `features/covers/components/CoverImage.vue` (lazy `<img>` of the next thumbnail size up, placeholder with title and artist when there is none or it fails). Rows carry the cover's image ID (`cover`); URLs come from `useImageGrant().url(id, size)`, one signed grant per device that is renewed before it expires (no request per image). Upload helpers live in `features/covers/api.ts` (the file is the raw request body).

## Personal data

Playlists, favorites and history live in `features/personal-data/` (spec: personal-data). REST helpers are in `api.ts`; `usePlaylists()` holds own and shared playlists and own folders as one window each; `useFavoritesStore()` holds the user's favorites as one set (toggled optimistically) for the marks on rows. Every playlist edit answers with an `edit_id`; offer its undo. Entries are moved by drag and drop and by buttons (keyboard, touch) with `moveEntries(ids, after)`.

## Works

Works live in `features/works/` (spec: works): the list (`works.list` with its counters per type), the work page (`works.work`, `.contents`, `.recordings`, `.containers`), persons (`works.persons`, `works.person`, `works.person.works`) and `RecordingWorks`/`PlayerWorks` for track menus and the player (`works.recording`, subscribed only while shown). REST helpers are in `api.ts`. `SearchPicker` finds works or tracks through the search streams. The routes under `/works` share a view keyed by the address, so a link from one work to another mounts the page afresh. "Acquire" links to Streaming with `?source_q=`, which fills the source search.

## Publishers

The publisher administration lives in `features/publishers/` (spec: publishers), a settings section for admins: the list (`publishers.list`) and, for the chosen publisher, the editor, the test search and the activation. The editor's inputs come from `GET /publishers/adapters`; a field the client knows gets a translated label (`publishers.fields.<name>`), any other shows its name, so an adapter plugin needs no client change. A PATCH sends `website` and `adapter_config` together and replaces the whole configuration. Addresses from publisher pages become links only if they are http(s) (`webLink`), with `rel="noopener noreferrer"`; their texts are only interpolated, never bound as HTML.

Catalogue files (`catalogue.ts`, `PublisherCatalogue`, `CatalogueImportDialog`): an adapter with `reads_catalogue` (from `/publishers/adapters`; never decided by its name) needs no website, shows no terms of use and gets the "Catalogue" section; test and activation are blocked while no file was imported. The upload is the raw request body; the dialog reads the preview again for every chosen sheet and heading row, preselects nothing without a recognised heading row, and shows all cells as text. A running import is followed through `job.items` (`PublisherJobProgress`, also used by the test search). Refusals and failed imports are translated by `useCatalogueReasons` (`publishers.catalogue.errors.<code>`, one per code of the server).

Profiles (`profiles.ts`, `PublisherImport`, `PublisherProfile`, `PublisherUpdateDialog`): a read profile fills the form of `PublisherEditor` (`draft`), saving sends the document along; refusals are translated by `useRefusals` (`publishers.profile.errors.<code>`, one per code of the server). The update dialog sends back the compared document, the token and the chosen fields. Profile addresses may contain tokens: shown to admins, never put into messages or logs. `PublisherPlugins` lists the server's plugins only if there are any; field and adapter labels come from `fields.ts`.

Language model (`languageModel.ts`): the settings section provides the answer of `GET /publishers/language-model` to its parts. Which adapters need the model comes from that list, never from their names. Editor, activation, test and list then name model and host, or say "No language model configured" instead of a missing plugin; hits (`from_model`) and review entries (origin `llm`) carry a tag.

The work page also belongs partly to publishers: `WorkEditions` (`publishers.editions`, everyone; hidden while empty, unlinking with undo) and `WorkPublisherSearch` (`publishers.searches`, mounted for editors and admins only; empty without an active publisher, then nothing is offered). The review list shows a `work_assignment` with `WorkAssignmentDetail`, which subscribes `works.work` for the current values; its "All of …" button sets the filter `source` to the publisher's ID from the entry's evidence.

## Data loading

- Every list is a subscription (`useSubscription`) shown with `VirtualList`: counts immediately, skeleton rows for unloaded ranges, only the visible window (+ buffer) requested, rows far outside the window dropped.
- Start from the local cache, then reconcile with deltas. Show a quiet connection state (live / reconnecting / offline).
- Actions are optimistic and roll back on error. "Select all/folder" sends a rule, not thousands of IDs.
- Never block the UI while waiting for the server.
