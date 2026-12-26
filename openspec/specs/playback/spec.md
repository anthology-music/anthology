# playback Specification

## Purpose
Play music on the client device or on multi-room systems in the same network through exchangeable output adapters, with the client acting as remote control.

## Requirements

### Requirement: Output adapters
The system SHALL implement every playback target as an output adapter with a common interface (discover, play, pause, resume, stop, seek, volume, state, group/ungroup where supported). Each adapter SHALL declare per device the audio formats it can play, and audio for that device SHALL be delivered according to the transcoding spec's format-aware delivery.

#### Scenario: New output type
- **WHEN** an output adapter for a new system is installed
- **THEN** its devices appear in the output picker without changes to core code

#### Scenario: Output cannot play the original's format
- **WHEN** a recording whose original is Opus is played on an output that does not declare Opus
- **THEN** the output receives a compatibility transcode

### Requirement: Output picker
Every client SHALL offer an output picker listing "this device" and all discovered outputs and zones.

#### Scenario: Switch to living room
- **WHEN** the user selects "Living room (Raumfeld)" in the output picker
- **THEN** playback continues on the Raumfeld speakers and the client becomes a remote control

### Requirement: Server-side control of network outputs
Discovery and control of network outputs SHALL run on the server; speakers SHALL fetch the stream directly from the server.

#### Scenario: Client closed during Raumfeld playback
- **WHEN** the client is closed while music plays on a Raumfeld zone
- **THEN** playback continues

### Requirement: Raumfeld support
The system SHALL provide a Raumfeld output adapter supporting zones, playback, volume and zone changes, and SHALL pass metadata as DIDL-Lite.

#### Scenario: Metadata on speakers
- **WHEN** a track is played on Raumfeld via a compilation
- **THEN** the Raumfeld system shows the compilation context metadata

### Requirement: Audio-only playback of videos
The system SHALL play any video as audio only on demand, including on audio-only outputs.

#### Scenario: Concert video on Raumfeld
- **WHEN** a user plays a concert video on a Raumfeld zone
- **THEN** only its audio is played on the speakers

### Requirement: Playback on this device
The client SHALL play tracks on the device it runs on, fetching the audio over HTTP with range requests from signed URLs (see sync-protocol, Signed media URLs). An app that has stored exactly the file it would receive SHALL play it from the device instead (see offline). The device SHALL receive the original or a transcode as the transcoding spec decides for its bitrate setting and its playable formats.

#### Scenario: Playing an album in the browser
- **WHEN** a user presses "Play" on an album in the browser
- **THEN** the first track starts playing in the browser
- **AND** the audio is requested with a signed URL, without auth headers

#### Scenario: Seeking
- **WHEN** the user drags the seek bar to the middle of a track
- **THEN** playback continues there after a range request for that part of the file

#### Scenario: Bitrate setting
- **WHEN** a browser set to 128 kbit/s plays a FLAC original
- **THEN** it receives AAC at 128 kbit/s

#### Scenario: Track that is stored on the computer
- **WHEN** the app is connected and plays a track whose file it has stored in the quality it would receive
- **THEN** it plays its own file and requests no audio from the server

#### Scenario: Stored in a lower quality
- **WHEN** the app streams in "Original" and has the track stored only with 256 kbit/s
- **THEN** it plays the original from the server

### Requirement: Play queue
The system SHALL keep one play queue per user and device on the server with its entries in order, the current entry, the position within it and whether it plays; the queue SHALL be available as a subscription that follows every change, and SHALL hold at most 10,000 entries. Only an app that plays without a connection SHALL keep a queue of its own, which replaces the one on the server when the connection returns (see offline).

#### Scenario: Queue follows changes
- **WHEN** the user adds a track to the queue
- **THEN** the queue subscription receives the new entry at its place

#### Scenario: Long list
- **WHEN** a user starts playback of a list with 50,000 tracks
- **THEN** the queue holds the 10,000 tracks from the chosen one on
- **AND** the user is told that the queue was shortened

#### Scenario: Removed track
- **WHEN** a track in the queue is removed from the library
- **THEN** its entry leaves the queue

#### Scenario: Queue taken over from an app
- **WHEN** an app hands over a queue in which the same track stands twice and the second one is current
- **THEN** the second one is the current entry on the server, at the position of the app

### Requirement: Starting playback
The client SHALL offer to play an album, to play a list from a chosen track, to play a track next and to add tracks to the end of the queue; playing an album or a list SHALL replace the queue, "play next" and "add to queue" SHALL keep it.

#### Scenario: Play from a track
- **WHEN** a user starts the third track of an album
- **THEN** the queue holds the album's tracks in order and playback starts with the third

#### Scenario: Play next
- **WHEN** a user chooses "play next" on a track while another track plays
- **THEN** the track is inserted after the current entry and the current track keeps playing

### Requirement: Resume
The client SHALL report the current entry, the position and whether it plays to the server while playing and on every pause, skip and seek; after a reload the client SHALL show the queue's current entry at the reported position, paused. Without a connection the app SHALL keep both itself (see offline).

#### Scenario: Reload during playback
- **WHEN** the user reloads the page two minutes into a track
- **THEN** the player shows that track at about two minutes, paused, and continues there on "play"

### Requirement: Player controls
The client SHALL show the current track with title, artist and album, previous, play/pause and next, a seek bar with elapsed and total time, a volume control and the queue, and SHALL answer the operating system's media keys.

#### Scenario: Media key
- **WHEN** the user presses the "next" media key while a track plays
- **THEN** the next entry of the queue starts

#### Scenario: Previous
- **WHEN** the user presses "previous" more than three seconds into a track
- **THEN** the track starts again from the beginning

### Requirement: Formats the device cannot play
The client SHALL detect which formats the device can play and report them to the server; when no delivery is possible for an entry (e.g. its transcode failed), the client SHALL mark it as not playable on this device and SHALL skip it during playback; such entries SHALL stay in the queue.

#### Scenario: AIFF in the browser
- **WHEN** the queue reaches an AIFF original in a browser that cannot play AIFF
- **THEN** the browser receives a transcode and plays it

#### Scenario: Failed transcode
- **WHEN** the transcode of an entry fails
- **THEN** the entry is marked "not playable on this device" and the next entry starts
