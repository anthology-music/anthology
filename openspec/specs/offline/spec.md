# offline Specification

## Purpose
Let users take albums and playlists with them in the installed app, play them without a connection to the server, and bring back what happened in the meantime.

## Requirements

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

### Requirement: Installed apps only
Offline content SHALL be offered only by installed apps that store files reliably; these are the desktop app and the Android app. The web client SHALL NOT offer it, because a browser may delete it at any time.

#### Scenario: Album in the browser
- **WHEN** a user opens an album in the web client
- **THEN** no action for offline use is offered

#### Scenario: Album in the Android app
- **WHEN** a user opens an album in the Android app, connected to a server that supports it
- **THEN** the album can be marked for offline use

#### Scenario: Server without offline support
- **WHEN** the app is connected to an older server that does not know offline content
- **THEN** no action for offline use is offered

### Requirement: Offline quality
Offline copies SHALL be stored in the offline bitrate of the user and device (default: the streaming bitrate) in a format the device can play (see transcoding, Format-aware delivery).

#### Scenario: Different offline quality
- **WHEN** a device streams in "Original" and its offline bitrate is 256 kbit/s
- **THEN** a FLAC original is stored as AAC with 256 kbit/s

#### Scenario: Quality changed
- **WHEN** the user changes the offline bitrate
- **THEN** the copies are renewed in the new quality, and each stays playable until its new copy is complete

### Requirement: Storage space
Without a limit set by the user, offline content SHALL be limited only by the disk, of which at least 5 GB on a computer and 1 GB on a phone or tablet SHALL stay free. Users SHALL be able to set a limit per device. Marked content SHALL NOT be deleted to make room.

#### Scenario: Limit reached
- **WHEN** a user marks a playlist that needs more than what is left of their limit
- **THEN** the app says how much space is missing and downloads only what fits
- **AND** nothing that was stored before is deleted

#### Scenario: Disk almost full
- **WHEN** a download would leave less than 5 GB free on the disk of a computer, or less than 1 GB on a phone
- **THEN** it stops and the app names the reason

#### Scenario: Limit lowered
- **WHEN** a user sets a limit below what is already stored
- **THEN** nothing is deleted and nothing more is downloaded

#### Scenario: Renewal does not fit
- **WHEN** a copy has to be renewed and the new file does not fit into the limit or cannot be delivered
- **THEN** the old copy stays playable and the app says that it is not current

### Requirement: Downloading in the background
Downloads SHALL run while the app is used, on Android also with the screen off or in another app, SHALL show their progress, and SHALL go on after an interruption where they stopped. A copy SHALL be used only when it is complete. A track that cannot be delivered SHALL be named and SHALL NOT stop the others.

#### Scenario: Connection breaks
- **WHEN** the connection breaks in the middle of a file and returns
- **THEN** the download goes on with the missing part

#### Scenario: App closed
- **WHEN** a user quits the app during a download and starts it again
- **THEN** the download goes on

#### Scenario: Server file changed in between
- **WHEN** the file on the server changed while its download was interrupted
- **THEN** it is downloaded from the beginning and no mixture of both is used

#### Scenario: Track cannot be delivered
- **WHEN** the server cannot deliver one track of a marked album
- **THEN** the other tracks are stored and the album says that one track is missing

#### Scenario: Others are listening
- **WHEN** the server may run two or more transcodes at a time, a large playlist is being prepared for one device, and another user starts a track that needs a transcode
- **THEN** that transcode starts without waiting for those of the playlist

#### Scenario: Screen off during a download
- **WHEN** a user marks a playlist on the phone and switches the screen off
- **THEN** the download goes on to its end, and a notification shows its progress

#### Scenario: Download stopped from the notification
- **WHEN** a user stops the download in the notification
- **THEN** it ends, what is complete stays available, and the marks stay
- **AND** it goes on after the next start of the app, or when the user presses "Sync now"

#### Scenario: Notifications not allowed
- **WHEN** the user does not allow the app to show notifications
- **THEN** the download runs all the same

### Requirement: Keeping copies current
A copy SHALL be renewed when the original is replaced and the offline quality gives a different file. Changes of titles, artists and covers SHALL be taken over without downloading the audio again.

#### Scenario: Better original
- **WHEN** the original of an offline track is replaced by one of higher quality
- **THEN** the copy is renewed with the next sync

#### Scenario: Album title corrected
- **WHEN** an editor corrects the title of an offline album
- **THEN** the app shows the new title after the next sync without downloading the tracks again

### Requirement: Several accounts on one device
Equal files SHALL be stored once per device, and each account SHALL see and play only its own offline content.

#### Scenario: Same album for two accounts
- **WHEN** two accounts mark the same album on one computer in the same quality
- **THEN** the files are stored once and each account has the album in its offline content

#### Scenario: One of them removes the mark
- **WHEN** one of the two accounts removes its mark
- **THEN** the album stays available for the other one

#### Scenario: Signed out
- **WHEN** nobody is signed in on the device
- **THEN** no offline content is shown

### Requirement: Using the app without a connection
Without a connection to the server, a signed-in user with offline content SHALL be able to use their marked albums and playlists and SHALL see a notice that the server is not reachable. The app SHALL notice by itself when the connection is lost and when it returns.

#### Scenario: Start without a connection
- **WHEN** a signed-in user with offline content starts the app while the server cannot be reached
- **THEN** the app shows their marked albums and playlists and the notice

#### Scenario: Address without an answer at the start
- **WHEN** the app starts in a network in which the server's address gives no answer at all
- **THEN** the offline content is shown within three seconds

#### Scenario: Foreign answer
- **WHEN** the sign-in page of a public Wi-Fi answers instead of the server
- **THEN** the app treats this as no connection and keeps the sign-in

#### Scenario: Connection lost
- **WHEN** the connection is lost while the app is open
- **THEN** the notice appears and the open page stays
- **AND** the next navigation leads to the offline content, without a new sign-in

#### Scenario: Connection returns
- **WHEN** the server can be reached again
- **THEN** the notice disappears and the whole library is available again

#### Scenario: Server refuses
- **WHEN** the server can be reached and has signed out the device
- **THEN** the app shows the sign-in and no offline content

#### Scenario: No credential store
- **WHEN** the computer has no credential store and the user starts the app without a connection
- **THEN** no offline content is shown, and after the next sign-in it is available without downloading it again

#### Scenario: Signing out without a connection
- **WHEN** a user signs out without a connection
- **THEN** the app warns that signing in needs the server, and signs out only after a confirmation

### Requirement: Playing without a connection
Without a connection the app SHALL play offline content on this device with its own queue: play an album or playlist from any track, play next, add to the queue, skip and seek. Tracks that are not stored SHALL be shown as not available and skipped. The Android app SHALL do so with the screen off too, and SHALL wait 15 seconds before it leaves a track that it cannot load. Skipped tracks SHALL stay in the queue.

#### Scenario: Album without a connection
- **WHEN** a user starts the third track of an offline album without a connection
- **THEN** it plays, and the following tracks of the album after it

#### Scenario: Connection lost while playing
- **WHEN** the connection is lost while an offline album plays
- **THEN** the music plays on, with a short gap at most, and the next tracks of the queue that are stored follow

#### Scenario: Connection breaks without notice
- **WHEN** the connection breaks without the system reporting it and the track ends
- **THEN** the next stored track of the queue follows

#### Scenario: Restart without a connection
- **WHEN** a user quits the app during a track and starts it again, both without a connection
- **THEN** the player shows that track at its position, paused

#### Scenario: Proxy without an exception for this computer
- **WHEN** the system sends all requests through a proxy, without an exception for this computer, and a user plays an offline track
- **THEN** the track plays, and the proxy receives no request for it

#### Scenario: Connection lost with the screen off
- **WHEN** the phone plays a queue of stored and other tracks with the screen off and the connection is lost for an hour
- **THEN** the stored tracks of the queue play one after the other

#### Scenario: Short gap before a track that is not stored
- **WHEN** the next track is not stored, the connection is lost, and it returns within 15 seconds after the end of the current one
- **THEN** that track plays and is not skipped

#### Scenario: Back to a skipped track
- **WHEN** the phone has skipped a track that is not stored, and the connection is back
- **THEN** the track still stands at its place in the queue, and "previous" or choosing it plays it

#### Scenario: Stream runs dry
- **WHEN** the phone streams a track on Wi-Fi of which it has a stored copy in lower quality, "Prefer stored music" is off, and the connection is lost
- **THEN** the stored copy goes on at the same position

#### Scenario: Next pressed without a connection
- **WHEN** a user without a connection presses next on the headphones and the next track is not stored
- **THEN** the next stored track plays at once

#### Scenario: Nothing stored follows
- **WHEN** the connection is lost and no later track of the queue is stored
- **THEN** the music stops and goes on by itself when the connection returns within ten minutes

### Requirement: Return to the server
When the connection returns after the user has played without it, the music SHALL play on without interruption, and the queue of the app SHALL replace the queue of this device on the server.

#### Scenario: Connection returns while playing
- **WHEN** the connection returns while an offline track plays
- **THEN** the track plays on, and the queue on the server holds the tracks of the app's queue with this one as the current

#### Scenario: Nothing played
- **WHEN** the connection returns and the user has played nothing without it
- **THEN** the queue on the server is unchanged

#### Scenario: Queue with tracks that are not stored
- **WHEN** the connection was lost during a queue in which only some tracks are stored, and returns
- **THEN** the queue on the server has all its tracks again

#### Scenario: App closed before the return
- **WHEN** a user has played without a connection, quits the app and starts it with a connection
- **THEN** the queue on the server is that of the app, paused at its position

#### Scenario: Current track deleted meanwhile
- **WHEN** the track that plays was removed from the library before the connection returns
- **THEN** it plays to its end and the next track of the queue follows

#### Scenario: Device controlled a zone
- **WHEN** the device controlled a zone before, and the user has played on the device without a connection
- **THEN** the device keeps playing itself and the zone plays on

#### Scenario: Return with the screen off
- **WHEN** the connection returns while the phone plays stored tracks with the screen off
- **THEN** the music plays on without a gap, and queue and history on the server follow without the user opening the app

#### Scenario: Return after days
- **WHEN** the phone had no contact to the server for more than 24 hours, plays a stored album, and the connection returns
- **THEN** the music plays on, and the queue and the plays reach the server once the user opens the app

### Requirement: Plays and favorites without a connection
Plays and changes of favorites SHALL be kept without a connection and SHALL be added after it returns, with the time at which they happened and each exactly once. If a favorite was changed on another device later, the later change SHALL win.

#### Scenario: Listening on a train
- **WHEN** a user plays ten tracks without a connection and the connection returns
- **THEN** the history has ten plays with the times they were played

#### Scenario: Answer lost
- **WHEN** the server has added the plays but its answer does not arrive, and the app sends them again
- **THEN** each play is in the history once

#### Scenario: Play counted before the loss
- **WHEN** the server has counted the play of a track and the connection breaks before the app learns it
- **THEN** the play is in the history once

#### Scenario: Track played across the return
- **WHEN** a track is played half without a connection and half with it
- **THEN** it counts as one play

#### Scenario: Favorite visible at once
- **WHEN** a user marks an offline album as favorite without a connection
- **THEN** the app shows it as favorite at once, also after a restart

#### Scenario: Favorite changed elsewhere
- **WHEN** a user marks an album as favorite without a connection and removes that favorite later on the phone
- **THEN** the album is not a favorite after the connection returns

#### Scenario: Two computers without a connection
- **WHEN** a user removes a favorite on the first computer at 10:00 and sets it on the second at 12:00, both without a connection, and the first one connects last
- **THEN** the favorite is set

#### Scenario: Back after two weeks
- **WHEN** a favorite was changed on the phone after a change on a computer that connects again only two weeks later
- **THEN** the change on the phone stays

#### Scenario: Wrong clock
- **WHEN** the clock of the computer is two hours ahead
- **THEN** the plays are stored with the correct time and none lies in the future

#### Scenario: Other account signs in first
- **WHEN** another account signs in before the plays were sent
- **THEN** they are added to the account that made them once it signs in again

#### Scenario: Gap while streaming on the phone
- **WHEN** the connection is lost on the phone, an account with offline content plays the rest of a streamed track, and the connection returns later
- **THEN** the play is in the history once, with the time at which it was played

#### Scenario: App ended by the system
- **WHEN** the system ends the Android app while plays were not sent
- **THEN** they are added after the next start with a connection

### Requirement: Search in offline content
Without a connection the app SHALL find offline albums, playlists and tracks by the beginnings of words in title, artist and album, ignoring case, accents and umlaut spelling, and SHALL say that only offline content is searched.

#### Scenario: Searching on a train
- **WHEN** a user without a connection types "Mueller" and has an offline album by "Müller"
- **THEN** the album and its tracks are found, with the hint that only offline content is searched

### Requirement: Overview of offline content
The settings of the app SHALL show the space offline content uses and what is still free, and SHALL let the user remove all of their offline content, and that of other accounts of the device after a confirmation. Ending the own marks needs the connection to the server.

#### Scenario: Remove everything
- **WHEN** a user removes all of their offline content
- **THEN** their marks on this device end and the files nobody else needs are deleted

#### Scenario: Content of an account nobody uses any more
- **WHEN** a user confirms removing the offline content of the other accounts
- **THEN** the space is free again
- **AND** these accounts have their marks downloaded again when they sign in on this device

### Requirement: Metered connections
On phones and tablets offline content SHALL be downloaded only over connections that the system does not call metered, unless the user switches this off for the device. While a download waits for such a connection, the app SHALL say so.

#### Scenario: Marked on the way
- **WHEN** a user marks an album while the phone uses mobile data
- **THEN** nothing is downloaded, and the album says that it waits for Wi-Fi

#### Scenario: Wi-Fi left during a download
- **WHEN** the phone changes from Wi-Fi to mobile data in the middle of a file
- **THEN** the download stops and goes on with the missing part when Wi-Fi is back

#### Scenario: Mobile data allowed
- **WHEN** the user switches "Only over Wi-Fi" off
- **THEN** waiting downloads start over mobile data

#### Scenario: Hotspot
- **WHEN** the phone is connected to a Wi-Fi that the system calls metered
- **THEN** this counts as a metered connection

### Requirement: Access of the downloads
The Android app's downloads SHALL use an access of their own, which SHALL be bound to user and device, SHALL be good only for preparing and fetching files of offline content, SHALL be renewed by every use and SHALL expire after 24 hours without one. It SHALL end with the sign-in of the device.

#### Scenario: Nothing but downloads
- **WHEN** someone uses the access of the downloads for any other request, or the player's access for a download
- **THEN** the server rejects it

#### Scenario: Signed out during a download
- **WHEN** the device is signed out while files are downloaded
- **THEN** no further file is prepared for it

#### Scenario: Wi-Fi only after days
- **WHEN** a download has waited for Wi-Fi for more than 24 hours
- **THEN** it goes on once the user has opened the app
