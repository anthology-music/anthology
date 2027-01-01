# Offline content in the Android app

## Why

A phone is where music without a network matters most, and the Android app is the one installed app that cannot keep any: in a train or a cellar the music ends with the track that is already loaded. The desktop app has offline content since `offline-sync`, and the app's own player (`android-app`) was built so that stored and streamed tracks can stand in the same queue.

## What Changes

- **Albums and playlists offline on the phone,** with the same marks, page, search, settings and accounts as on the desktop.
- **Downloads go on with the screen off** and after leaving the app, with a notification that shows the progress and can stop them.
- **Wi-Fi only:** offline content is downloaded only over connections that are not metered, unless the user allows it. This uses the setting that exists already.
- **One queue:** stored tracks play from the device, others from the server. When the connection is lost the stored ones go on, also with the screen off, and nothing has to be opened when it returns.
- **Stored music first:** a stored copy plays even if streaming would give a better quality. A new setting per device turns this off, in the Android app and in the desktop app, which so far always streamed the better quality.
- **Exact history:** what is played during a gap in the network gets the time at which it was played, which the Android app could not do so far.
- **Storage:** content lies in the app's own protected storage; 1 GB of the phone always stays free (5 GB on a computer).

Not part of this change: storage on a memory card, downloading at set times while the app is never opened, offline content chosen automatically, video, Google Play, Android Auto.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `offline`: the Android app offers offline content; metered connections, downloads in the background, free space on a phone, playing and returning while the interface does not run.
- `users`: the new setting per user and device.
- `playback`: stored copies in the Android app's queue and before a better stream; what the access of the app's player is good for; a day without the server.
- `client-apps`: offline content is not part of a backup of the device; a start without a network shows it.

## Impact

- Server: `playback` (the player's endpoint tells which file it means, two more for reading the queue and for handing back what was played), `offline` (an access for downloads, one endpoint), one migration (a counter of changes per play queue, a setting per device). All additive.
- Android: Kotlin file store, download job, queue source with a copy of the queue. New permissions: notifications, jobs started by the user, the service type for data transfer. No new dependency.
- Client: `platform/android.ts` gets `offlineFiles`; the sync can hand downloads to the native part; the player store leaves the queue without a connection to the app's player. The desktop app prefers stored copies, otherwise it and the web client behave as before.
- Manual in both languages, checklist, emulator tests.
