# Design

## Context

- The client asks `client/src/platform/` for abilities (ADR 0025); features never ask for the platform.
- The play queue lives on the server; in browser and desktop app `features/playback/store.ts` follows `playback.state`, loads the current entry into an `AudioLike` and sends every skip over REST. The signed addresses live for an hour.
- Packages are signed with the project's minisign key and offered by the server (ADR 0026).
- Facts from the documentation, read on 2026-12-30:
  - Capacitor 9 is the current version: at least Android 8.0 (API 26), target API 37, Node 24 for its CLI. Quasar supports it.
  - Google Play requires target API 36 since 2026-08-31.
  - Apps with target API 37 need the runtime permission `ACCESS_LOCAL_NETWORK` for everything in the local network; web views inherit it. Without it connections time out.
  - Android 17 silences background audio without a visible activity or a foreground service; Media3's `MediaSessionService` is the recommended way.
  - Google's developer verification: from 2027 on worldwide, certified devices install and update only apps whose package name and key a verified developer has registered, also outside Google Play. The only exceptions are ADB and a one-time "advanced flow" of the user. A free account covers at most 50 devices, the full one costs 25 USD.

## Goals / Non-Goals

**Goals:** music that plays for hours with the screen off; the same interface and rules as on the desktop; a native layer that does alone what has to work with the screen off, and nothing more; a base on which `android-offline` adds a second source of the queue and the files.

**Non-Goals:** see proposal.md.

## Agreed with the maintainer (2026-12-30)

- Offline content follows as a change of its own (`android-offline`).
- The app is distributed through the user's server and GitHub first; Google Play comes later.
- Swiping the app away stops the music; after a gap in the network it goes on by itself for up to ten minutes; the volume slider is hidden on the phone.
- After the proof had failed on Android 17: the player asks the server for the next track itself. Its access lives for 24 hours without contact, after which the app has to be opened once. Plays during a gap in the network stand in the history with the time of the return, for now. Offline music is to fit into the same queue later.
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

**Why the player follows the queue itself.** The first version of this decision left the queue to the store, as in browser and desktop app, and gave the player one prepared entry. The proof refuted it on 2026-12-30: on API 37.2 (web view 149) the web view runs no JavaScript about a minute after the screen is off, neither timers nor events of the player; three of six tracks were counted. On API 35 (web view 124) everything passed. Nothing that has to happen with the screen off may therefore need the interface. Rejected:

- *Keeping the web view awake* (reporting its window as visible): it worked in the emulator, but overrides undocumented behavior of a component that is updated apart from Android, and keeps a renderer busy all night.
- *Handing over several entries ahead:* their addresses live for an hour, by the rule for signed addresses; asking for them starts a transcode each; the server's queue and the plays would lag behind.
- *The player with the tokens of the session:* every use replaces the refresh token, so two parts would have to share it across the bridge, and the player would hold all rights of the user.

**Who does what.**

| Part | Responsible for |
|---|---|
| Server | the order, the current entry, the counting |
| Player (Kotlin) | its own queue once it plays: loading, preparing the next entry, going on, next and previous, new addresses, entries that cannot be played, reports, the ten minutes |
| Interface | starting a queue, choosing, moving and removing entries, choosing a zone; it sends these over REST and then calls `sync`. It shows what the player says |

There is no switch between an interface that is awake and one that sleeps: the way used all night is the one used all day. For its own queue the interface sends no skip, no report and asks for no address; it is a remote control, as it is for a zone already.

**Where the next entry comes from** is exchangeable inside the player (`QueueSource`: report where I am, get the current and the next entry). This change builds the one that asks the server. `android-offline` adds one that reads the stored list and files, so that streamed and stored tracks can stand in the same queue and the change between them needs no interface either.

**One endpoint for the player:** `POST /playback/progress`.

- Request: `{entry_id, by, position_ms, playing, addresses}`. `by` is 1 or -1 for a skip, 0 for a report. `entry_id` is the entry the player is at. It is null only with `by` 0 and means "what is current?": nothing is changed or counted. Null with `by` 1 or -1 is refused (422) and never reaches `service.skip`, for which a missing entry means "no guard". `addresses` is a list of `current` and `next` and refers to the entries of the answer; without it no transcode starts. Going on and reports ask for `next` only, so that an entry that is next now gets prepared; asking again for the same entry starts nothing new. If the answer then names an entry the player has to load, it asks again with `entry_id` null and both.
- Answer: `{current, next, position_ms, zone, ticket}`. An entry has its ID, description (title, artist, album, duration, image) and, if asked for, its address; the address is null if the entry cannot be delivered. Addresses are paths below the stored server and carry the seconds they are valid (`expires_in`), measured with the phone's running clock, so a wrong time does no harm. The image is an address as well, signed for images only. `position_ms` is the server's position of `current` after the request, 0 after a skip that was carried out. The player uses it only when it loads an entry it does not hold.
- Under the queue's lock: if `entry_id` is not the current entry, nothing is changed and nothing counted; the answer names what is current. `by` 1 and -1 are `service.skip` with `from_entry_id`, `by` 0 is `set_state` behind the same guard. A repeated or late request is therefore harmless.
- It reads the chosen zone with `users.output_zone(lock=True)` and then the device's own queue, in the order of `select_output` and `takeover`.
- It acts only on the device's own queue, never on the one of a zone. If the device controls a zone, it changes nothing and says so (`zone`); the player then ends.
- Choosing and delivering lies in `playback/service.py` and `delivery.py`, shared with `/playback/urls`; the route only translates.

**Player ticket.** The endpoint accepts nothing but a ticket in the header `Anthology-Player-Ticket`: a signature with the media key over the fixed path of the endpoint, bound to user and device, as image addresses are signed for a prefix. It lives for 24 hours, but not longer than the overlap of the media keys; `POST /playback/player-ticket` (normal sign-in) issues the first one and every answer of the endpoint a new one. Every use checks the session cache, so signing out, removing the device and blocking the user take effect as they do for media addresses. It opens no other endpoint, and no media or image address opens this one. The player keeps it in memory only. After 24 hours without the server the interface has to be opened once.

**Rules of the player.**

- One request at a time, in order. A change of track that has happened is kept as `{from, end position, to}` (`to` is null if nothing was prepared) and its skip is repeated until it is answered. While changes are unanswered, an answer that names the entry the first one led to only confirms it, and the next one is sent. If it names an entry a later one led to, all up to there are confirmed. If it names any other entry, the queue was changed: the list is dropped and that entry is loaded. Without unanswered changes, an entry other than the one the player holds is loaded. No current entry: the player ends.
- The player goes on to the prepared entry by itself at the end of a track and at "next", without a network too, then sends the skip and prepares the entry after. Without a network it therefore gets as far as the end of the prepared entry.
- "Previous" within the first three seconds, and "next" while nothing is prepared, are sent once and wait eight seconds. Without an answer, "previous" goes to the start of the track and "next" changes nothing; if only the answer was lost, the next report brings the player to the right entry. "Previous" later in the track goes to its start.
- An entry without address or with a failure `source`: if the user wants sound, the player sends `by` 1 from it, with position 0 if it never sounded, else with the position reached. `playing` is always the user's wish. The first attempt follows at once, further ones after 1 s, doubling up to 30 s. If the user does not want sound, it stays there, marked as missing.
- End of the queue: the answer to `by` 1 names the entry it was sent from. The player pauses, goes to the start of that entry, and the wish for sound ends. This also holds if the last entry cannot be played.
- `expired` (401, 403 of an address): ask once for a new address and go on at the same position; a second refusal counts as `source`. An address that expires before the current track ends is replaced before; play after a long pause asks for a new one first.
- `source` after a lost connection: the file is loaded anew once before it counts as broken; a load that was cut off can make a sound file look broken.
- `network` (no answer, 502 to 504): nothing is marked. The player plays what it has buffered (up to 5 minutes and 32 MB) and tries again by itself. For up to ten minutes after the sound stopped it stays in its loading state, so that the service stays in the foreground, with a wake lock of its own while nothing plays, and goes on when the network returns. Then it is paused at this position; if the music had stopped at the end of a track, that is the start of the next one once the server has answered.
- A refused ticket (401): the prepared entry is dropped, the current track plays as far as it is loaded, then the player pauses and the wish for sound ends. A new ticket does not start the music by itself.
- Reports: every 60 seconds while playing, at pause and play, before and after seeking, at `hold`, before `clear` when signing out, and when the app is swiped away (waiting for the answer for at most two seconds). A waiting report is replaced only by one for the same entry whose position is not smaller, because the server counts a play by the furthest position reported.

**What the interface gets.** A small player of its own instead of an `AudioLike`, given by the platform (`platform().player`, null elsewhere). Decisions of the store about its own `<audio>` stay for browser and desktop app.

| Member | Use |
|---|---|
| `start(server, account, ticket)` | who the player plays for; another server or account ends what plays, the same ones only replace the ticket |
| `hold()`, `release()` | before the interface changes what is current, see below |
| `sync(play)` | the queue was changed: ask the server and follow |
| `play`, `pause`, `seek`, `next`, `previous` | as from the lock screen |
| `clear()` | end playback, notification, addresses and ticket: signing out, another server, a zone |
| `snapshot()` | server and account it plays for, entry with description, ID of the next entry from the last answer (also if it cannot be delivered), position, whether the user wants sound, waiting, `seekable`, missing entries, whether a ticket is there and was accepted |
| event `change` | the snapshot has changed; the position is sent only while the app is visible |

- `hold()` sends a last report, waits until nothing is unanswered, and from then on the player sends nothing until `sync` or `release()`, for ten seconds at most. It fails if there is no answer within ten seconds; the interface then says that the server cannot be reached and changes nothing. The interface calls it before starting a queue, choosing an entry and choosing a zone or this device, and `release()` if its request failed. Without it a skip could move on from an entry that the user has just chosen again.
- `sync(true)`, after starting or choosing: changes of track made since `hold()` are dropped (that may cost one play in a moment), the player asks with `entry_id` null, takes over the current entry and plays. If it already holds that entry, it does not load it again.
- `sync(false)`, after adding, moving or removing, without `hold()`: unanswered changes are sent first, then a report. Playing or paused stays.
- A pause pressed meanwhile wins over an unanswered `sync(true)`. An answer to a request sent before `sync` is not used to load anything.
- If the player holds nothing, `play` is `sync(true)`; `next`, `previous` and `seek` load the current entry paused first (`sync(false)`) and then act. Showing the queue alone loads nothing and starts no transcode.
- While the player holds an entry, the interface shows the snapshot; rows of `playback.state` never start a load. A row leads to `sync(false)` only if the player holds an entry, the row names no zone, its current or next ID differs from the snapshot, and this pair has not already led to one.
- The interface brings a ticket at its start and whenever the snapshot says that the player has none or that it was refused.
- On becoming visible and after a new start the interface reads the snapshot first. A new start while the player plays for the same server and account takes it over; `clear()` follows only once it is known that nobody or another account is signed in, or that the server is another one. If the player holds nothing, the queue is shown paused, as today.
- The formats the device decodes are read once in `loadPlatform()`; ALAC and AIFF are named only if the device has a decoder.

**Skips of the other clients.** `POST /playback/skip` has the optional field `from_entry_id`. Web client and desktop app send the entry with every skip of their own queue and repeat nothing, as today.

**Intent.** An interruption (call, another app's sound) ends by itself and changes nothing about what the user wants. Unplugged headphones and a lasting loss of the audio focus count as a pause by the user, and so does the end of the ten minutes.

**Failures in browser and desktop app.** A lost network no longer marks tracks there either. The HTML element tells only a little: its error counts as `network` if its code is `MEDIA_ERR_NETWORK` or the live connection is not open, otherwise as `source`. The entry then stays, and playback goes on with "play"; the browser does not start it by itself. With offline content the desktop app keeps its own rules. The element does not report a refusal, so the store looks at the stored expiry before it resumes, which repairs today's failure after a long pause.

**Files of the server.** Transcodes are fragmented MP4 with an index of their fragments at the end (`mfra`), and one that is still being written is streamed without a length. The proof covers FLAC, MP3, plain M4A, a finished transcode and one still being written. The duration comes from the track when the player knows none. The proof showed that ExoPlayer seeks in a transcode as FFmpeg writes it, but not in its tagged copy: the tagger enlarges the front of the file, and every entry of the index then points beside its fragment. The component that moves the bytes keeps the file consistent, so the tagger corrects the index right after writing the tags, before its own check and the rename, in both ways of writing. Each entry is mapped from the old fragment to the new one by its order; an index that is damaged already stays as it is and does not make the write fail. Copies made before are written anew: a migration marks the tagged copies of transcodes as stale, the transcodes stay. (Rejected: rewriting the file on the server, an extra pass that leaves the tagger's fault.) A transcode that is still being written is not `seekable`; the player recognises it by the answer (no length, no ranges). If it has to start at a position, for example after the cache was emptied, the player shows loading and asks again until the file is finished. When the current one is finished, the player learns it by asking again and becomes `seekable`.

**Volume** belongs to the device's keys: the platform says so and the interface hides its slider for playback on the phone. The volume of a zone stays.

**Zone:** while the phone controls a zone, it plays nothing and shows no notification.

**Closing:** Back at the first page sends the app to the background. Swiping the app away from the recent apps ends playback, service and notification, after the last report. When Android ends the whole process, the position is the one last reported, changes of track that were not sent are lost, and playback is not resumed from the notification.

**The interface is lost.** Android may end the web view's process to free memory. The player goes on without it; `onRenderProcessGone` keeps the app alive, and the interface is loaded anew when the app is visible again.

**Proof** (pull request 1), on API 37.2 and 35. The renderer is stopped for certain (`kill -STOP`) so that both show the same thing, and continued at the end; one run on 37.2 lets it stop by itself. It is stopped at least 10 s after the app was left and once no frame is drawn any more, which is when Android could do so (see Risks). While it is stopped:

1. a queue goes on for at least ten changes of track; the server's queue follows and each play is counted once;
2. addresses and access tokens expire several times (the lifetime of addresses becomes the existing, so far unused setting `media_url_client_ttl_seconds`, limited to 1 to 3600 and used for `/playback/urls`, `/playback/progress` and `offline` alike);
3. forced idle mode (`dumpsys deviceidle force-idle`); a network lost at a change of track until after the end of the next one: the music stops there, goes on when the network is back, and both plays are counted; one lost for more than ten minutes ends paused (the limit is shortened in the proof build);
4. answers of every kind of request get lost;
5. next, previous and pause from the media session, also play after the address has expired;
6. an entry in the middle that cannot be delivered, the next entry removed, the current entry removed from the queue (its successor plays), the current track deleted from the library (the player ends);
7. signing out from another device ends the music at the latest with the track that plays or, if it was already loaded, the one after it;
8. the renderer is killed, and the interface shows the right track on return.

After the renderer continues: right track and position, no audible restart, no step back on the server, no extra play, still signed in. Every format and transcode with seeking and resuming, as before.

**In the background without music** (the user wants no sound here; a call or a lost network does not count) the live connection is closed after a minute, its automatic start is held back, and the timer that renews the session stops. On return the session is renewed first, then the connection opens and the subscriptions catch up by their deltas. The web view may be stopped at any moment, also between the answer to a renewal and storing the new token; the next start then uses the old one. The server accepts it as long as nothing issued with the new one was used (change `interrupted-sign-in-renewal`); before that change it signed the device out. (Seen in pull request 1: once in ten renderers killed with access tokens that live for seconds.) The request of the renewal therefore runs in the native part `SignIn`, which stores the new token before it answers the interface, under a short wake lock. `AuthSession` stays its only caller, and callers at the same time share one request. Each renewal opens a connection of its own: one kept from before may have been closed by the server or destroyed by the system meanwhile, and a request that finds that out cannot be repeated, because it is never known whether the server has taken the token.

If the answer is lost on its way, or the process ends before the native part has stored the token, the app comes back with the replaced token, which the server then still accepts. Without that rule a network that went during a renewal signed the app out (seen in the checks of pull request 2).

### 6. Sign-in

The Keystore holds keys, not values. The refresh token and the device ID are therefore encrypted (AES-GCM) with a key that lives in the Android Keystore and cannot be exported; the ciphertext lies in the app's private storage. `allowBackup` is off and the rules for transfers to a new device exclude everything: a restored ciphertext would be worthless and the token must not leave the device. If the key is gone (some systems drop it when the screen lock changes), the app asks for a new sign-in. If the Keystore refuses to store, the existing fallback applies: in memory, with the notice.

Device type `mobile`, name from the system's model name.

### 7. Links, saving, back

- **Link:** the app registers `anthology://connect`. The web client on Android opens it as `intent://connect?…#Intent;scheme=anthology;package=<our ID>;end`, which only our app can receive; another app may register the same scheme. A link that the system delivers again from the recent apps is dropped. Reading and confirming follow the rules of `app-delivery`; the parser's test cases are shared.
- **Saving:** the system's dialog (`ACTION_CREATE_DOCUMENT`) chooses place and name. The download runs natively with the address below the stored server and without redirects; an incomplete document is deleted.
- **Back:** closes an open dialog or menu, then goes back in the history, then leaves the app.
- **Edges:** the interface respects the system bars and the keyboard. Capacitor's `SystemBars` keeps the web view clear of them, so the styles need no insets of their own.
- **Narrow windows** (agreed with the maintainer on 2026-12-31), also in the browser and the desktop app: the navigation lies at the bottom with Streaming, Local, Works, Settings and More, and the player bar with its three rows above it. While tracks are selected for editing, their actions take the place of both, which stay mounted, so that the music plays on. A player bar of one row with a large player view is a project of its own.

### 8. Package

- Package name `io.github.anthology_music.anthology` (hyphens are not allowed). It can never be changed for installed apps, and Google registers it with the key. Until the first release it is provisional.
- One universal `.apk`; the app has no native libraries of its own. `versionName` is the release version; `versionCode` is computed from it (`major·10⁶ + minor·10⁴ + patch·100 + n`; `n` is 99 for a release and 1 to 98 for `rc.1` to `rc.98`; the release tool refuses other suffixes and a minor version or patch above 98).
- Package ID `android-apk`, purposes `install` and `update`, in `packages.py` and `release.py`; file `anthology-android-{version}.apk`. Server and list need nothing else: fetching, folder of the operator, checks and states are the same. A server older than this change ignores the ID.
- **Two signatures:** the Android signature (APK Signature Scheme v2 and v3), without which Android installs nothing, and the project's signed list as for every package.
- The Android key is created by the maintainer once and lies in the environment `release` (`ANDROID_SIGNING_KEYSTORE`, `ANDROID_SIGNING_PASSWORD`). `android.yml` builds an unsigned `.apk`. The job `sign`, which runs no build, first aligns (`zipalign`) and signs it (`apksigner` of the runner's SDK), then inspects it, then signs the list. Each secret is visible to its own step only.
- **Inspected** are the certificate's fingerprint (a constant in `tools/release`), package name, `versionName`, `versionCode`, that it is not debuggable and carries no marker of the proof build. `check_release_builds` learns the Gradle property as well.
- `sign` hands the signed `.apk` on; `release` takes that one and never the unsigned file. `sign`, `publish` and `release` all need the result of `android`.
- The server sends it as `application/vnd.android.package-archive`, or some browsers save a file that nobody can open.
- Until the maintainer has created key, secrets and fingerprint, no version can be released: the check of the version stops every tag. Pull request 3 can be merged before that.
- Proofs and pull requests use a key made on the spot.
- **Developer verification:** `docs/releasing.md` describes the registration of package name and fingerprint. It needs the maintainer's identity and is no condition for the first release, but for installations from 2027 on.

### 9. Updating

`AppUpdate` gets its Android implementation. `Update.download` asks `GET /apps/update/android-apk` as the desktop app does, downloads to the app's cache, and checks before anything is shown to the system: package name, the certificate of the installed app, `versionName` equal to the announced version, `versionCode` higher than the installed one. Then `PackageInstaller` asks the user; Android itself refuses another key and an older version.

- The minisign signature is not checked again in Kotlin: the Android signature covers the whole file with a key that only the project has, and Android offers Ed25519 only since version 13. ADR 0028 amends ADR 0026 in this point.
- The same reason allows the update over plain HTTP, which Tauri's updater refuses on the desktop.
- The app needs the user's permission to install apps ("unknown apps"); if it is missing, the app explains it and opens the setting. The first installation from the browser needs the same for the browser; the manual shows both.
- Android ends the app for the installation, but only after the user has agreed to the system's question. The position is stored before the question, and the music stops only with the installation. If the user declines there, the update ends with the code `cancelled`, which is no failure.
- `update_state.blocked` gets the value `permission`. It does not hide the update: `UpdateControls` keeps its button, which explains the permission and opens the setting. The state is asked again when the app returns to the foreground.
- Newer systems open the new version by themselves (seen on Android 17); otherwise the user opens it, from the system's "Open" or as always.
- Leaving the app while the system asks removes its question without an answer: the update then ends as `cancelled`.

### 10. The page "Apps"

On Android the package `android-apk` comes first and "Connect app" is shown. iPhone and iPad keep their text; a Mac with a touch screen is an iPad, since there is no such Mac. On a computer the Android package is listed with the others. After the download the page names the next step.

### 11. Tests and CI

- **Vitest:** `platform/android.ts` with a fake bridge; the store as remote control of a fake player; the page "Apps" per system.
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

- [The rules of following a queue exist a second time, in Kotlin] → order and counting stay on the server; the player asks, loads and reports.
- [A new kind of credential] → one endpoint, one device, revoked with the session; tests that it opens nothing else.
- [Android ends the process during a gap in the network] → plays that were not sent are lost, as in the browser.
- [Manufacturers end background apps on their own rules] → the media service is what Android offers; the manual names the battery setting; check by hand on real devices.
- [The Android key is lost] → installed apps can never be updated; users have to remove the app and install the new one. Backup described, as for the release key.
- [Google refuses or delays the registration] → installation then needs the "advanced flow"; the web client stays.
- [Old web views] → the app requires the version the client is built for and says so with a page of its own.
- [User certificates are trusted] → a deliberate step of the user behind the system's own warning; without it operators with an own authority could not use the app.
- [The player runs on the app's main thread. A renderer that hangs while a frame is being drawn blocks that thread, and with it the music] → Android does not cause this itself: measured on API 37.2, the renderer is not frozen while music plays (adj 51 to 201, the freezer starts at 900), and 15 stops after the last frame never blocked the player. If it shows in practice, player and media session get a thread of their own, a change within the Kotlin part.

## Migration Plan

One migration of data: tagged copies of transcodes are written anew. Servers have to be updated once for the new origin. Rollback: the package disappears from the list; installed apps stay as they are.

## Pull requests

1. **Proof:** project, origin, a minimal platform with server address and sign-in, player and store, emulator check; ADR 0028. The app is in no release.
2. **App:** the whole choice of the server, permission, Keystore, background, links, saving, layout.
3. **Delivery:** package, signing, page "Apps", update, manual, checklist, roadmap.
