## ADDED Requirements

### Requirement: Access of the app's player
The Android app's player SHALL follow the queue of its device with an access of its own, which SHALL be bound to user and device, SHALL be good only for reporting its playback and learning the current and the next entry, SHALL be renewed by every use and SHALL expire after 24 hours without one. It SHALL end with the sign-in of the device.

#### Scenario: Nothing but the own queue
- **WHEN** someone uses the player's access for any other request
- **THEN** the server rejects it

#### Scenario: Address of a file instead of the access
- **WHEN** a signed address of a track or an image is used to follow the queue
- **THEN** the server rejects it

#### Scenario: Device signed out
- **WHEN** the device is signed out or the user is blocked while music plays
- **THEN** the server rejects the player's access and the music ends at the latest with the track that plays or, if it was already loaded, the one after it

#### Scenario: A day without the server
- **WHEN** the player had no contact to the server for more than 24 hours and the user presses play on the lock screen
- **THEN** nothing new is loaded until the user has opened the app

#### Scenario: Report sent late
- **WHEN** a report of the player arrives after the queue has moved on
- **THEN** the queue stays where it is, no play is counted, and the answer names the current entry

#### Scenario: Zone chosen
- **WHEN** the device controls a zone and its player still reports
- **THEN** the zone's queue does not change and the player ends

## MODIFIED Requirements

### Requirement: Playback on this device
The client SHALL play tracks on the device it runs on, fetching the audio over HTTP with range requests from signed URLs (see sync-protocol, Signed media URLs). An app that has stored exactly the file it would receive SHALL play it from the device instead (see offline). The device SHALL receive the original or a transcode as the transcoding spec decides for its bitrate setting and its playable formats. An address that has expired SHALL be renewed without the user noticing. A lost network SHALL NOT mark a track as missing: the client SHALL keep entry and position. The Android app SHALL go on by itself when the network returns within ten minutes.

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

#### Scenario: Going on after a long pause
- **WHEN** a user pauses a track, and presses play after the signed address has expired
- **THEN** the track goes on at the same position and is not marked as missing

#### Scenario: Short interruption of the network
- **WHEN** the network is gone for a minute while the Android app plays
- **THEN** the music goes on at the latest when the network is back, at the same position, and no track is skipped

#### Scenario: From Wi-Fi to mobile data
- **WHEN** the phone changes its network while a track plays and the server is reachable in both
- **THEN** the track plays on

#### Scenario: Network gone for long
- **WHEN** the network returns more than ten minutes after the music stopped
- **THEN** the player is paused at the position where it stopped

#### Scenario: Seeking in a transcode on Android
- **WHEN** the Android app plays a finished transcode and the user seeks
- **THEN** playback continues at the chosen position

### Requirement: Resume
The client SHALL report the current entry, the position and whether it plays to the server while playing and on every pause, skip and seek; after a reload the client SHALL show the queue's current entry at the reported position, paused. In the Android app the player itself SHALL report, also while the interface does not run; if it still plays when the interface is loaded anew, the interface SHALL show what plays instead. Without a connection the app SHALL keep both itself (see offline).

#### Scenario: Reload during playback
- **WHEN** the user reloads the page two minutes into a track
- **THEN** the player shows that track at about two minutes, paused, and continues there on "play"

### Requirement: Player controls
The client SHALL show the current track with title, artist and album, previous, play/pause and next, a seek bar with elapsed and total time, a volume control and the queue, and the Android app SHALL leave the volume of the phone to the keys of the device, and SHALL answer the operating system's media keys.

#### Scenario: Media key
- **WHEN** the user presses the "next" media key while a track plays
- **THEN** the next entry of the queue starts

#### Scenario: Previous
- **WHEN** the user presses "previous" more than three seconds into a track
- **THEN** the track starts again from the beginning

### Requirement: Play queue
The system SHALL keep one play queue per user and device on the server with its entries in order, the current entry, the position within it and whether it plays; the queue SHALL be available as a subscription that follows every change, and SHALL hold at most 10,000 entries. A skip or a report that names the entry it starts from SHALL change nothing if that entry is no longer the current one. Only an app that plays without a connection SHALL keep a queue of its own, which replaces the one on the server when the connection returns (see offline).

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

#### Scenario: Skip sent twice
- **WHEN** the answer to a skip gets lost and the client sends it again
- **THEN** the queue has moved on by one entry and the play is counted once
