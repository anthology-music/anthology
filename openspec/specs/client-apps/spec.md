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
Updates and the list of all packages with their checksums SHALL be signed by the project. The server SHALL offer, and the app SHALL install, only files that this signature covers for the expected version.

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
When the app is older than the server, it SHALL offer the server's version, SHALL install it only after the user agrees, and SHALL never install an older version. On Linux and over an unencrypted connection it SHALL offer the package for download instead. An app on macOS outside the applications folder SHALL ask the user to move it there first.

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

#### Scenario: Linux or unencrypted connection
- **WHEN** an older app runs on Linux or is connected without encryption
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
