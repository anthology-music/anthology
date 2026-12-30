# Design

## Context

- The client asks `client/src/platform/` for abilities (ADR 0025); features never ask for the platform.
- The play queue lives on the server; `features/playback/store.ts` follows `playback.state`, loads the current entry into an `AudioLike` and sends every skip over REST. The signed addresses live for an hour.
- Packages are signed with the project's minisign key and offered by the server (ADR 0026).
- Facts from the documentation, read on 2026-12-30:
  - Capacitor 9 is the current version: at least Android 8.0 (API 26), target API 37, Node 24 for its CLI. Quasar supports it.
  - Google Play requires target API 36 since 2026-08-31.
  - Apps with target API 37 need the runtime permission `ACCESS_LOCAL_NETWORK` for everything in the local network; web views inherit it. Without it connections time out.
  - Android 17 silences background audio without a visible activity or a foreground service; Media3's `MediaSessionService` is the recommended way.
  - Google's developer verification: from 2027 on worldwide, certified devices install and update only apps whose package name and key a verified developer has registered, also outside Google Play. The only exceptions are ADB and a one-time "advanced flow" of the user. A free account covers at most 50 devices, the full one costs 25 USD.

## Goals / Non-Goals

**Goals:** music that plays for hours with the screen off; the same interface and rules as on the desktop; a native layer as thin as there; a base on which `android-offline` only adds files.

**Non-Goals:** see proposal.md.

## Agreed with the maintainer (2026-12-30)

- Offline content follows as a change of its own (`android-offline`).
- The app is distributed through the user's server and GitHub first; Google Play comes later.
- Swiping the app away stops the music; after a gap in the network it goes on by itself for up to ten minutes; the volume slider is hidden on the phone.
- The Android SDK's license is accepted on the maintainer's behalf in a local container and in the project's checks on GitHub, which download the SDK on every run. The SDK is not passed on.

Still open: the registration as a developer with Google (needed before the first release with the app) and the package name (provisional until then).

## Decisions

### 1. Capacitor, with native parts of our own

ADR 0007 names Capacitor; it stays. The project lies in `client/src-capacitor/` (`android/` committed). The native parts are Kotlin plugins inside the app, one per ability: `Server`, `SignIn`, `Player`, `Link`, `Save`, `Update`. No plugins of third parties, no Google Play services: the app also runs on systems without them.

*Alternative:* Tauri on Android would reuse the Rust code for server check and downloads. But the parts that matter here (media service, credential store, permissions, package installer) are Kotlin in either case, and Tauri's file service, tray, updater and credential store do not apply to Android.

The build is `ANTHOLOGY_TARGET=android`: hash routing, `dist/android`, loaded by `loadPlatform()` as `platform/android.ts`. The web client and the desktop app contain none of it. What `desktop.ts` and `android.ts` share (check of the server including the web engine's own request, session storage with its fallback) moves to a common file. `@capacitor/core` is a dependency of the client that only `platform/android*` may import; the lint rule for `@tauri-apps/*` gets it too.

`src-capacitor/package.json` has a lock file and a Dependabot entry of its own. Capacitor's CLI needs Node 24, so the workflow `android` and its container use it; everything else stays as it is.

### 2. Origin `http://anthology.localhost`

Capacitor serves the interface on `https://localhost` by default. From there the web engine blocks requests and WebSockets to a server over plain HTTP as mixed content, and `allowMixedContent` is not meant for production. The app therefore uses `androidScheme: http` and `hostname: anthology.localhost`, as the desktop app does on Windows. The page is never fetched over a network: Capacitor answers it inside the app. Addresses below `localhost` count as a secure context.

The server accepts exactly this origin in `APP_ORIGINS`. A name of its own instead of `http://localhost` separates it from the many programs that use `localhost`; the server uses no cookies, so the origin alone gives nobody anything. Older servers refuse the app; the existing outcome "too old" says so.

### 3. Network security

A `network_security_config` in the app:

- trust anchors `system` **and** `user`: Android apps ignore certificates installed by the user by default, but the spec demands the certificates the system trusts, and "Certificate of the operator" depends on it;
- cleartext is permitted, because the address is the user's choice. The rules that protect it stay in our code: HTTPS preferred, never from HTTPS to HTTP, confirmation for HTTP. `Server.check` repeats them natively, as in the desktop app, and shares its table of cases as test data.

Navigation: only the app's own origin loads in the web view; every other address goes to the system's browser. Remote content never reaches the bridge. `Player` and `Update` accept only addresses of the stored server and follow no redirects. The media service admits only our app and the system's controllers, and gets covers as image data: an address would hand other apps a signed one. The Content Security Policy equals the desktop app's. `webContentsDebuggingEnabled` is off in release builds.

### 4. Permission for the local network

The app targets API 37 and declares `ACCESS_LOCAL_NETWORK`. It asks only when it needs to: `Server.check` resolves the address; if it lies in a local network and the permission is missing, the interface first explains and then the system asks. This holds for the address typed, the link, and a server whose public name resolves to a local address at home.

- **Local** is what the system reaches without a gateway: an address in a directly connected route of the current network (`LinkProperties`), which covers global IPv6 addresses at home too, and the private, link-local, unique-local and shared (100.64.0.0/10) ranges and `.local` names.
- Refused: the check ends with the new outcome `local_network` and the interface names the reason and opens the app's settings.
- Withdrawn later, or first needed when the user comes home: the platform is asked for the reason whenever the live connection is lost, when the app returns to the foreground and on the page "Server not reachable"; the notice shows the same explanation.
- Below Android 17 there is no such permission and nothing is asked.

`ServerCheck.outcome` gets the value; `ServerControl` gets `allowLocalNetwork()` (null on other platforms).

### 5. Playback: Media3 instead of the web engine

`<audio>` in a web view has no media session of the app, is silenced by Android 17 without a service, and waits for JavaScript at every change of track. The app plays with ExoPlayer in a `MediaSessionService`: foreground service `mediaPlayback`, notification, lock screen, headphone buttons, audio focus, pause when headphones are unplugged, wake locks for processor and Wi-Fi while playing.

**The queue stays where it is.** The store keeps deciding what plays; the native player is a second `AudioLike`, chosen by the platform through `setAudioFactory`. `AudioLike` gets optional members that the HTML element does not have:

| Member | Use |
|---|---|
| `describe(track)` | title, artist, album and cover for the notification |
| `prepareNext(item \| null)` | the next entry: its ID, address and description |
| `goOn(to)` | go to the prepared entry now, if it is `to`; playing or paused stays, and `advanced` reports it |
| `clear()` | end playback, prepared entry, notification and stored addresses |
| `snapshot()` | what the native player holds, for an interface that starts anew: server, account, entry, position, whether the user wants sound, and changes of track (`from`, `to`, end position) that the store has not acknowledged |
| `seekable`, with an event | whether the bar offers seeking; the HTML element is always seekable, as today |
| event `advanced` | the player has gone on to the prepared entry by itself; names both entries and the end position |
| `failure` (at `error`) | `network`, `expired` or `source` |
| `reason` (at `pause` and `play`) | `interrupted` (call, another app's sound), `unplugged`, `focus_lost`, `user` (the system's controls; for a pause also the ten minutes without a network) or none (the interface asked for it, or a track ended) |

Creating an `AudioLike` touches nothing native (`playableFormats()` creates one too). The bridge is asynchronous and `canPlayType` is not, so the formats the device decodes are read once in `loadPlatform()`; ALAC and AIFF are named only if the device has a decoder.

**Change of track.** The player goes on by itself; the interface has the length of a whole track to follow. `loaded` then runs ahead of the server, which it never does today, and a relative skip that arrives twice or late would move the queue too far. `POST /playback/skip` therefore gets the optional field `from_entry_id`: under the queue's lock, if the current entry is another one, the server changes and counts nothing and answers with the current entry. The store sends it with every skip of its own queue (`advanced`, `ended`, next, previous), so that a skip may be repeated when its answer got lost, and each play is counted once. Only the Android app repeats skips, because its servers always know the field; web client and desktop app send it but repeat nothing, as today. (Two absolute reports instead would count twice: `set_state` forgets the counted play when the entry changes.)

On `advanced` the store sends the skip with the position at which the last entry ended and holds `pendingAdvance {from, to, endPosition}` until the answer arrives:

- Rows of `playback.state` that name `from` are ignored, except those that name a zone; other reports wait.
- If the answer names another entry than `to`, the queue was changed, and that entry is loaded.
- A waiting command whose `from` has been left already is dropped.
- Choosing a zone, starting a queue and choosing an entry wait for it first; otherwise the old entry would be handed over.

The interval of the reports, which slows down on a hidden page, is checked at `timeupdate` too.

**What is prepared.** One entry, renewed when the next one changes:

| State | Rule |
|---|---|
| no next entry, or one without address or playable format | nothing is prepared |
| own queue of the app (`local`), `awaited` or `finishing` | nothing; `ended` takes today's path |
| the prepared address expires before the current track ends | prepared again before |
| next track shorter than the store's reaction | `ended` leads to `step(1)` as today |
| a zone is chosen, sign-out, change of the server | `clear()`, after `leave()` has read the position |

The description comes with the state: `PlayQueueStateRow` gets the additional field `next` (a track row or null). An older server does not send it; then nothing is prepared.

**Commands from outside** (notification, headphones). Play, pause and seeking act natively, and the store learns of it by its events. Next and previous go to the store with an ID; if it does not answer within two seconds, the player withdraws the command. An unanswered "next" then goes on to the prepared entry, if there is one; both start from the same entry, so a skip that was sent already does no harm. An unanswered "previous" changes nothing: the player does not hold the entry before. While the next entry is prepared, every "next" on this device takes `goOn` instead: it works without a network, and its skip goes the way of `advanced`. If the web view is paused, it is woken first: resuming after a long pause may need a new address.

**Intent.** An interruption ends by itself and changes nothing about what the user wants. Unplugged headphones and a lasting loss of the audio focus count as a pause by the user. So do `pause` with the reason `user`, from the system's controls or after ten minutes without a network; `play` with it sets the intent. A `pause` or `play` without a reason changes nothing: the store caused it itself, or a track ended.

**Failures while streaming.** A phone loses its network all the time, and this change has no offline content that could take over (`support` is null). Today the store would mark the track as missing and go through the queue. New, also for the web client where the element says so:

- `source` (also 404): the entry is marked and playback goes on to the next one, as today.
- `network` (no answer, 502 to 504): nothing is marked. The player plays what it has buffered (up to 5 minutes and 32 MB) and tries again by itself; the store keeps entry, position and intent. For up to ten minutes after the sound stopped the player stays in its loading state, so that the service stays in the foreground, and goes on when the network returns. Then it is paused at this position, and the intent ends. Requests of the store without an answer are repeated when the live connection is open again; after the ten minutes they no longer start music.
- The HTML element tells only a little: its error counts as `network` if its code is `MEDIA_ERR_NETWORK` or the live connection is not open, otherwise as `source`. The entry then stays, and playback goes on with "play"; the browser does not start it by itself. With offline content the desktop app keeps its own rules.
- `expired` (401, 403): the store drops the cached address, asks once for a new one and goes on at the same position; a second refusal counts as `source`. A wrong clock of the device therefore does no harm.
- The HTML element does not report a refusal. In browser and desktop app the store looks at the stored expiry before it resumes, which repairs today's failure after a long pause.

**Files of the server.** Transcodes are fragmented MP4 with an index of their fragments at the end (`mfra`), and one that is still being written is streamed without a length. The proof covers FLAC, MP3, plain M4A, a finished transcode and one still being written. The duration comes from the track when the player knows none. The proof showed that ExoPlayer seeks in a transcode as FFmpeg writes it, but not in its tagged copy: the tagger enlarges the front of the file, and every entry of the index then points beside its fragment. The component that moves the bytes keeps the file consistent, so the tagger corrects the index right after writing the tags, before its own check and the rename, in both ways of writing. Each entry is mapped from the old fragment to the new one by its order; an index that is damaged already stays as it is and does not make the write fail. Copies made before are written anew: a migration marks the tagged copies of transcodes as stale, the transcodes stay. (Rejected: rewriting the file on the server, an extra pass that leaves the tagger's fault.) A transcode that is still being written is not `seekable`; the native player recognises it by the answer (no length, no ranges). If it has to start at a position, for example after the cache was emptied, the player shows loading and asks again until the file is finished. When the current one is finished, the player learns it by asking again and becomes `seekable`.

**Volume** belongs to the device's keys: the platform says so and the interface hides its slider for playback on the phone. The volume of a zone stays.

**Zone:** while the phone controls a zone, it plays nothing and shows no notification.

**Closing:** Back at the first page sends the app to the background. Swiping the app away from the recent apps ends playback, service and notification, because the interface and with it the queue end there. The position is the one last reported. The same holds when Android ends the whole process; playback is not resumed from the notification afterwards.

**The interface is lost.** Android may end the web view's process to free memory. The player keeps playing what it has, and `onRenderProcessGone` loads the interface anew. Before `start()` subscribes, the store reads `snapshot()`. The store takes over entry, position and intent (the wish for sound also counts during a call or without a network) and always sends the skips that were not acknowledged; without the wish, it shows the entry the player holds, paused. `clear()` follows only once it is known that nobody or another account is signed in, or that the server is another one; while the server cannot be reached, the music goes on. If the player holds nothing, or plays for another account or server, a fresh start shows the queue paused, as today. While the user wants sound, the renderer keeps the priority of the app (`setRendererPriorityPolicy`) and the web view is not paused.

**Proof first** (pull request 1): whether the web view reacts to the player's events with the screen off and the device idle is the one thing the documentation does not say. The proof plays a queue in the emulator with the screen off, in forced idle mode (`dumpsys deviceidle force-idle`), with the renderer killed and with the network cut and returned, and requires that every track plays, that the server's queue follows and that each play is counted exactly once, also when answers get lost. If it fails, the design is revised (a native queue) before anything is built on it.

**In the background without music** (the user wants no sound here: `player.wanted`; a call or a lost network does not count) the live connection is closed after a minute, its automatic start is held back, and the timer that renews the session stops. On return the session is renewed first, then the connection opens and the subscriptions catch up by their deltas. A renewal that is under way when the app goes to the background holds a short wake lock until the new token is stored: otherwise the next start would use the old one and the server would sign the device out.

### 6. Sign-in

The Keystore holds keys, not values. The refresh token and the device ID are therefore encrypted (AES-GCM) with a key that lives in the Android Keystore and cannot be exported; the ciphertext lies in the app's private storage. `allowBackup` is off and the rules for transfers to a new device exclude everything: a restored ciphertext would be worthless and the token must not leave the device. If the key is gone (some systems drop it when the screen lock changes), the app asks for a new sign-in. If the Keystore refuses to store, the existing fallback applies: in memory, with the notice.

Device type `mobile`, name from the system's model name.

### 7. Links, saving, back

- **Link:** the app registers `anthology://connect`. The web client on Android opens it as `intent://connect?…#Intent;scheme=anthology;package=<our ID>;end`, which only our app can receive; another app may register the same scheme. A link that the system delivers again from the recent apps is dropped. Reading and confirming follow the rules of `app-delivery`; the parser's test cases are shared.
- **Saving:** the system's dialog (`ACTION_CREATE_DOCUMENT`) chooses place and name. The download runs natively with the address below the stored server and without redirects; an incomplete document is deleted.
- **Back:** closes an open dialog or menu, then goes back in the history, then leaves the app.
- **Edges:** the interface respects the system bars and the keyboard (`env(safe-area-inset-*)`).

### 8. Package

- Package name `io.github.anthology_music.anthology` (hyphens are not allowed). It can never be changed for installed apps, and Google registers it with the key. Until the first release it is provisional.
- One universal `.apk`; the app has no native libraries of its own. `versionName` is the release version; `versionCode` is computed from it (`major·10⁶ + minor·10⁴ + patch·100 + n`; `n` is 99 for a release and 1 to 98 for `rc.1` to `rc.98`; the release tool refuses other suffixes and a minor version or patch above 98).
- Package ID `android-apk`, purposes `install` and `update`, in `packages.py` and `release.py`; file `anthology-android-{version}.apk`. Server and list need nothing else: fetching, folder of the operator, checks and states are the same. A server older than this change ignores the ID.
- **Two signatures:** the Android signature (APK Signature Scheme v2 and v3), without which Android installs nothing, and the project's signed list as for every package.
- The Android key is created by the maintainer once and lies in the environment `release` (`ANDROID_SIGNING_KEYSTORE`, `ANDROID_SIGNING_PASSWORD`). `android.yml` builds an unsigned `.apk`. The job `sign`, which runs no build, first aligns (`zipalign`) and signs it (`apksigner` of the runner's SDK), then inspects it, then signs the list. Each secret is visible to its own step only.
- **Inspected** are the certificate's fingerprint (a constant in `tools/release`), package name, `versionName`, `versionCode`, that it is not debuggable and carries no marker of the proof build. `check_release_builds` learns the Gradle property as well.
- `sign` hands the signed `.apk` on; `release` takes that one and never the unsigned file. `sign`, `publish` and `release` all need the result of `android`.
- The server sends it as `application/vnd.android.package-archive`, or some browsers save a file that nobody can open.
- Until the maintainer has created key, secrets and fingerprint, no version can be released. Pull request 3 is merged only after that.
- Proofs and pull requests use a key made on the spot.
- **Developer verification:** `docs/releasing.md` describes the registration of package name and fingerprint. It needs the maintainer's identity and is no condition for the first release, but for installations from 2027 on.

### 9. Updating

`AppUpdate` gets its Android implementation. `Update.download` asks `GET /apps/update/android-apk` as the desktop app does, downloads to the app's cache, and checks before anything is shown to the system: package name, the certificate of the installed app, `versionName` equal to the announced version, `versionCode` higher than the installed one. Then `PackageInstaller` asks the user; Android itself refuses another key and an older version.

- The minisign signature is not checked again in Kotlin: the Android signature covers the whole file with a key that only the project has, and Android offers Ed25519 only since version 13. ADR 0028 amends ADR 0026 in this point.
- The same reason allows the update over plain HTTP, which Tauri's updater refuses on the desktop.
- The app needs the user's permission to install apps ("unknown apps"); if it is missing, the app explains it and opens the setting. The first installation from the browser needs the same for the browser; the manual shows both.
- Android ends the app for the installation, but only after the user has agreed to the system's question. The position is stored before the question, and the music stops only with the installation. If the user declines there, the update ends with the code `cancelled`, which is no failure.
- `update_state.blocked` gets the value `permission`. It does not hide the update: `UpdateControls` keeps its button, which explains the permission and opens the setting. The state is asked again when the app returns to the foreground.
- The user opens the new version, from the system's "Open" or as always.

### 10. The page "Apps"

On Android the package `android-apk` comes first and "Connect app" is shown. iPhone and iPad keep their text; a Mac with a touch screen is an iPad, since there is no such Mac. On a computer the Android package is listed with the others. After the download the page names the next step.

### 11. Tests and CI

- **Vitest:** `platform/android.ts` with a fake bridge; the store with an `AudioLike` that advances, reports reasons and expires; the page "Apps" per system.
- **Kotlin:** unit tests on the JVM for the rules (address, link, version code, checks of an update, local addresses), lint with warnings as errors, ktlint.
- **Installed app:** the tests lie in `client/e2e/android/` like those of the desktop app, so that the traceability tool reads them; `tools/android-check/` holds the container and the start of emulator and server. They drive the web view through its debugging port in a build with the Gradle property `proof`. On the newest API and on the oldest image whose web view is new enough for the client: sign-in over HTTP and HTTPS, the permission granted and refused, an album played, the proof of decision 5, link, update from an older to a newer `.apk`. On API 26 the app starts and names a web view that is too old, or runs if it is updated.
- The images are those without Google's services, which proves the app does not need them. They are open enough (`userdebug`) to install an authority as a user certificate.
- Vitest covers what no emulator can show. What remains, such as a real call, is "only by hand".
- **Workflow `android.yml`** with the job `changes` and the final `android checks`; standard Linux runners offer KVM. It is called by `images.yml` for tags like `desktop.yml`.
- **Locally** the same in a container (`tools/android-check/Containerfile`); the Android SDK is downloaded when the image is built, under Google's license, and is never part of the repository, of a published image, of an artifact or of a cache; the same holds for the job of the workflow.
- Gradle: wrapper with a checksum, dependency verification metadata, Dependabot for `gradle`.
- **Licenses:** the license tool reads the resolved Gradle dependencies of the release build; the app shows them like the desktop app.

### Progressive loading

Nothing changes: the interface is the same client with the same subscriptions; decision 5 says what happens in the background.

## Risks / Trade-offs

- [The web view does not react with the screen off] → proof first; a native queue would be the revision.
- [Manufacturers end background apps on their own rules] → the media service is what Android offers; the manual names the battery setting; check by hand on real devices.
- [The Android key is lost] → installed apps can never be updated; users have to remove the app and install the new one. Backup described, as for the release key.
- [Google refuses or delays the registration] → installation then needs the "advanced flow"; the web client stays.
- [Old web views] → the app requires the version the client is built for and says so with a page of its own.
- [User certificates are trusted] → a deliberate step of the user behind the system's own warning; without it operators with an own authority could not use the app.

## Migration Plan

No migration. Servers have to be updated once for the new origin. Rollback: the package disappears from the list; installed apps stay as they are.

## Pull requests

1. **Proof:** project, origin, a minimal platform with server address and sign-in, player and store, emulator check; ADR 0028. The app is in no release.
2. **App:** the whole choice of the server, permission, Keystore, background, links, saving, layout.
3. **Delivery:** package, signing, page "Apps", update, manual, checklist, roadmap.
