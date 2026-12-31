# Tasks

## 1. Pull request 1: proof

- [x] 1.1 Project `client/src-capacitor/`, the build `ANTHOLOGY_TARGET=android`, a minimal `platform/android.ts` (server address, sign-in in the memory of the native process), the configuration for plain HTTP and the permission for the local network in the manifest (granted over ADB for now), the origin `http://anthology.localhost` in `APP_ORIGINS`; verify with the API tests of the desktop origins
- [x] 1.2 `from_entry_id` of the skip, with API types; verify with API tests for a repeated skip (play counted once), the end of the queue and an entry that is gone; the guard lies in `playback.service.skip` and covers `playing` too
- [x] 1.3 Failures in browser and desktop app: a lost network marks no track, an expired address is renewed before resuming, every skip names its entry; verify with Vitest; the existing player tests pass unchanged, except for these rules
- [x] 1.3a Server: `POST /playback/player-ticket` and `POST /playback/progress` with the shared choice of entries and addresses, the lifetime of addresses from the setting; the field `next` of `playback.state`, made for the first version, goes again with its test; verify with API tests: guard for skip and report, no entry with a report and with a skip, play counted once when sent twice, end of the queue, entry gone, nothing current, no transcode without `addresses`, undeliverable entry, zone chosen; ticket expired, renewed, of another device, after signing out and blocking, not accepted elsewhere, and no media or image address accepted here
- [x] 1.3b The interface as remote control of the player (`platform().player`): starting, choosing, removing, moving, zone, signing out, `hold` and its failure, a player that holds nothing, rows that lead to one `sync` and no loop, visibility, taking over after a new start; the native branches of the store, `nativePlayer.ts` and the native members of `AudioLike` go; verify with Vitest, also that no row starts a load and that nothing is reported for the own queue
- [x] 1.4 Player in Kotlin with the media service: `QueueSource` and its client of the endpoint, the rules of decision 5, admitted controllers, wake locks, `onRenderProcessGone` with the interface loaded anew when visible; verify each rule with unit tests, also: no entry, answers with several unanswered changes, `hold` running out, seeking back after half of a track, the end of the queue on an entry that cannot be delivered, a pause during `sync(true)`, removed entries, expired addresses, a refused ticket
- [x] 1.5 `client/e2e/android/` and `tools/android-check/`: the proof of decision 5 on API 37.2 and 35, and each format and transcode with seeking and resuming; stop and tell the maintainer if one of them fails
- [x] 1.5a The tagger keeps the index of a fragmented MP4 valid (`Mp4Family.save()`); verify with files that FFmpeg generates: copy, atomic and in place, growing and shrinking, tagged twice, `tfra` version 0 and 1, several tracks, without an index, with a damaged one
- [x] 1.5b Migration that marks the tagged copies of transcodes as stale; verify that the next request writes them anew and that transcodes, copies of originals and running ones stay; renumbered to 0036 after pull request #116, and the proof then no longer changes the table of entries
- [x] 1.6 Workflow `android` with `changes`, build, lint, unit tests, emulator and the final `android checks`; Gradle wrapper checksum, dependency verification, Dependabot for `gradle` and `src-capacitor`; `docs/testing.md`
- [x] 1.7 License tool for the Gradle dependencies and the workflow `licenses`; verify in `server/tests/test_license_tool.py`
- [x] 1.8 ADR 0028 (amends 0007, 0025 and 0026), `AGENTS.md`, `client/AGENTS.md`

## 2. Pull request 2: app

- [x] 2.1 The whole `platform/android.ts` and the parts shared with `desktop.ts`; plugins `Server` and `SignIn` (Keystore, no backup); verify with the table of cases shared with Rust (the workflow `desktop` has to run too), unit tests and Vitest, also with a lost key and a Keystore that refuses; in the emulator over HTTP and over HTTPS with an authority installed by the user
- [x] 2.2 Permission for the local network with explanation, refusal, withdrawal and coming home; verify with unit tests for routes and address ranges, Vitest per scenario, and in the emulator on API 37
- [x] 2.3 Going to the background and back: live connection, the renewal of the session as a request of the native part, which stores the token before it answers; verify with Vitest and in the emulator, also when the process ends during a renewal
- [x] 2.4 Notification, lock screen and headphones, audio focus, unplugging, swiping the app away, zone; verify with unit tests of the service and in the emulator through the media session
- [x] 2.5 Links with confirmation, saving through the system's dialog, external addresses, Back, system bars and keyboard, no volume slider, page for an old web view, texts that say "computer"; verify with unit tests, Vitest and in the emulator
- [x] 2.6 Walk through all views at phone width against the mockups `docs/design/Mobile-*.html`, and correct what does not fit
- [x] 2.7 The app shows the licenses of its own components, those of the Gradle dependencies too, like the desktop app; verify with Vitest and the license tool

## 3. Pull request 3: delivery

- [x] 3.1 `android-apk` in `packages.py` and `release.py` with its media type, version code, `android.yml` called for tags, version check of the project's files, the job `sign` in the order of decision 8 with inspection, the signed file handed on to `release`; verify in `server/tests/test_release_tool.py` with a throwaway key, also a wrong fingerprint, a proof build and an unsigned file
- [x] 3.2 Page "Apps" and "Connect app" on Android, `intent://` link; verify with Vitest per system
- [x] 3.3 Plugin `Update` with its checks, and the interface with `permission` and `cancelled`; verify with unit tests for every refused package, Vitest (permission missing, granted on return, system's question declined) and in the emulator from an older to a newer version, over HTTP and HTTPS, still signed in
- [x] 3.4 `docs/releasing.md`: Android key, its backup and secrets, registration of the developer, package name and fingerprint with Google
- [x] 3.5 Manual in both languages: installing with the browser's permission, connecting, local network, playback and battery settings, own certificate, update; walkthrough of "Apps"; `CHANGELOG.md`, roadmap (Google Play, Android Auto, QR code, lock screen for zones), agent notes
- [x] 3.6 Entry A7 in `docs/acceptance/checklist.md` for a real phone: hours with the screen off, headphones, call, lock screen, swiping away, install and update, permission of the local network; "Only by hand" with reasons
- [x] 3.7 `traceability update` and `check`, `openspec validate --all --strict`, all linters and tests
