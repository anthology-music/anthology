## MODIFIED Requirements

### Requirement: Playback on this device
The client SHALL play tracks over HTTP with range requests from signed URLs, as the original or a transcode (see transcoding). An app SHALL play a stored copy of a track instead (see offline), or only exactly the file it would receive if the user has switched "Prefer stored music" off. Expired addresses SHALL be renewed unnoticed. A lost network SHALL NOT mark a track as missing: its position SHALL be kept, and the Android app SHALL go on by itself when the network returns within ten minutes.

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
- **WHEN** the app streams in "Original", has the track stored only with 256 kbit/s, and "Prefer stored music" is off
- **THEN** it plays the original from the server

#### Scenario: Going on after a long pause
- **WHEN** a user pauses a track, and presses play after the signed address has expired
- **THEN** the track goes on at the same position and is not marked as missing

#### Scenario: Short interruption of the network
- **WHEN** the network is gone for a minute while the Android app plays a queue without stored tracks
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

#### Scenario: Stored music preferred
- **WHEN** an app with unchanged settings streams in "Original" and has the track stored with 256 kbit/s
- **THEN** it plays the stored copy and requests no audio from the server

#### Scenario: Stored and streamed tracks in one queue
- **WHEN** a queue on the phone holds stored tracks and others, and the screen is off
- **THEN** all of them play in the order of the queue

### Requirement: Access of the app's player
The Android app's player SHALL follow the queue of its device with an access of its own, which SHALL be bound to user and device, SHALL be good only for reading that queue, reporting its playback and handing back what it played without a connection, SHALL be renewed by every use and SHALL expire after 24 hours without one. It SHALL end with the sign-in of the device.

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
- **THEN** stored tracks of the queue play, and nothing else is loaded until the user has opened the app

#### Scenario: Report sent late
- **WHEN** a report of the player arrives after the queue has moved on
- **THEN** the queue stays where it is, no play is counted, and the answer names the current entry

#### Scenario: Zone chosen
- **WHEN** the device controls a zone and its player still reports
- **THEN** the zone's queue does not change and the player ends
