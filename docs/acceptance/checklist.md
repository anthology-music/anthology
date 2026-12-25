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

## After the release

With the published packages and images.

### B1 SELinux host

1. Install the Compose package and the Quadlet package of the release on a host with SELinux
   (Fedora), run `deploy/smoke-test.sh`, import a folder and play a track.

## Results

Copy [the template](result-template.md) to `docs/acceptance/<version>.md`, fill it in and commit
it in a pull request after the release. Record no personal data, account names or addresses.
"Not checked" needs a reason and is allowed while releases are pre-releases.
