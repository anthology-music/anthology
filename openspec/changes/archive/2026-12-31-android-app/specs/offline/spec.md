## MODIFIED Requirements

### Requirement: Installed apps only
Offline content SHALL be offered only by installed apps that store files reliably; for now this is the desktop app. The web client SHALL NOT offer it, because a browser may delete it at any time.

#### Scenario: Album in the browser
- **WHEN** a user opens an album in the web client
- **THEN** no action for offline use is offered

#### Scenario: Album in the Android app
- **WHEN** a user opens an album in the Android app
- **THEN** no action for offline use is offered

#### Scenario: Server without offline support
- **WHEN** the app is connected to an older server that does not know offline content
- **THEN** no action for offline use is offered

### Requirement: Marking for offline use
Users of an app with offline content (see Installed apps only) SHALL be able to mark albums and playlists for offline use on this device and to remove the mark. Only marked content SHALL be stored, and a mark SHALL follow later changes of the album or playlist.

#### Scenario: Album marked
- **WHEN** a user marks an album for offline use
- **THEN** all its tracks are downloaded and the album is shown as available offline

#### Scenario: Playlist changes
- **WHEN** a track is added to a marked playlist and another one is removed
- **THEN** after the next sync the new track is stored and the removed one is gone, unless another mark needs it

#### Scenario: Mark removed
- **WHEN** a user removes the mark of an album
- **THEN** its files are deleted, except those that another mark needs

#### Scenario: Playlist no longer shared
- **WHEN** the owner of a shared playlist makes it private
- **THEN** the marks of other users on it end and their files are deleted with the next sync

#### Scenario: Playlist of someone else
- **WHEN** a user asks to mark a private playlist of another user, or an album that does not exist
- **THEN** the request is rejected with the same answer in both cases

#### Scenario: Two computers
- **WHEN** a user marks an album on one of their two computers
- **THEN** it is not marked on the other one

#### Scenario: Without a connection
- **WHEN** a user wants to mark an album or remove a mark without a connection
- **THEN** the app says that this needs the connection to the server
