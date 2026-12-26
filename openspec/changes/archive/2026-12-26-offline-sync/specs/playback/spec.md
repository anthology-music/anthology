# Spec Delta

## MODIFIED Requirements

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

### Requirement: Resume
The client SHALL report the current entry, the position and whether it plays to the server while playing and on every pause, skip and seek; after a reload the client SHALL show the queue's current entry at the reported position, paused. Without a connection the app SHALL keep both itself (see offline).

#### Scenario: Reload during playback
- **WHEN** the user reloads the page two minutes into a track
- **THEN** the player shows that track at about two minutes, paused, and continues there on "play"
