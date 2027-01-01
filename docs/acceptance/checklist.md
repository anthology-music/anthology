# Acceptance checklist

Checks of each release with real devices and services, which no automated test can reach. Run
them by hand and record the result (see [results](#results)).

Notation, read by the traceability check ([testing](../testing.md)):

- `Covers: <scenario>`: in addition to automated tests; it does not close a gap.
- `Only by hand: <scenario> – <reason>`: the scenario cannot be tested automatically; it closes
  the gap. The reason is required.

One entry per line. Use cases and user stories are linked, not repeated
([requirements](../requirements/README.md)).

## Before the tag

With the image of the release commit (`podman build -t anthology-server -f server/Containerfile .`)
or of a release candidate. A failed entry blocks the release.

### A1 Installation and first start

1. Install with the Quadlet or Compose files of the commit on a fresh host with Podman.
2. Create the admin in the setup, import a small folder, play a track.
3. Run `deploy/smoke-test.sh`.

### A2 Raumfeld speakers

Needs a Raumfeld host with at least two rooms. Compare the requests with
[the protocol notes](../architecture/raumfeld.md) and correct them and the fake host where they
differ. This is the hardware check the change `raumfeld-output` waits for.

1. Start the server with host networking and open the output picker. Then install without host
   networking and enter the host's address in the settings.

   Covers: playback > Output picker > Switch to living room
   Covers: playback > Output discovery and addresses > Pod without host networking

2. Play the fifth track of an album, seek to 1:20 and select a zone. Let the zone play on with
   every client closed. Select "this device" again.

   Covers: playback > Zone play queue > Handover
   Covers: playback > Output picker > Back to this device

3. Control the zone from a second device and a second user. Pause, skip, change the volume.

   Covers: playback > Zone play queue > Shared zone
   Covers: playback > Remote control > Pause from the phone

4. Add a room to a zone in the Raumfeld app, then in Anthology. Lower the volume of one room.
   Start a radio station in the Raumfeld app.

   Covers: playback > Raumfeld support > Zone changed in the Raumfeld app
   Covers: playback > Zone management > Kitchen joins the living room
   Covers: playback > Zone management > Room volume
   Covers: playback > Zone play queue > Raumfeld app takes over

5. Play a FLAC original and an AIFF original; check the titles on the speakers' display.

   Covers: playback > Delivery to outputs > FLAC on Raumfeld
   Covers: playback > Delivery to outputs > AIFF on Raumfeld
   Covers: playback > Raumfeld support > Metadata on speakers

6. Switch the Raumfeld host off and open the output picker.

   Covers: playback > Output discovery and addresses > Host unreachable

### A3 Source services

Needs the source services from their repositories and a real account for each service that has
one. Skip services the release is not used with and say so in the result.

1. Add a source service container to the installation and restart the pod; remove it again.

   Covers: sources > Optional source services > Tidal service added later
   Covers: sources > Optional source services > Tidal service not installed

2. Log in (Tidal by confirming the link), restart the service, end the session at the provider.

   Covers: sources > Device login > Login confirmed
   Covers: sources > Device login session > Service restarted
   Covers: sources > Device login session > Session revoked

3. Search all sources, paste a link, order an album with a track that is in the library, play a
   downloaded track.

   Covers: sources > Search and links > Searching all sources
   Covers: sources > Search and links > Pasting a link
   Covers: sources > Initial sources > Tidal album order
   Covers: sources > Downloads enter the library > Source shown

4. Log the services out.

   Covers: sources > Source service logout > Logged out

### A4 Metadata lookups

Needs access to MusicBrainz and the Cover Art Archive.

1. Import an album of a known release; check the matched names, the cover and, for a classical
   track, the work.

### A5 Language model extractor

Open. Needs one self-hosted model (for example with Ollama) and one hosted model, and generated
publisher pages only (`tools/fake-publisher`, pages of kind `labelled` or `plain`, allowed with
`ANTHOLOGY_PUBLISHERS_PRIVATE_HOSTS`). Configure each as the user manual says.

1. Run a test search, activate, search a work and compare the suggested values with the page.
2. With Ollama, set the context length too small and check that the test search says so.

### A6 Desktop app

With the packages the workflow `desktop` built for the release commit. Do the steps once per
system: Linux (`.deb` on Debian or Ubuntu, `.rpm` on Fedora or openSUSE), Windows and macOS
(Intel and Apple processor if both are at hand). Name the systems nobody tried in the result. The
manual's page "The desktop app" describes what the user sees.

1. **Install:** compare the checksum (the release page or the workflow run's artifacts), install as
   the manual says, including the warning of the unsigned package, start the app from the system's
   menu and check the icon. On Windows no administrator is asked for. Note where the manual's
   wording differs from the system's.
2. **HTTPS:** connect to a server behind a reverse proxy with TLS. Play a track, look at covers,
   watch a change from a second device arrive, download a track. Then use a certificate of an
   authority the computer does not trust: the app names the certificate and does not connect, over
   HTTP neither. Add the authority as the manual says and connect.

   Only by hand: client-apps > Encrypted connection > Server over HTTPS – audio, images and downloads need the built app and a real server with a certificate; the package check covers only requests
   Only by hand: client-apps > Encrypted connection > Certificate not trusted – the trust store and web engine of the system decide; the Rust tests of the server check cannot name scenarios

3. **Credential store:** sign in, quit, start again and find yourself signed in; the store shows an
   entry of Anthology and no file of the app contains it. Lock the store (or on Linux start without
   a keyring service): the app says that the sign-in ends when it is closed.

   Covers: client-apps > Safe storage of the sign-in > Restart
   Covers: client-apps > Safe storage of the sign-in > No credential store

4. **Media keys:** play, pause, next and previous with the keys of the keyboard or headset, also
   with the window hidden; the system shows title and artist.
5. **Tray and quitting:** close the window during playback and let several tracks follow each
   other; use every entry of the tray menu in German and English; start the app again while its
   window is hidden. Quit during playback from the tray and, on macOS, with Cmd+Q: playback stops,
   and the next start resumes where it was. Shut the system down with the app running. Close the
   window while nothing plays and while only a zone plays: the app ends.

   Covers: client-apps > Playback with a closed window > Closing during playback
   Covers: client-apps > One running app > Second start
   Only by hand: client-apps > Playback with a closed window > Quitting from the tray – no automated test can choose an entry of the system's tray menu

6. **Audio formats:** play a FLAC, MP3, AAC, ALAC, Opus, Vorbis, WAV and AIFF original; each
   plays, directly or transcoded. Seek in each.
7. **Save dialog and links:** download an album as zip and keep, then change, the suggested name;
   cancel a dialog; cut the network during a download. Follow a link to a publisher's page.

   Only by hand: client-apps > Saving files > Album as zip – the save dialog of the system cannot be driven by a test
   Only by hand: client-apps > Saving files > Connection lost during a download – needs the native dialog and a broken connection; the Rust tests cannot name scenarios
   Only by hand: client-apps > Links in the app > Page of a publisher – whether the system's browser opens and the app keeps its view shows only on the real system

8. **Changing the server:** with covers seen and tracks played, change to another server: no list,
   cover or audio of the previous one appears, also not after a restart, and the folders of the
   web engine's cache hold none.

   Covers: client-apps > Changing the server > Moving to another server

9. **Connect from the browser:** with the app installed and a server of a released version or a
   candidate, choose "Connect app" in **Settings › Apps** of the web client, once with the app
   closed and once running. The browser hands the link to the app, the app shows the server's full
   address, "Cancel" contacts nothing, and confirming signs you in without typing anything. On
   Linux name the desktop environment, and whether it opens such links at all.

   Covers: client-apps > Connecting the app from the browser > New app

10. **Update:** needs an installed app that is older than the server, both from release builds (two
    candidates, or the previous release). Start music, open the app and agree to the update.
    Windows and macOS over HTTPS: the music plays on while it downloads, the app says that it stops,
    the new version starts and you are still signed in; **Settings › About Anthology** shows the
    new version. Linux, and any system over HTTP: the app offers the package, saves it where you
    choose and installs nothing itself; installing it as the manual says works.

    Only by hand: client-apps > Updating the app from the server > Server was updated – needs an installed app replaced by a signed newer one; the workflow `desktop` proves the replacement without a person, no test drives the interface through it
    Only by hand: client-apps > Signed packages > Update that is not signed by the project – the updater of the installed app decides; the workflow `desktop` and the Rust tests prove it, neither can name scenarios
    Only by hand: client-apps > Signed packages > Older package under a newer version number – as above: the workflow `desktop` and the Rust tests prove it
    Covers: client-apps > Updating the app from the server > Linux or unencrypted connection

11. **macOS, the question for the stored sign-in:** after an update the system asks for the Mac
    password before the new version may read the sign-in; the app has said so before. Do the update
    once choosing "Always Allow" (you stay signed in, and the next start does not ask) and once
    refusing (the app asks you to sign in again to the same server and works after that; note
    whether it can store the new sign-in).

    Covers: client-apps > Updating the app from the server > Access to the sign-in refused after an update

12. **macOS, app started from the `.dmg`:** start the app in the opened disk image, not from
    "Applications", against a newer server. It asks to move it to "Applications" first and offers
    no update; after moving it, it does.

    Covers: client-apps > Updating the app from the server > App outside the applications folder

13. **Offline content:** mark an album and a playlist, wait until both are available offline, then
    disconnect the computer from the network. The notice appears; play, seek, skip and search; quit
    and start the app: the offline content and the queue are there. Reconnect while a track plays:
    the music plays on, and the queue and the plays appear on the server. Listen to AAC copies too
    (offline quality below "Original"), on Linux with the packages the manual names. On a computer
    with a proxy configured in the system, without an exception for this computer, offline tracks
    still play.

    Covers: offline > Return to the server > Connection returns while playing
    Only by hand: offline > Playing without a connection > Proxy without an exception for this computer – the native file service and the web engine decide; `tools/desktop-check/play.py` proves it with the built app in the workflow `desktop`, but cannot name scenarios

### A7 Android app

On a real phone, with the `.apk` the release workflow signed for the release commit or a
candidate, and a server of the same version. Name the Android version and the manufacturer in the
result. The manual's page "The Android app" describes what the user sees; note where the system's
wording differs from it.

1. **Old web view:** on a phone or emulator whose "Android System WebView" is older than version
   115 (an Android image without updates), start the app. It shows a page that names the web view
   and what to update, in German on a German system. Update the web view and open the app again.

   Only by hand: client-apps > Android app > Web view too old – the web view of an emulator image cannot be made older by a test

2. **Install:** in the phone's browser open **Settings › Apps** of the server, download the `.apk`
   and open it. Allow the browser to install apps when the system asks, and note the warnings it
   shows. The app starts and is found in the launcher with its icon.
3. **Connect from the browser:** with the app installed, choose "Connect app" in the browser of
   the same phone, once with the app closed and once running. The app opens, shows the server's
   full address and asks; "Cancel" contacts nothing, confirming signs you in. Without the app,
   note what the browser does and that the text below the button still helps.

   Only by hand: client-apps > Connecting the app from the browser > App on the same phone – that a browser hands the link to Anthology and to no other app is up to the browser and Android; no test runs a browser beside the app

4. **Local network** (Android 17 or newer): with the server at home, the app explains the
   permission, the system asks, and it connects. Refuse it once and follow "Open settings".
5. **Hours with the screen off:** start a long album or playlist, lock the phone and leave it for
   several hours, on battery and with the system's battery saving as it comes. Every track
   plays, the server's history holds the plays. Note whether the manufacturer's battery rules end
   the app, and whether the setting the manual names helps.
6. **Lock screen and headphones:** title, artist and cover show on the lock screen; pause, next and
   previous work there and with the buttons of wired and Bluetooth headphones. Unplugging or
   disconnecting pauses the music, and it does not go on over the loudspeaker.
7. **Real call:** play music and have someone call. Answer, talk, hang up: the music pauses and
   goes on. The emulator proof lets the system's clock take the audio focus as a call does,
   because the emulator on GitHub has no radio that could ring.
8. **Swiping away:** remove the app from the recent apps while music plays: the music and the
   notification end; the next start shows the queue paused and goes on with "play".
9. **From Wi-Fi to mobile data:** on a phone with a mobile plan and a server it reaches from
   outside, play an album at home and leave the house, or switch Wi-Fi off, with the screen off.
   The music goes on over mobile data without the user doing anything, and the following tracks
   play.

   Only by hand: playback > Playback on this device > From Wi-Fi to mobile data – the emulator on GitHub has no mobile network

10. **A real train** (offline content): mark an album and a playlist at home, then travel with the
    phone in your pocket through places without reception. The stored tracks follow one another,
    a track that is not stored is passed over after a short wait, and when reception returns the
    music plays on; queue and history on the server follow.
11. **Downloads and the manufacturer:** mark a long playlist, lock the phone and leave it. The
    downloads end by themselves, on Wi-Fi only; note whether the manufacturer's battery rules
    stop them, and what "Stop" in the notification and in the system's task manager does.
12. **Update:** with an installed app that is older than the server (two candidates), agree to the
    update, allow the app to install apps, and answer the system's question; also decline once. The
    new version is installed, you stay signed in, and **Settings › About Anthology** shows it.

## After the release

With the published packages and images.

### B1 SELinux host

1. Install the Compose package and the Quadlet package of the release on a host with SELinux
   (Fedora), run `deploy/smoke-test.sh`, import a folder and play a track.

## Results

Copy [the template](result-template.md) to `docs/acceptance/<version>.md`, fill it in and commit
it in a pull request after the release. Record no personal data, account names or addresses.
"Not checked" needs a reason and is allowed while releases are pre-releases.
