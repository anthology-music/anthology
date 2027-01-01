# Changelog

All notable changes to Anthology are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/). Versions below 1.0.0 are pre-releases.

## [Unreleased]

### Added

- **Android app** (Android 8.0 or newer, phones and tablets) with the interface of the web client; it works without Google's services.
  - Music plays on with the screen off and in other apps, controlled from the notification, the lock screen and headphones; it pauses for calls and unplugged headphones and goes on by itself after a gap in the network of up to ten minutes. Removing the app from the recent apps stops it.
  - You choose your server as in the desktop app; on newer Android versions the app explains and asks for the permission to reach devices in the home network. The sign-in is stored encrypted and is not part of the device's backups.
  - It is not on Google Play.
- **Offline listening in the Android app:** mark albums and playlists as in the desktop app and play them without a connection, also with the screen off.
  - Downloads run in the background with a notification that can stop them, over connections that Android does not count as metered unless you switch "Only over Wi-Fi" off; 1 GB of the device stays free.
  - When the connection is lost, the stored tracks of the queue follow one another and the queue stays whole; when it is back, the music plays on and queue and plays reach the server.
- **"Prefer stored music"** (both apps, on at first): a stored track plays from its copy also with a connection.
- **The Android app from your own server:** every release holds a signed `.apk`; "Apps" puts it first on Android and names the next step, "Connect app" works in the browser of the same phone, and the app updates itself from your server after you agree, also over plain HTTP.
- **Offline listening in the desktop app:** mark albums and playlists to keep them on this computer and play them without a connection to your server.
  - The app downloads in the background, goes on after interruptions, keeps the copies current and shows the state of every mark; you set the quality and a space limit per device, and at least 5 GB of the disk stay free.
  - Without a connection it shows your offline content, with search and its own queue; when the server is back, the music plays on, the queue replaces the one on the server, and your plays and favorites are added with their times.
  - The web client offers no offline use.
- **Desktop app** for Linux (`.deb`, `.rpm`), Windows (installer for one user) and macOS (Intel and Apple processors), with the packages and their checksums on the release page; they are not signed with a paid certificate, so Windows and macOS warn.
  - You enter the address of your server; the app prefers HTTPS, trusts the certificates your system trusts and asks before it connects without encryption. The sign-in is kept in the system's credential store.
  - Closing the window while music plays on this computer keeps it playing; a tray icon offers show, play or pause, next and quit, and starting the app again shows its window.
  - Downloads ask where to save and show progress and result; links open in your browser.
  - The release also holds a list of the desktop packages (`packages.json`), signed with the project's key, and an update archive for macOS; the app checks them when it updates itself from your server.
- **The app from your own server:** signed-in users find "Apps" in the settings of the web client, with the package for their computer first, in exactly the server's version.
  - The server fetches a package from the project's release when someone first asks for it, shows the progress or why it failed, and offers only files that the signed list covers.
  - Operators can put the files into a folder (`ANTHOLOGY_APPS_DIR`) or switch fetching off (`ANTHOLOGY_APPS_DOWNLOAD=false`).
  - Operators with a certificate authority of their own can offer its certificate (`ANTHOLOGY_TLS_CA_FILE`), shown with its fingerprint to compare.
  - "About Anthology" also lists the licenses of the app's components.
- **The app connects and updates itself through your server:**
  - "Connect app" in the settings of the web client opens the installed app, which shows the server's address and, after your confirmation, signs you in with a one-time code, without address or password typed.
  - An app that is older than the server offers the update, shows its progress and installs it only when you agree, on Windows and macOS over HTTPS; you stay signed in. On Linux and without encryption it offers the package for download. On macOS the system asks for your password once after each update.
  - A notice says if the server is too old for the app.
- **Server not reachable:** if the server does not answer when you open Anthology, a page says so and offers to try again; you stay signed in instead of being sent to the sign-in form. Signing out while the sign-in is being renewed now stays signed out.
- **Works:**
  - originals, arrangements, medleys and adaptations with composers, lyricists and arrangers as persons, instrumentation, grade, duration and ISWC;
  - the originals of a medley in order, with play actions, and "Acquire" for originals missing from the library; recordings of a work; "Contained in";
  - works of identified recordings fetched from MusicBrainz in the background, without review; people's changes win;
  - persons with their works, renamed and merged by editors;
  - works in the search with the filters `work:`, `arranger:` and `grade:`, and the search within a work;
  - favorite works.
- **Publishers (admins):** register the websites of music publishers with a generic adapter (structured data or HTML selectors), run a test search and activate them after confirming their terms of use. Requests follow `robots.txt` and a rate limit and cannot reach the operator's network.
- **Editions from publishers:**
  - editors search a work at all active publishers from its page, and arrangements, medleys, adaptations and works with an arranger are searched once a day;
  - a matching product waits in the review list, which shows what accepting changes (edition, empty fields, arrangers, original); a product confirmed by its ISWC or ISMN is linked without review and only fills empty fields;
  - the work page lists the editions with a link to the publisher's product page, and editors can unlink and restore them;
  - the search filter `publisher:` finds the works with an edition of a publisher.
- **Publisher profiles and plugins (admins):**
  - import a publisher profile from a file or an https address; it fills the form of a new publisher, which still needs a test search and the confirmation of the terms;
  - on demand, a newer version of the profile shows what it changes, marks values you changed too, and applies only what you choose;
  - publisher plugins in the plugin folder (`/data/plugins`, `ANTHOLOGY_PLUGINS_DIR`, an own volume in Compose and Quadlet) are loaded at the start and listed with version, license and state.
- **Publisher catalogue files (admins):** import a CSV or Excel list, from a publisher without a searchable website or of your own sheet music; assign its columns in a preview, and the works are searched in it like on a website, without contacting anybody. A newer file replaces the catalogue, reports the rows it left out and searches the works again.
- **Publishers read by a language model (admins, optional):** the operator configures a language model, a self-hosted server with an OpenAI-compatible interface or the Claude API (`ANTHOLOGY_LLM_*`), and the adapter "Language model" reads publisher websites without usable structured data. What a model read only becomes a suggestion in the review list, with its passages. Only the page text is sent; pages reserved from text and data mining are never given to it, requests per day are limited, and a changed host needs a new test search and confirmation. Without configuration nothing changes.
- **Source services:** logins confirmed on the provider's page (link and code), as Tidal needs them, and a logout that also ends the session in the service and is repeated while the service cannot delete its stored session; orders of a logged-out source wait, show why and continue after the login; a cancelled order imports the tracks already downloaded and deletes incomplete files.

### Changed

- **Narrow windows,** also in the browser and the desktop app: the navigation lies at the bottom, and while tracks are selected for editing their actions take its place.
- **Apps:** an iPad whose browser calls itself a Mac now says that there is no app for it, as on other iPads.

### Fixed

- **Signed out after a lost answer:** a device whose network drops, or whose app ends, just while the sign-in is being renewed now stays signed in instead of being taken for a thief.
- **Transcodes with tags:** players can seek in them again; the copies made before are written anew. Update the server and the tagger together.
- A lost connection while you listen no longer marks tracks as missing and runs through the queue: the player keeps your place, and "play" goes on. After a long pause the track goes on as well.
- **History:** a track that cannot be played on the device and is passed over no longer counts as played.
- **Security, only servers started from a checkout of the repository without `ANTHOLOGY_DATA_DIR`:** the folder `server/data` with its signing keys was part of the repository, so these servers used keys that are public. The files are removed. If you run such a server, stop it, delete `server/data/keys/` and start it again; everyone then has to sign in again. The container images never contained the keys.
- **Jobs:** the overview counts waiting and paused jobs separately.
- **Signed out from another device:** a device in use now shows the sign-in page at once instead of staying on its page, and returns to that page after signing in.
- **Playback with SQLite:** starting another album or list while music plays no longer keeps the old track playing under the new title.

## [0.1.1] - 2026-10-30

### Fixed

- **Compose installation:** the database password file is bind-mounted with an SELinux relabel, so PostgreSQL and the server start on SELinux hosts such as Fedora; the instructions no longer recommend `chmod 600`, which kept the non-root server from reading the file.

## [0.1.0] - 2026-10-29

The first pre-release: the foundation, the core library and sources and delivery without the
desktop and mobile apps (milestones 1 to 3 of `docs/roadmap.md`). It is meant for trying
Anthology out; the review of the license separation (ADR 0004) is pending.

### Added

- **Installation:**
  - one pod of containers, installed with Podman Quadlet (rootless) or Docker or Podman Compose, for amd64 and arm64;
  - PostgreSQL, the tagger service and the server with the web app on one port;
  - installation packages for Compose and Quadlet with pinned images.
- **Accounts:** the first admin is created in the setup; then users with the roles admin, editor and listener, devices with sign-out, and personal settings.
- **Live lists:**
  - every list loads progressively over one WebSocket, from a local cache, with live updates;
  - interactive within two seconds at 500,000 tracks.
- **Library:**
  - artists, albums and tracks, in which one recording can appear on several albums (contexts);
  - managed and referenced originals, imports from server folders with a review before anything is changed, and identification through MusicBrainz and AcoustID;
  - duplicate detection, and replacement by better originals measured by their effective quality from a spectral analysis;
  - a system maintenance job.
- **Review and editing:**
  - a review list for uncertain results;
  - tag editing on the level a field belongs to, with bulk edits, undo, provenance, and a conflict list for automatic changes of protected values;
  - search with a syntax for fields and filters.
- **Covers:**
  - front covers from uploads, the Cover Art Archive, source downloads and embedded images, ranked and protected;
  - a gallery of further images;
  - thumbnails in every list.
- **Listening:**
  - in the browser, with the queue on the server;
  - format-aware delivery with transcodes that never upscale, and context tags in transcodes and downloads;
  - downloads of tracks and albums (zip) with the tags of their album.
- **Raumfeld:**
  - zones found by SSDP or entered by address;
  - the queue handed over to a zone and played by the server, with the app as a remote control;
  - zones, rooms and volumes managed from the app.
- **Personal data:**
  - private and shared playlists, with folders, undo and playlist files (M3U, PLS, XSPF);
  - favorites;
  - a play history with play counts.
- **Source services:** the source service interface v1 for separate services that offer music from other sources, with orders and an import that confirms itself (`docs/architecture/source-service-api.md`).
- **About:** Settings › About Anthology shows the versions and the licenses of all components.
- **Interface language:** Settings › Language switches the interface between German and English per device.
- **User manual:** in English and German, with screenshots of the app, published per release on GitHub Pages.

[Unreleased]: https://github.com/anthology-music/anthology/compare/v0.1.1...HEAD
[0.1.1]: https://github.com/anthology-music/anthology/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/anthology-music/anthology/releases/tag/v0.1.0
