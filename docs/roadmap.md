# Roadmap

The order of work follows the milestones in `docs/concept/anthology-six-pager.md` (section 8). Behavior is defined by `openspec/specs/`; every item below enters the code base through an OpenSpec change.

## Milestones

1. **Foundation** – server skeleton (`api`, `db`, `core`), jobs, users and devices with signed media URLs, tagger service, pod setup, sync protocol with progressive loading.
2. **Core library** – managed and referenced originals, MusicBrainz identification, duplicate detection with effective quality, review list, library import, Streaming and Local views with listening and editing.
3. **Sources and delivery** – generic source service interface and source services (separate repositories), format-aware transcoding, tagged downloads, Raumfeld output, desktop app and Android app with offline storage. Order of the rest (decided): the desktop app (change `desktop-app`), then offline content in it (change `offline-sync`, implemented), then the mobile apps; no offline content in the browser.
4. **Works and more** – works, arrangements and medleys, publisher registry with generic adapters, profiles and catalogue files, LLM extractor, in-house CD ripper, video.
5. **Sheet music** – storage and playback from MusicXML, recognition from PDFs with review, practice features.

## Later

Collected decisions to revisit or features deferred on purpose; each needs its own OpenSpec change (and a domain, where noted) before implementation.

| Topic | Origin | Note |
|---|---|---|
| FUSE view with context tags for other programs | ADR 0008 | new domain; server module only once specified |
| S3-compatible `BlobStore` adapter for tag images and caches | ADR 0019 | file system adapter exists (`core/blobs.py`, archived change `covers`); presigned redirects or proxying for media URLs |
| Opus as an additional transcode target | ADR 0013 | per-device option |
| Sample-rate/bit-depth limits of playback targets | spec `transcoding` (archived change `playable-delivery-format`) | extends the format capability list |
| Virtual header splicing for FLAC/MP3 downloads | ADR 0008, `library` spec (Context-tagged downloads) | optimisation only, no behavior change |
| HTOA, CD-Text and pre-emphasis in the CD ripper | ADR 0018 | |
| CUETools database (CTDB) as second rip verification | ADR 0018 | |
| Further multi-room systems (Sonos, Chromecast) | ADR 0011 | new output adapters |
| OIDC sign-in (Authentik, Keycloak) | ADR 0015 | configured via environment variables (issuer, client, admin group); members of the admin group become admins; local accounts stay available and the admin can disable local sign-in |
| Protection against password guessing (increasing delay per user name and IP, no permanent lock-out) | change `users-and-devices` | |
| Binary encoding of the sync protocol | change `sync-protocol-details` | negotiated via protocol version |
| Smart playlists (saved search plus play count, last played) | change `personal-data` | uses the search syntax |
| Works, videos and playlists in the search (items, filters `source`, `favorite`, playlist/folder/work contexts) | change `search` | the changes that build works, video, sources and personal data extend the `search` spec |
| Suggesting a new arrangement when a search for an original finds one at a publisher | change `publisher-editions` | [issue #72](https://github.com/anthology-music/anthology/issues/72); until then such hits are ignored |
| Exporting a publisher as a profile, and attaching a profile to a publisher set up by hand | change `publisher-profiles` | |
| Looking for newer profile versions on a schedule, and browsing a directory of profiles (`anthology-publishers`) | change `publisher-profiles` | today only an admin asks; a schedule would contact third parties unattended |
| Offline video | change `offline-sync` | per-device resolution limit applies |
| Offline: editing playlists, and the filter syntax of the search, without a connection | change `offline-sync` | playlist edits merge through their order keys |
| Offline: rules for Wi-Fi and metered connections | change `offline-sync` | come with offline content on Android (`android-offline`); the setting for Wi-Fi only exists |
| Offline content in the Android app (`android-offline`) | change `android-app` | stored tracks stand in the same queue as streamed ones; the player takes its next entry from an exchangeable source |
| Publishing the Android app on Google Play | change `android-app` | decided: later; first the user's server and GitHub. Google Play restricts the permission to install apps, so a build for it has to leave the update from the server out |
| Android Auto | change `android-app` | none specified |
| Connecting the app by scanning a QR code | change `android-app` | today "Connect app" works in the browser of the same phone, else the address is typed |
| Controlling a speaker zone from the lock screen | change `android-app` | the phone plays nothing and shows no notification while it controls a zone |
| A player bar of one row with a large player view (narrow windows) | change `android-app` | agreed as a project of its own |
| Signing the desktop packages with paid certificates (Windows, macOS notarization) | change `desktop-app` | until then the systems warn, and Windows' Smart App Control blocks the app |
| Desktop app: starting with the system, finding servers in the network, several servers side by side, AppImage and arm64 packages for Linux and Windows | change `desktop-app` | none specified |
| Purchase stores as sources | `sources` spec (source service interface v1) | a separate source service per store |

## Open questions

| Question | Status |
|---|---|
| Instrument sounds (soundfont) for sheet-music playback and its license | open |
| Practice mode for parts that exist only as PDF (without recognition) | open |
| App for iPhone and iPad | answered: none; Android is the only mobile app (ADR 0007), so no Apple membership is needed |
| Multi-room discovery with rootless Podman without host networking | answered: host networking for discovery, or the host's address entered by an admin (change `raumfeld-output`, `docs/install.md`) |
| Legal review of the license separation before the first public release | planned (ADR 0004) |
