# client-apps Specification

## Purpose
Offer Anthology as an installed app that connects to the user's own server, keeps the sign-in safe and behaves like a program of the operating system.

## Requirements

### Requirement: Desktop app
The system SHALL offer a desktop app for Linux, Windows and macOS with the same interface as the web client. The interface SHALL be part of the app and SHALL start without a connection to a server.

#### Scenario: Start without a network
- **WHEN** a user without offline content starts the app while the server cannot be reached
- **THEN** the app opens and says that the server is not reachable
- **AND** it offers to try again and to change the server, and keeps the stored sign-in

### Requirement: Choosing the server
The app SHALL ask for the address of the server before the first sign-in, SHALL check that an Anthology server answers there, and SHALL accept addresses with and without scheme and port. Without a scheme it SHALL prefer an encrypted connection.

#### Scenario: Address without scheme
- **WHEN** a user enters "music.example.org" and the server answers over HTTPS
- **THEN** the app uses the HTTPS address and shows the sign-in

#### Scenario: Server in the home network
- **WHEN** a user enters "192.168.1.10:8400" and the server answers over HTTP only
- **THEN** the app says that the connection is not encrypted and uses it after the user confirms

#### Scenario: Not an Anthology server
- **WHEN** a different web server answers at the address
- **THEN** the app says that no Anthology server was found there and stores nothing

#### Scenario: Server too old for the app
- **WHEN** an Anthology server answers that does not accept requests from the app
- **THEN** the app says that the server has to be updated

#### Scenario: Signed out
- **WHEN** a user of the app is not signed in
- **THEN** the sign-in page names the server and offers to change it

#### Scenario: Server settings over HTTP
- **WHEN** a user of a server without encryption opens the server settings
- **THEN** they show that the connection is not encrypted

### Requirement: Encrypted connection
The app SHALL support HTTPS for everything it exchanges with the server: requests, the live connection, audio, images and downloads. It SHALL trust the certificates the operating system trusts, SHALL NOT offer to ignore certificate errors, and SHALL never change from an HTTPS address to HTTP by itself.

#### Scenario: Server over HTTPS
- **WHEN** the app is connected to a server over HTTPS
- **THEN** requests, the live connection, audio, images and downloads all use the encrypted connection

#### Scenario: Certificate not trusted
- **WHEN** a server answers over HTTPS with a certificate the computer does not trust
- **THEN** the app names the certificate as the reason and does not connect, over HTTP neither

### Requirement: Changing the server
The app SHALL be connected to one server at a time. Changing it SHALL sign the device out at the previous server if it can be reached, and SHALL remove the sign-in, all cached data and all offline content of the previous server from the computer. If there is offline content, or a play or a change of a favorite that was not sent yet, the app SHALL say so and ask before.

#### Scenario: Moving to another server
- **WHEN** a signed-in user changes the server
- **THEN** the app shows the sign-in of the new server
- **AND** no lists, images or audio of the previous server are shown or kept

#### Scenario: Offline content would be lost
- **WHEN** a user with offline content changes the server
- **THEN** the app names what will be removed and changes the server only after the user confirms

#### Scenario: Unsent plays and favorites would be lost
- **WHEN** a user changes the server while plays or changes of favorites were not sent yet
- **THEN** the app names how many of each are lost and changes the server only after the user confirms

#### Scenario: Previous server not reachable
- **WHEN** a user changes the server while the previous one cannot be reached
- **THEN** the change succeeds and the stored sign-in of the previous server is removed

#### Scenario: New server does not answer
- **WHEN** the new address cannot be used
- **THEN** the app stays connected and signed in to the previous server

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

### Requirement: One running app
Only one instance of the desktop app SHALL run per user of the computer; starting it again SHALL show the window of the running one.

#### Scenario: Second start
- **WHEN** a user starts the app while it is running with a hidden window
- **THEN** the window of the running app is shown and no second one starts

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

### Requirement: Links in the app
The app SHALL open web addresses in the browser of the system and SHALL never show foreign pages in its own window.

#### Scenario: Page of a publisher
- **WHEN** a user follows a link to a publisher's page
- **THEN** the page opens in the browser and the app keeps its view

### Requirement: Saving files
The app SHALL ask where to save a download, SHALL show whether it succeeded, and SHALL leave no incomplete file under the chosen name.

#### Scenario: Album as zip
- **WHEN** a user downloads an album in the app and chooses a folder
- **THEN** the file is saved there under the suggested or changed name

#### Scenario: Dialog cancelled
- **WHEN** a user cancels the dialog
- **THEN** nothing is saved and no failure is reported

#### Scenario: Connection lost during a download
- **WHEN** the connection breaks while a file is being saved
- **THEN** the app reports the failure and no incomplete file remains

### Requirement: Versions of app and server
The app SHALL compare its version with the server's. If the app is older, it SHALL offer the update, or link to the releases if the server runs no release. If it is newer and the two do not belong together (a different minor version before 1.0.0, a different major version from 1.0.0 on), it SHALL say that the server is older. There SHALL be at most one notice.

#### Scenario: Server updated
- **WHEN** an app of version 0.2 connects to a server of version 0.3
- **THEN** one notice says that the app is older and offers the update
- **AND** the app stays usable as long as the server accepts its protocol

#### Scenario: App newer than the server
- **WHEN** an app of version 0.3 connects to a server of version 0.2
- **THEN** the notice says that the server is older, also if the server refuses the protocol, and offers no update

### Requirement: Packages of the desktop app
Every release SHALL offer packages of the desktop app with their checksums and a signed list of them: for Linux as `.deb` and `.rpm`, for Windows as an installer that needs no administrator, and for macOS for Intel and Apple processors. The packages SHALL contain no GPL-licensed code, and the app SHALL show the licenses of its components.

#### Scenario: Release with packages
- **WHEN** a version is released
- **THEN** its release page offers the packages of the three systems, a file with their checksums and the signed list

#### Scenario: Licenses in the app
- **WHEN** a user opens the third-party licenses in the app
- **THEN** the components of the app are listed next to those of the server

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

### Requirement: Source of the packages
The server SHALL fetch a package only when a user asks for it, SHALL reveal nothing but the requested version when doing so, and SHALL keep it for later requests. Operators SHALL be able to switch fetching off and to provide the files themselves.

#### Scenario: First request
- **WHEN** a user asks for a package the server does not have yet
- **THEN** the server fetches it in the background with visible progress and then offers the download

#### Scenario: Server without internet access
- **WHEN** an operator has put the files of the release into the folder for packages
- **THEN** they are offered without contacting another server

#### Scenario: Source not reachable
- **WHEN** a package cannot be fetched
- **THEN** the page names the reason and links to the releases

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

### Requirement: Certificate of the operator
Operators with their own certificate authority SHALL be able to offer its certificate for download. The server SHALL refuse to start if the configured file contains a private key, several certificates or none of an authority. The page SHALL show its fingerprint and SHALL tell the user to compare it with the operator over another way.

#### Scenario: Own authority
- **WHEN** the operator has configured the certificate of their authority
- **THEN** signed-in users can download it and see its fingerprint with the advice to compare it

#### Scenario: File with a private key
- **WHEN** the configured file contains a private key
- **THEN** the server refuses to start and names the reason

### Requirement: Android app
The system SHALL offer an app for phones and tablets with Android 8.0 or newer with the same interface as the web client. The interface SHALL be part of the app and SHALL start without a connection to a server. The app SHALL work on devices without Google's services.

#### Scenario: Start on a phone without a network
- **WHEN** a signed-in user without offline content starts the app while the server cannot be reached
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
- **THEN** neither the sign-in nor offline content is part of it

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
