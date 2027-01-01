# Agent notes

Shared working memory for AI coding agents (Claude Code, opencode and others).
Agents do not use a tool-specific memory for this repository; anything worth remembering
across sessions goes here, so every agent and every maintainer sees the same state.

## How to use this file

- Read it at the start of a session, after `AGENTS.md`.
- Update it when a session ends with a new state: finished or started work, a decision
  the maintainer made in conversation, a working convention, a pitfall.
- Keep entries short and current. Delete what is no longer true instead of appending corrections.
- Do not duplicate what the repository already records: behavior belongs in `openspec/specs/`,
  decisions in `docs/adr/`, plans in `docs/roadmap.md`, history in git.
  Link to those instead.
- English only, like everything else in the repository. No credentials, no personal data.

## Current state

_Last updated: 2026-12-31_

- **Milestone 1 (Foundation)** is implemented: server skeleton, sync protocol with progressive
  loading, users and devices, jobs (core and view), client foundation with sign-in, sync layer and
  virtual list, tagger service and client, runnable pod with multi-arch images and CI smoke tests
  (archived changes in `openspec/changes/archive/`, last merge PR #14 `pod-and-ci`).
- **Open changes** in `openspec/changes/` are mostly spec work from the concept phase; their
  implementation tasks wait for the milestone they belong to. Partially implemented:
  - `signed-media-urls` – signing, revocation and WebSocket token renewal done; protecting the
    media endpoints (2.2) waits for the HLS endpoints; client URL refresh (3.1) and the
    zone-bound per-track URLs (3.2, `raumfeld-output`) are done.
  - `media-delivery-wording` – only the audio extraction from videos (2.1) is open (video, milestone 4).
- **Library:** `library-core` is merged (PR #15). Decided with the maintainer: one artist per
  recording and one album artist per release, with the credited text kept as display text.
- **Library views:** `library-views` is merged (PR #16).
- **Archived:** `managed-and-referenced-originals` (PR #17); 2.3 (tag writes into referenced
  files) was done with `tag-editing`. Replacing a managed original by a better acquisition is
  covered by `effective-quality-duplicate-checks` (CD import and sources).
- **Archived:** `metadata-lookup` (PR #18; the refresh 2.4 was done with `tag-editing`). A
  message broker was considered for the limiter and rejected (see its design).
- **Archived:** `recording-identification` (PR #20), `library-import-folders` (PR #21) and
  `quality-based-replacement` (PR #24); their last tasks were done with `review-list`.
- **Open, implemented in part:** `quality-analysis-core` (PR #22 merged). Open: source
  plausibility (`sources`), lossless reduction. The automatic analysis after imports was removed
  again (ADR 0022).
- **System maintenance:** `system-maintenance` is merged (PR #25): job schedules (`job_schedules`,
  scheduler task per process, installation time zone `ANTHOLOGY_TIME_ZONE`) and the library
  maintenance job with grace period and safety limit.
- **Open, implemented in part:** `review-list` (PR #26 merged). Open: producers of
  works/publishers, sources and sheet-music (3.6–3.8).
- **Archived:** `tag-editing` (PR #27, #28; 3.3 with `context-tags-on-delivery`). Decided with
  the maintainer: genres per recording; changing the album of selected tracks moves them.
- **Archived:** `search` (PR #29). Decided with the maintainer: library items only (artists, albums, tracks; album and artist context); works,
  videos, playlists and their filters join with their domains (`docs/roadmap.md`); offline
  search moved to `offline-sync`; the server is the only parser of the syntax.
- **Archived:** `local-playback` (PR #30): listening in the browser. Decided with the maintainer: originals only until transcoding
  (milestone 3), the queue lives on the server (one per user and device), play history and
  counts follow with `personal-data`. `signed-media-urls` 3.1 is done; its 2.2 is done for
  originals only.
- **Archived:** `transcoding-delivery` (PR #31 and the tagged copies): transcodes by device
  bitrate and formats, streamed while written, tagged per context through the tagger. Decided
  with the maintainer: streaming, tagging now, declared quality before the analysis.
  `playable-delivery-format` is archived (its 3.3 was done with `raumfeld-output`).
- **Archived:** `source-service-adapter` (PR #33 and the orders pull request) and
  `external-source-services`: interface v1 with the fake service in `tools/fake-source-service/`,
  detection, encrypted logins (shown masked once stored), search and links with duplicate status,
  source status with reasons for every user, orders with a download job, an import that confirms
  itself, outcomes and the source per original. `effective-quality-duplicate-checks` 2.1 (CD
  import) stays open.
- **Archived:** `context-tags-on-delivery` (branch `feat/context-tags-on-delivery`): track
  downloads as cached context-tagged copies of the original, album downloads as streamed zips
  with temporary copies, WAV and AIFF in the tagger (interface 1.1). Decided with the
  maintainer: tagger extended for WAV/AIFF, copies without cover until `covers` (now embedded), track and album
  downloads, every signed-in user may download.
- **Implemented, open until the hardware check:** `raumfeld-output` (PR #36 server, branch
  `feat/raumfeld-output-client` client and end-to-end test). Decided with the maintainer: SSDP
  discovery plus manual host addresses, the zone takes over the queue, full zone management,
  two pull requests. The maintainer checks it against real Raumfeld speakers once the first
  release is published; do not archive the change before that.
- **Archived:** `covers` (PR #38 server and the client pull request): image store, the ranked
  `cover` field, fetch job with backfill, gallery, thumbnails with one image grant per device,
  covers in lists, player, copies and DIDL-Lite. Decided with the maintainer: gallery included,
  a backfill job at start, two pull requests; embedded covers rank lowest among the automatic
  sources, only people's choices are protected; without the tagger the job skips embedded
  images and the uncovered releases are fetched again when it is back.
- **Implemented, open until its waiting tasks are done:** `personal-data` (PR #42 server and
  the client pull request): playlists with folders, fractional keys, undo, streams and files;
  favorites; plays counted from queue positions, also on zones; the client's playlists, favorite
  marks and history. Decided with the maintainer: iTunes ratings (3.3) and favorite works (3.4)
  wait for the iTunes import and `works`; undo of playlist edits; two pull requests. 3.4 is done;
  archive once 3.3 is done (or moved to the iTunes import change).
- **Released:** `first-release` (archived 2026-10-30): 0.1.0 and 0.1.1 are published as
  pre-releases (images on ghcr.io, public; Compose and Quadlet packages on the release page;
  manual at https://anthology-music.github.io/anthology/, `/v0.1/` and `/next/`). 0.1.1 fixes the
  Compose installation on SELinux hosts. Pre-releases continue until the license review
  (ADR 0004). A release follows `docs/releasing.md`; after a tag, install the Compose package on
  an SELinux host as well (the CI smoke tests run on Ubuntu without SELinux).
- **Done:** `works-core` (PR #51, archived 2026-12-05): works, persons, relations, recording
  links, works from MusicBrainz (job `works_fetch`), the works streams, works in the search,
  favorite works (`personal-data` 3.4 done), the client's works pages and the manual page.
  Decided with the maintainer: MusicBrainz works automatically without review, persons as
  entities (separate from library artists). Milestone 4 continued with publishers.
- **Archived:** `source-device-login`: device logins and
  logout in the source service interface, needed by Tidal in `anthology-source-streamrip`,
  which implements it. Decided with the
  maintainer: tokens stay in the service, in a state volume of its own; an order of a
  logged-out source waits instead of failing; a cancelled order imports its downloaded tracks
  and its incomplete files are always deleted.
- **Archived:** `test-traceability`: tests name the
  scenarios they prove (`docs/testing.md`), `tools/traceability/` checks it in CI, and
  `tools/traceability/gaps.txt` lists the scenarios without a test (it only gets shorter; the
  first references are in `sources` and `jobs`). Decided with the maintainer: a corrected heading
  moves its entry without a test, a failed acceptance entry before the tag blocks a release, and
  the maintainer makes the checks listed in `docs/testing.md` (CI) required on `main`. Cover all
  scenarios of a requirement that a change touches. Open changes planned without references
  add them with their implementation.
- **Publisher registry** is implemented (change `publisher-registry`: registry, generic adapters,
  safe requests, test search, settings section for admins, manual).
- **Publisher editions** is implemented (change `publisher-editions`: search by hand and daily,
  matching, editions, work assignments in the review list, search filter `publisher`, work page
  and manual; archived). Decided with the maintainer:
  - a search for an original ignores hits that are arrangements of it (suggesting a new work: issue #72);
  - a hit confirmed by ISWC or ISMN is linked and fills empty fields without review; credits and
    the original go to the review list;
  - a name on a page is matched to the existing person if exactly one has that name, and the
    suggestion shows it;
  - accepting may create a missing original as a new work if the suggestion shows it;
  - a rejection holds for that publisher's product only;
  - a product can belong to several works, and has one composer and any number of arrangers;
  - a manual search may use stored pages (30 days), and a publisher registered again takes over
    its kept editions.
- **Publisher profiles and plugins** is implemented (archived change `publisher-profiles`: import from a
  file or address, updates with a choice per value, plugins from `/data/plugins`).
  CSV/Excel import became `publisher-catalogue-import`; the LLM extractor was
  `publisher-adapters-core-split`.
- **Publisher catalogue import** is implemented (change `publisher-catalogue-import`: adapter
  `catalogue_file`, CSV/`.xlsx` upload with column assignment, search in the imported products,
  what follows a new file, manual). The admin may choose any of the first 20 rows as heading
  row; another website of such a publisher closes its undecided suggestions; a rejected
  addition may come back if the product's key changes.
- **Language model extractor** is implemented (archived change `publisher-adapters-core-split`,
  ADR 0024: client in `core/language_model.py`, adapter `language_model`,
  `tools/fake-language-model`, client, manual). It has never run against a real model: the trial
  by hand with one self-hosted and one hosted model is open (`docs/acceptance/checklist.md`, A5).
- **Desktop app** is implemented (archived change `desktop-app`, ADR 0025: server page, credential
  store, tray, packages for Linux, Windows and macOS in every release). Its check by hand on the
  three systems is open (`docs/acceptance/checklist.md`, A6), above all on Windows and macOS.
- **Delivery of the apps through the server** (change `app-delivery`, archived): signing (ADR 0026),
  server module `client_apps`, page "Apps", sign-in codes, "Connect app" and updates in the app.
  It should be in the first release with the app, or its first users have to update by hand. Its
  checks by hand (connect and update per system, the system's question on macOS) are in
  `docs/acceptance/checklist.md`, A6. Decided by the maintainer: Android is the only mobile app,
  and macOS may ask for the password after each update of the app (no paid certificate).
  **The maintainer still has to create the release key** (`docs/releasing.md`, Once per
  repository): until then `RELEASE_KEY` and the app's `pubkey` are empty and every tag stops.
- **Offline content in the desktop app** (change `offline-sync`, ADR 0027): server, native file
  store and interface, archived. The client feature is `client/src/features/offline/`; the player
  talks to it through `features/playback/offlineSupport.ts`. Its check by hand is step 13 of A6.
- **Android app** (change `android-app`, archived; ADR 0028): a Capacitor project with Kotlin
  plugins and a Media3 player that follows the queue itself, checked in an emulator
  (`tools/android-check`, workflow `android`); signed `.apk` with every release
  (`tools/release/apk.py`), page "Apps" and an update from the user's server. Agreed with the
  maintainer: distribution through the own server and GitHub first, Google Play later; swiping the
  app away stops the music; it goes on by itself after up to ten minutes without a network; no
  volume slider on the phone; offline content: see the next item.
  Agreed for narrow windows, also in the browser: navigation at the bottom, the actions for selected
  tracks in its place while editing (`components/PhoneActions.vue`); a player bar of one row with a
  large player view comes later as a project of its own.
  **What the maintainer still has to do** (`docs/releasing.md`): create the Android key and back it
  up, put it and its password into the environment `release`, and give the fingerprint to
  `tools/release`; until then every tag stops, as it does without the release key. Also to decide,
  both before the first release with the app: registering as a developer with Google (needed for
  installations from 2027 on) and the final package name (`io.github.anthology_music.anthology` for
  now; it also stands in `features/client-apps/connect.ts`). Its check by hand on a real phone is in
  `docs/acceptance/checklist.md`, A7.
- **Offline content in the Android app** (change `android-offline`, in progress, three pull requests):
  server and player rules, and the native store and downloads, are merged. The third is built by
  two sides in parallel against the table "The bridge" (design decision 5): the native joining
  (tasks 3.1, 3.2, 3.6) and the interface (3.3 to 3.5, 3.7). The interface offers offline content
  in every build, to a server with the feature `offline-player`, so it must not be released
  without the native side. Real phones have not been tried.
- **Implemented and archived:** `interrupted-sign-in-renewal`: a replaced refresh token
  is accepted again until its replacement, or the access token issued with it (claim `rn`), was
  used; clients store a renewed sign-in before using it. Decided with the maintainer: this rule
  with its price (ADR 0015). Server tests of renewals are in `tests/test_users_renewal.py`,
  helpers in `tests/renewal_helpers.py`.
- **Next:** see `docs/roadmap.md` (milestone 3: apps and offline storage; milestone 4).
  `effective-quality-duplicate-checks` covers CD import and sources only; it waits for them.

## Working conventions

- One OpenSpec change per branch and pull request; branch name `feat/<change-name>`.
- Implementation commit (`feat(<domain>): …`), then a separate archive commit
  (`chore(specs): archive <change-name>`) on the same branch before merging.
- Changes go through the roles in `CLAUDE.md`: architect review of the spec, implementation,
  acceptance, archive commit, and only then the pull request.
- Fixes found during CI go into the same branch as `fix(<scope>): …` commits.

## Notes and pitfalls

- Offline content, client: `offline_clear` also deletes the outboxes (plays not yet sent); it is
  only for leaving a server. "Remove everything" removes marks and unneeded files instead.
- The address of the native file service holds a secret: ask for it before each use, never keep
  or log it.
- `fake-indexeddb` needs real macrotasks: one `flushPromises` does not finish a read, use
  `vi.waitFor`. Tests of offline content clean up with `cleanUp()` of `client/test/offlineApp.ts`.
- The search folds texts as `server/anthology/search/normalize.py` does; both foldings are tested
  against `server/tests/search_folding.json`.
- The WebDriver test reaches a disk with less than 5 GB free by linking the app's offline folder
  into `/dev/shm` of the container, and breaks connections with `client/e2e/desktop/breakableProxy.ts`.
- The dev box delegates only the `pids` cgroup, so `podman --memory` fails; limit cargo with
  `CARGO_BUILD_JOBS`.
- Packages of the desktop app are built with `--config src-tauri/tauri.package.conf.json`; without
  it they lack the license texts (`tools/desktop-check/linux.sh` shows the commands).
- A candidate such as `0.2.0-rc.1` sorts after `0.2.0` as a `.deb`: apt sees the final version as
  a downgrade.
- The WebDriver test of the desktop app runs against the real server, but pull requests that change
  only the server do not start the workflow `desktop`; a break shows on `main`.
- The end-to-end server (`client/e2e/start-server.sh`) runs the source tree as a release with a
  fake release of generated packages (`server/tests/client_apps_helpers.py`), so About shows a
  build version there.
- The release key is secret of the environment `release` only; the job `sign` of `images.yml` is
  the one job that uses it. Tests sign with throwaway keys (`server/tests/release_signer.py`;
  what the real CLI signed is in `server/tests/fixtures/release_signing`).
- Web engines treat loopback as secure: what concerns plain HTTP from the desktop app has to be
  tried against another address (`tools/desktop-check` takes the computer's LAN address).
- `.claude/CLAUDE.md` and `*.local.md` are git-ignored and private; never reference them.
- If `openspec` is not on the `PATH`, run it as `npx -y @fission-ai/openspec@latest …`.
- On PostgreSQL a change committed just before a subscription is numbered after it, so the
  first delta may repeat the snapshot state. Protocol tests must wait for the delta with the
  expected content, not take the first one.
- Playwright's Chromium needs system libraries that a dev container may lack. Without
  installing them, run the browser in a container and connect to it:
  `podman run -d --rm --network host --init mcr.microsoft.com/playwright:v<version>-noble
  npx -y playwright@<version> run-server --port 3333 --host 127.0.0.1`, then run the E2E tests
  with `PW_TEST_CONNECT_WS_ENDPOINT=ws://127.0.0.1:3333/` (version = `@playwright/test`).
- `patches/` holds a pnpm patch for one exact Vitest version (reason in `pnpm-workspace.yaml`, issue #92). An
  update of Vitest fails to install until the patch is removed or renewed.
- The E2E demo-list test jumps to row 250,000; keep `ANTHOLOGY_E2E_DEMO_ROWS` at its default.
- SQLite "database is locked" in tests: a task cancelled during a write leaves the database locked
  after its connection is closed (in a thread of its own), until its last statement is
  garbage-collected; one `gc.collect()` can come too early. `clean_db` waits with
  `tests.db_helpers.unlocked()`; tests that stop an app or its job runner and then write must
  do the same.
- Killing a PostgreSQL test run leaves its backend running (e.g. a `COPY` of the 500,000-track
  seed); the next run then blocks or crawls. Terminate leftover sessions first:
  `select pg_terminate_backend(pid) from pg_stat_activity where datname='anthology-test'`.
- Tests that write much (the four server parts, several environments) fill a `/tmp` in memory:
  put `--basetemp` under the git-ignored `.cache/` of the worktree.
- `kill -STOP` of a web view's renderer while it draws blocks the Android app's main thread, and
  the player with it: in tests stop it only once no frame is drawn (`client/e2e/android`).
- In a container with `--network none` the emulator's mobile radio never attaches (35 and 37.2);
  an internal podman network with `--ipv6` gives it one without reaching the internet.
- The Android emulator on GitHub has no mobile network, and with the screen off Android does not
  look for the Wi-Fi for minutes: after airplane mode start a search (`cmd wifi start-scan`).
- The proof's proxy runs in the test process, and every `adb` call blocks it: it then closes idle
  connections late and may forward requests of an app that has already been ended.
- Bulk loads on PostgreSQL after a small load: the planner keeps sequential-scan plans for the
  foreign key checks from the small tables' statistics, so the load becomes quadratic (the
  500,000-track seed took over 16 minutes in CI). `seed_library` runs ANALYZE after its first
  batch; do the same in any other bulk load.
- Foreign keys with `ON DELETE SET NULL`/`CASCADE` need an index on the referencing column;
  without it, deleting many rows scans the referencing table once per row.
- Right after a bulk load PostgreSQL has no statistics; avoid correlated `UPDATE`s over large
  fresh tables (compute values while loading instead).
- A `.venv` created outside the dev container may not run in it (missing `libpython`); leave it
  and set `UV_PROJECT_ENVIRONMENT` to a scratch folder.
- `pkill -f <pattern>` also matches the shell running it when the pattern is in the command.
- No `session.begin_nested()` (savepoints): with aiosqlite they left a transaction open and
  other writers ran into "database is locked". Validate first, then write.
- `ON CONFLICT … WHERE` for a partial unique index must repeat the index predicate literally
  (`index_where=text(…)`); with bound parameters PostgreSQL finds no matching index.
- A PostgreSQL test database left at an earlier draft of a revision cannot be migrated down
  (the test session starts with a downgrade). Reset it:
  `drop schema public cascade; create schema public;`.
- Link probes and hardlinks need source and target in one mount: Linux refuses `link()` and
  reflinks across mount points (`EXDEV`), even on the same disk. Tests simulate `EXDEV`.
- SQLAlchemy `before_commit` handlers may run synchronous SQL under the asyncio extension
  (the search index uses it); select columns, not entities, there: bulk updates with
  `synchronize_session=False` leave loaded entities stale.
- Search performance at 500,000 tracks depends on narrow document rows and partial GIN indexes
  per item type; check `tests/test_search_performance.py` after changing documents or queries.
- Apps created in server tests get lookups pointed at a closed port (autouse fixture
  `offline_lookups` in `tests/conftest.py`); before, a job in a test could reach the real
  MusicBrainz and time out in CI.
- The local FFmpeg must have the `chromaprint` and `hash` muxers (build the `ffmpeg` stage of
  `server/Containerfile` with `podman build --target ffmpeg` and copy `ffmpeg`/`ffprobe` out).
  That build has no `lavfi` and no MP3/Vorbis/Opus encoders, which the tagger tests need: run
  them in a container, e.g. `python:3.12-slim` with Debian's `ffmpeg`, from a copy of
  `services/tagger` in the scratch directory (SELinux labels of the repository fail with `:Z`).
- `tests/test_health.py` downgrades the schema to base; it needs empty tables (`clean_db`).
- The manual's walkthrough (`pnpm --filter @anthology/manual walkthrough`) uses the end-to-end
  server and database like `pnpm --filter client e2e`; do not run both at the same time. The
  manual's code is formatted with its own `prettier` (`pnpm --filter @anthology/manual lint`).
