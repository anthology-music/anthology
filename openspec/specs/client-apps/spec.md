# client-apps Specification

## Purpose
Offer Anthology as an installed app that connects to the user's own server, keeps the sign-in safe and behaves like a program of the operating system.

## Requirements

### Requirement: Desktop app
The system SHALL offer a desktop app for Linux, Windows and macOS with the same interface as the web client. The interface SHALL be part of the app and SHALL start without a connection to a server.

#### Scenario: Start without a network
- **WHEN** a user starts the app while the server cannot be reached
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
The app SHALL be connected to one server at a time. Changing it SHALL sign the device out at the previous server if it can be reached, and SHALL remove the sign-in and all cached data of the previous server from the computer.

#### Scenario: Moving to another server
- **WHEN** a signed-in user changes the server
- **THEN** the app shows the sign-in of the new server
- **AND** no lists, images or audio of the previous server are shown or kept

#### Scenario: Previous server not reachable
- **WHEN** a user changes the server while the previous one cannot be reached
- **THEN** the change succeeds and the stored sign-in of the previous server is removed

#### Scenario: New server does not answer
- **WHEN** the new address cannot be used
- **THEN** the app stays connected and signed in to the previous server

### Requirement: Safe storage of the sign-in
The app SHALL keep the sign-in only in the credential store of the operating system. If none is available, it SHALL keep the sign-in in memory only and SHALL tell the user.

#### Scenario: Restart
- **WHEN** a signed-in user quits the app and starts it again
- **THEN** the user is still signed in

#### Scenario: No credential store
- **WHEN** a user signs in on a computer without a credential store
- **THEN** the app says that the sign-in ends when the app is closed
- **AND** the sign-in is not written to a file

#### Scenario: Credential store fails later
- **WHEN** the credential store refuses to store a renewed sign-in
- **THEN** the user stays signed in and is told that the sign-in ends when the app is closed
- **AND** the outdated sign-in is not used again

### Requirement: One running app
Only one instance of the app SHALL run per user of the computer; starting it again SHALL show the window of the running one.

#### Scenario: Second start
- **WHEN** a user starts the app while it is running with a hidden window
- **THEN** the window of the running app is shown and no second one starts

### Requirement: Playback with a closed window
Closing the window while music plays on this computer SHALL hide the window and keep the music playing; otherwise closing SHALL quit the app. A tray icon SHALL offer showing the window, play or pause, next and quitting.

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
The app SHALL compare its version with the server's and SHALL tell the user which side is older if they do not belong together: a different minor version before 1.0.0, a different major version from 1.0.0 on.

#### Scenario: Server updated
- **WHEN** an app of version 0.2 connects to a server of version 0.3
- **THEN** a notice says that the app is older and links to the releases
- **AND** the app stays usable as long as the server accepts its protocol

#### Scenario: App newer than the server
- **WHEN** an app of version 0.3 connects to a server of version 0.2
- **THEN** the notice says that the server is older, also if the server refuses the protocol

### Requirement: Packages of the desktop app
Every release SHALL offer packages of the desktop app with their checksums: for Linux as `.deb` and `.rpm`, for Windows as an installer that needs no administrator, and for macOS for Intel and Apple processors. The packages SHALL contain no GPL-licensed code, and the app SHALL show the licenses of its components.

#### Scenario: Release with packages
- **WHEN** a version is released
- **THEN** its release page offers the packages of the three systems and a file with their checksums

#### Scenario: Licenses in the app
- **WHEN** a user opens the third-party licenses in the app
- **THEN** the components of the app are listed next to those of the server
