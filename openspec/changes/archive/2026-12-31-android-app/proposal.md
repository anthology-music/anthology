# Android app

## Why

On a phone Anthology only runs in the browser. There the music stops or stalls once the screen is off, the lock screen and headphones control it unreliably, and nothing can be kept for the way without a network. Android is the only mobile app (ADR 0007), and the desktop app has prepared the ground: choosing a server, signing in, connecting by link, packages from the user's own server.

## What Changes

- **Android app** (Android 8.0 or newer, phones and tablets) with the client's interface as part of the app: choosing the server, HTTPS and plain HTTP in the home network, sign-in in the protected storage of the system, links, saving files, version notice.
- **Playback in the background:** music plays on with the screen off and in other apps, is controlled from notification, lock screen and headphones, pauses for calls and unplugged headphones, and survives a lost network and a long pause.
- **The app's player follows the queue by itself:** it asks the server for the next track with an access of its own that is good for nothing else, because newer Android versions stop the interface while the screen is off.
- **Permission for the home network:** newer Android versions ask before an app may reach devices in the local network; the app explains why and says what to do after a refusal.
- **Packages and updates:** the release holds an `.apk`, signed with the project's Android key and covered by the signed list. The user's server offers it on the page "Apps"; "Connect app" works on the phone; the app updates itself from the server after the user agrees.
- **ADR 0028:** Capacitor with the project's own native parts, playback by the system's media library instead of the web engine.

Not part of this change: offline content on Android with its rules for Wi-Fi and metered connections (next change, `android-offline`), Google Play, Android Auto, controlling a speaker zone from the lock screen, connecting by QR code, casting, going on from the notification after the app has ended, an app for iPhone and iPad.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `client-apps`: Android app, access to the local network, background playback, package and update for Android; "Apps" and "Connect app" on a phone.
- `playback`: interrupted networks and expired addresses no longer mark tracks as missing; a repeated skip changes nothing; the Android app's player, its access, volume and resuming.
- `offline`: only the desktop app offers offline content for now.
- `users`: the Android app's origin is accepted.
- `tagging`: writing tags keeps the index of a fragmented MP4 valid.

## Impact

- Client: new `client/src-capacitor/` (Kotlin), `platform/android.ts`, a remote control for the app's player in `features/playback`, small changes there and in `features/client-apps`. The web client contains no new code of third parties.
- Server: one more origin, one more package ID, the field `from_entry_id` of `POST /playback/skip`, the media type of the `.apk`. Two new endpoints for the app's player (`/playback/player-ticket`, `/playback/progress`). One data migration: tagged copies of transcodes in the cache are written anew.
- Tagger: it corrects the index of fragmented MP4 files; its interface stays. Server and tagger are updated together.
- Release: job for the `.apk`, a second signing key with two more secrets in the environment `release`.
- CI: workflow `android` with build, lint, native tests and the installed app in an emulator, on standard Linux runners.
- Dependencies: `@capacitor/core` and Capacitor's Android library (MIT), AndroidX and Media3 (Apache-2.0); no Google Play services.
