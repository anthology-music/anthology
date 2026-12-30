## ADDED Requirements

### Requirement: Android app
The system SHALL offer an app for phones and tablets with Android 8.0 or newer with the same interface as the web client. The interface SHALL be part of the app and SHALL start without a connection to a server. The app SHALL work on devices without Google's services.

#### Scenario: Start on a phone without a network
- **WHEN** a signed-in user starts the app while the server cannot be reached
- **THEN** the app opens, says that the server is not reachable and keeps the stored sign-in

#### Scenario: Own authority on Android
- **WHEN** a user has installed the certificate of the operator's authority on the device and enters the server's HTTPS address
- **THEN** the app connects over HTTPS

#### Scenario: Web view too old
- **WHEN** the system's web view is too old for the interface
- **THEN** the app says so and names what to update

#### Scenario: Back
- **WHEN** a user presses Back while a dialog is open
- **THEN** the dialog closes and the page stays
- **AND** at the first page Back leaves the app, and music that plays goes on

#### Scenario: Backup of the device
- **WHEN** the system backs up the device or moves its data to a new one
- **THEN** the sign-in is not part of it

### Requirement: Access to the local network
Where the system requires a permission to reach devices in the local network, the app SHALL ask for it only when the server lies there, SHALL say why before the system asks, and SHALL name a missing permission as the reason when the server cannot be reached.

#### Scenario: Server at home
- **WHEN** a user enters the address of a server in the local network on a device that requires the permission
- **THEN** the app explains why it is needed, the system asks, and after the user agrees the app connects

#### Scenario: Server on the internet
- **WHEN** a user enters the address of a server outside the local network
- **THEN** the app does not ask for the permission

#### Scenario: Permission refused
- **WHEN** the user refuses the permission or withdraws it later
- **THEN** the app names it as the reason and offers to open the system's settings

#### Scenario: Coming home
- **WHEN** a user who allowed nothing yet returns to the network in which the server's name leads to a local address
- **THEN** the app explains the permission instead of only showing that it reconnects

### Requirement: Playback in the background
On Android, music that plays on the device SHALL go on when the screen is off or another app is used, through the whole queue, also while the system does not let the interface run. The system's media controls, the lock screen and the buttons of headphones SHALL show and control it.

#### Scenario: Screen off
- **WHEN** a user starts an album and switches the screen off
- **THEN** all following tracks play, the server's queue follows and the plays are counted

#### Scenario: Longer than an address is valid
- **WHEN** music plays with the screen off for longer than the signed addresses are valid
- **THEN** the following tracks play without the user doing anything

#### Scenario: Next and previous with the screen off
- **WHEN** the system has stopped the interface and the user presses next or previous on the headphones
- **THEN** that entry plays and the server's queue follows

#### Scenario: Track that cannot be played with the screen off
- **WHEN** the next track cannot be delivered while the interface does not run
- **THEN** the one after it plays

#### Scenario: Track removed with the screen off
- **WHEN** the next track is removed from the library more than a minute before the current one ends, while the interface does not run
- **THEN** it is not played and the queue goes on after it

#### Scenario: Lock screen
- **WHEN** a track plays and the device is locked
- **THEN** the lock screen shows title, artist and cover and offers pause, next and previous

#### Scenario: Call
- **WHEN** a call comes in while music plays
- **THEN** the music pauses and goes on after the call

#### Scenario: Headphones unplugged
- **WHEN** the headphones are unplugged or disconnected while music plays
- **THEN** the music pauses and does not go on over the loudspeaker by itself

#### Scenario: App swiped away
- **WHEN** a user removes the app from the recent apps while music plays
- **THEN** the music stops, and the next start offers to go on where it was

#### Scenario: Interface ended by the system
- **WHEN** the system ends the interface in the background to free memory while music plays
- **THEN** the music goes on, and the interface shows the right track when the user returns

#### Scenario: Return after a long time
- **WHEN** the app was in the background without music for hours and the user opens it again
- **THEN** the user is still signed in and the lists are brought up to date

#### Scenario: Zone controlled from the phone
- **WHEN** the phone controls a speaker zone
- **THEN** the phone plays nothing itself and the zone plays on when the app is left

### Requirement: Package of the Android app
Every release SHALL offer an `.apk` that is signed with the project's Android key and covered by the signed list of packages. It SHALL contain no GPL-licensed code, and the app SHALL show the licenses of its components.

#### Scenario: Release with the Android package
- **WHEN** a version is released
- **THEN** its release page offers the `.apk`, and the checksums and the signed list name it

#### Scenario: Wrong key
- **WHEN** a release would sign the `.apk` with another key than the project's
- **THEN** the release stops

## MODIFIED Requirements

### Requirement: Getting the apps from the server
The web client SHALL offer every signed-in user the packages of the apps in the server's own version, SHALL put the package of the user's system first, and SHALL link to the project's releases as a second way.

#### Scenario: Windows computer
- **WHEN** a signed-in user opens "Apps" in a browser on Windows
- **THEN** the Windows installer of the server's version is offered first

#### Scenario: Android phone
- **WHEN** a signed-in user opens "Apps" in a browser on Android
- **THEN** the `.apk` of the server's version is offered first

#### Scenario: iPhone or iPad
- **WHEN** a signed-in user opens "Apps" on an iPhone or iPad
- **THEN** the page says that there is no app for it and that Anthology runs in its browser

#### Scenario: Unknown system
- **WHEN** the system of the browser is not recognised
- **THEN** all packages are offered without a preferred one

#### Scenario: Not signed in
- **WHEN** someone without a sign-in asks the server for a package
- **THEN** the request is rejected

#### Scenario: Build without packages
- **WHEN** the server runs a build that is not a release
- **THEN** the page says that there are no packages for it and links to the releases

### Requirement: Connecting the app from the browser
The web client SHALL offer to connect an installed app by a link that carries the server's address and a one-time code. The app SHALL show the full address of the server and SHALL ask for confirmation before it contacts it. The previous connection SHALL stay until the new sign-in has succeeded.

#### Scenario: New app
- **WHEN** a signed-in user chooses "Connect app" and confirms in the app
- **THEN** the app is connected and signed in as this user without address or password being typed

#### Scenario: App on the same phone
- **WHEN** a signed-in user chooses "Connect app" in a browser on Android
- **THEN** Anthology's app and no other app receives the link

#### Scenario: Link of a foreign website
- **WHEN** another website opens such a link and the user declines
- **THEN** the app has contacted no server and keeps its connection and sign-in

#### Scenario: App connected to another server
- **WHEN** the app belongs to another server
- **THEN** the confirmation names both servers, and after it the app changes the server

#### Scenario: Code expired
- **WHEN** the user confirms but the code is no longer valid
- **THEN** the app says so and keeps its previous connection and sign-in

#### Scenario: Server redirects elsewhere
- **WHEN** the confirmed server redirects to another address
- **THEN** the app asks again with the new address before it sends the code

### Requirement: Updating the app from the server
When the app is older than the server, it SHALL offer the server's version, SHALL install it only after the user agrees, and SHALL never install an older version. The desktop app SHALL offer the package for download instead on Linux and over an unencrypted connection. On Android the system SHALL ask the user before it installs, and a missing permission to install apps SHALL be explained. An app on macOS outside the applications folder SHALL ask the user to move it there first.

#### Scenario: Server was updated
- **WHEN** an older app on Windows or macOS connects over HTTPS and the user agrees to the update
- **THEN** the app installs the server's version, restarts and the user is still signed in
- **AND** on macOS the app has said before that the system will ask for access to the stored sign-in

#### Scenario: Access to the sign-in refused after an update
- **WHEN** the user refuses the system's question for the stored sign-in after an update on macOS
- **THEN** the app asks for a new sign-in to the same server and stays usable

#### Scenario: App too old for the server's protocol
- **WHEN** the server refuses the protocol of an older app
- **THEN** the update is still offered and can be installed

#### Scenario: Update postponed
- **WHEN** the user chooses "Later"
- **THEN** nothing is installed and the app stays usable

#### Scenario: Update on Android
- **WHEN** an older app on Android is connected and the user agrees to the update and to the system's question
- **THEN** the server's version is installed and the user is still signed in

#### Scenario: Not allowed to install apps
- **WHEN** the user agrees to an update on Android and the app may not install apps
- **THEN** the app explains the permission, opens the system's setting and stays usable

#### Scenario: Foreign or older package on Android
- **WHEN** a server delivers an `.apk` that has another key, another package name, another version than announced or an older one
- **THEN** the app installs nothing and says that the check failed

#### Scenario: Linux or unencrypted connection
- **WHEN** an older desktop app runs on Linux or is connected without encryption
- **THEN** it offers the new package for download and installs nothing itself

#### Scenario: App outside the applications folder
- **WHEN** an older app on macOS was started from the disk image or the download folder
- **THEN** it asks the user to move it to the applications first and installs nothing

#### Scenario: Package not available
- **WHEN** the user agrees to an update that the server cannot provide
- **THEN** the app names the reason and stays usable

### Requirement: Playback with a closed window
In the desktop app, closing the window while music plays on this computer SHALL hide the window and keep the music playing; otherwise closing SHALL quit the app. A tray icon SHALL offer showing the window, play or pause, next and quitting.

#### Scenario: Closing during playback
- **WHEN** a user closes the window while a track plays on this computer
- **THEN** the track plays on and the following entries of the queue are played

#### Scenario: Closing without playback
- **WHEN** a user closes the window while nothing plays, or while only a zone plays
- **THEN** the app quits and the zone plays on

#### Scenario: Playback ends while the window is hidden
- **WHEN** the queue ends or the user pauses while the window is hidden
- **THEN** the app keeps running and can be shown again

#### Scenario: Quitting from the tray
- **WHEN** a user chooses "Quit" in the tray menu during playback
- **THEN** playback stops, the position is stored and the app ends

### Requirement: One running app
Only one instance of the desktop app SHALL run per user of the computer; starting it again SHALL show the window of the running one.

#### Scenario: Second start
- **WHEN** a user starts the app while it is running with a hidden window
- **THEN** the window of the running app is shown and no second one starts

### Requirement: Safe storage of the sign-in
The app SHALL keep the sign-in only in the credential store of the operating system, or, on Android, encrypted with a key that never leaves that store. If none is available, it SHALL keep the sign-in in memory only and SHALL tell the user.

#### Scenario: Restart
- **WHEN** a signed-in user quits the app and starts it again
- **THEN** the user is still signed in

#### Scenario: No credential store
- **WHEN** a user signs in on a computer without a credential store
- **THEN** the app says that the sign-in ends when the app is closed
- **AND** the sign-in is not written to a file

#### Scenario: Key of the store is gone
- **WHEN** Android has dropped the key with which the sign-in was encrypted
- **THEN** the app asks for a new sign-in to the same server

#### Scenario: Credential store fails later
- **WHEN** the credential store refuses to store a renewed sign-in
- **THEN** the user stays signed in and is told that the sign-in ends when the app is closed
- **AND** the outdated sign-in is not used again

### Requirement: Signed packages
Updates and the list of all packages with their checksums SHALL be signed by the project. The server SHALL offer only files that this signature covers for the expected version. The app SHALL install only files of the expected version that this signature covers or, on Android, that carry the project's Android signature.

#### Scenario: Changed file
- **WHEN** a fetched or provided file does not match the signed list
- **THEN** the server does not offer it and says that the check failed

#### Scenario: Update that is not signed by the project
- **WHEN** a server offers an update with a wrong signature
- **THEN** the app does not install it and stays as it is

#### Scenario: Older package under a newer version number
- **WHEN** a server announces a new version but delivers an older package that the project signed
- **THEN** the app does not install it and stays as it is
