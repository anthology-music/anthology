# Spec Delta

## Purpose

Offer Anthology as an installed app that connects to the user's own server, keeps the sign-in safe and behaves like a program of the operating system.

## ADDED Requirements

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

## MODIFIED Requirements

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
