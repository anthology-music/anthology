# Tasks

## 1. Pull request 1: proof

- [x] 1.1 Project `client/src-capacitor/`, the build `ANTHOLOGY_TARGET=android`, a minimal `platform/android.ts` (server address, sign-in in the memory of the native process), the configuration for plain HTTP and the permission for the local network in the manifest (granted over ADB for now), the origin `http://anthology.localhost` in `APP_ORIGINS`; verify with the API tests of the desktop origins
- [x] 1.2 Field `next` in `playback.state` and `from_entry_id` of the skip, with API types; verify with a stream test, also for the last entry, a zone and a changed queue, and with API tests for a repeated skip (play counted once), the end of the queue and an entry that is gone; the guard lies in `playback.service.skip` and covers `playing` too
- [x] 1.3 The store with `describe`, `prepareNext`, `advanced`, `clear`, `snapshot`, `seekable`, every skip with its entry and the three kinds of failure; expired addresses also for the HTML element; verify with Vitest every row of the tables in decision 5, and: a late row of the old entry, a lost answer, "next" pressed while the player advances, a queue changed meanwhile, a new start while music plays, another server or account, a clock that is wrong, a new start without the server, ten minutes without a network; the existing player tests of web client and desktop app pass unchanged, except for the new rules on failures and the additional field of the skip
- [ ] 1.4 Plugin `Player` with the media service: prepared entry, commands with ID and cancellation, reasons, repeated tries, wake-up of the web view, admitted controllers, unacknowledged changes of track, `onRenderProcessGone` with the interface loaded anew; verify with unit tests
- [ ] 1.5 `client/e2e/android/` and `tools/android-check/`: the proof of decision 5 with FLAC, MP3, plain M4A, and a finished transcode, each with seeking and resuming, and one still being written (seeking not offered, then possible; resuming); screen off, forced idle mode, killed renderer, network cut; stop and revise the design if one of them fails
- [x] 1.5a The tagger keeps the index of a fragmented MP4 valid (`Mp4Family.save()`); verify with files that FFmpeg generates: copy, atomic and in place, growing and shrinking, tagged twice, `tfra` version 0 and 1, several tracks, without an index, with a damaged one
- [x] 1.5b Migration that marks the tagged copies of transcodes as stale; verify that the next request writes them anew and that transcodes, copies of originals and running ones stay
- [ ] 1.6 Workflow `android` with `changes`, build, lint, unit tests, emulator and the final `android checks`; Gradle wrapper checksum, dependency verification, Dependabot for `gradle` and `src-capacitor`; `docs/testing.md`
- [ ] 1.7 License tool for the Gradle dependencies and the workflow `licenses`; verify in `server/tests/test_license_tool.py`
- [ ] 1.8 ADR 0028 (amends 0007, 0025 and 0026), `AGENTS.md`, `client/AGENTS.md`

## 2. Pull request 2: app

- [ ] 2.1 The whole `platform/android.ts` and the parts shared with `desktop.ts`; plugins `Server` and `SignIn` (Keystore, no backup); verify with the table of cases shared with Rust (the workflow `desktop` has to run too), unit tests and Vitest, also with a lost key and a Keystore that refuses; in the emulator over HTTP and over HTTPS with an authority installed by the user
- [ ] 2.2 Permission for the local network with explanation, refusal, withdrawal and coming home; verify with unit tests for routes and address ranges, Vitest per scenario, and in the emulator on API 37
- [ ] 2.3 Going to the background and back: live connection, renewal of the session, wake lock for a renewal under way; verify with Vitest and in the emulator, also when the process ends during a renewal
- [ ] 2.4 Notification, lock screen and headphones, audio focus, unplugging, swiping the app away, zone; verify with unit tests of the service and in the emulator through the media session
- [ ] 2.5 Links with confirmation, saving through the system's dialog, external addresses, Back, system bars and keyboard, no volume slider, page for an old web view, texts that say "computer"; verify with unit tests, Vitest and in the emulator
- [ ] 2.6 Walk through all views at phone width against the mockups `docs/design/Mobile-*.html`, and correct what does not fit
- [ ] 2.7 The app shows the licenses of its own components, those of the Gradle dependencies too, like the desktop app; verify with Vitest and the license tool

## 3. Pull request 3: delivery

- [ ] 3.1 `android-apk` in `packages.py` and `release.py` with its media type, version code, `android.yml` called for tags, version check of the project's files, the job `sign` in the order of decision 8 with inspection, the signed file handed on to `release`; verify in `server/tests/test_release_tool.py` with a throwaway key, also a wrong fingerprint, a proof build and an unsigned file
- [ ] 3.2 Page "Apps" and "Connect app" on Android, `intent://` link; verify with Vitest per system
- [ ] 3.3 Plugin `Update` with its checks, and the interface with `permission` and `cancelled`; verify with unit tests for every refused package, Vitest (permission missing, granted on return, system's question declined) and in the emulator from an older to a newer version, over HTTP and HTTPS, still signed in
- [ ] 3.4 `docs/releasing.md`: Android key, its backup and secrets, registration of the developer, package name and fingerprint with Google
- [ ] 3.5 Manual in both languages: installing with the browser's permission, connecting, local network, playback and battery settings, own certificate, update; walkthrough of "Apps"; `CHANGELOG.md`, roadmap (Google Play, Android Auto, QR code, lock screen for zones), agent notes
- [ ] 3.6 Entry A7 in `docs/acceptance/checklist.md` for a real phone: hours with the screen off, headphones, call, lock screen, swiping away, install and update, permission of the local network; "Only by hand" with reasons
- [ ] 3.7 `traceability update` and `check`, `openspec validate --all --strict`, all linters and tests
