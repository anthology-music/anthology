# Spec Delta

## Purpose

Offer Anthology as an installed app that connects to the user's own server, keeps the sign-in safe and behaves like a program of the operating system.

## ADDED Requirements

### Requirement: Getting the apps from the server
The web client SHALL offer every signed-in user the packages of the apps in the server's own version, SHALL put the package of the user's system first, and SHALL link to the project's releases as a second way.

#### Scenario: Windows computer
- **WHEN** a signed-in user opens "Apps" in a browser on Windows
- **THEN** the Windows installer of the server's version is offered first

#### Scenario: Not signed in
- **WHEN** someone without a sign-in asks the server for a package
- **THEN** the request is rejected

#### Scenario: Build without packages
- **WHEN** the server runs a build that is not a release
- **THEN** the page says that there are no packages for it and links to the releases

### Requirement: Source of the packages
The server SHALL fetch a package only when a user asks for it, SHALL send nothing about the installation when doing so, and SHALL keep it for later requests. Operators SHALL be able to switch fetching off and to provide the files themselves.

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
Every package SHALL be signed by the project. The server SHALL offer, and the app SHALL install, only files with a valid signature of the project for the expected version.

#### Scenario: Changed file
- **WHEN** a fetched or provided file does not match the signed list
- **THEN** the server does not offer it and says that the check failed

#### Scenario: Update that is not signed by the project
- **WHEN** a server offers an update with a wrong signature
- **THEN** the app does not install it and stays as it is

### Requirement: Connecting the app from the browser
The web client SHALL offer to connect an installed app by a link that carries the server's address and a one-time code. The app SHALL show the server and SHALL ask for confirmation before it contacts it.

#### Scenario: New app
- **WHEN** a signed-in user chooses "Connect app" and confirms in the app
- **THEN** the app is connected and signed in as this user without address or password being typed

#### Scenario: Link of a foreign website
- **WHEN** another website opens such a link and the user declines
- **THEN** the app has contacted no server and keeps its connection and sign-in

#### Scenario: App connected to another server
- **WHEN** the app belongs to another server
- **THEN** the confirmation names both servers, and after it the app changes the server

### Requirement: Updating the app from the server
The app SHALL offer the server's version when it is older than the server, SHALL install it only after the user agrees, and SHALL never install an older version. Where it cannot install the update itself, it SHALL offer the package for download.

#### Scenario: Server was updated
- **WHEN** an older app on Windows or macOS connects over HTTPS and the user agrees to the update
- **THEN** the app installs the server's version, restarts and the user is still signed in

#### Scenario: Update postponed
- **WHEN** the user chooses "Later"
- **THEN** nothing is installed and the app stays usable

#### Scenario: Linux or unencrypted connection
- **WHEN** an older app runs on Linux or is connected without encryption
- **THEN** it offers the new package for download and installs nothing itself

#### Scenario: App newer than the server
- **WHEN** the app is newer than the server
- **THEN** no update is offered

### Requirement: Certificate of the operator
Operators with their own certificate authority SHALL be able to offer its certificate for download. The page SHALL show its fingerprint and SHALL tell the user to compare it with the operator over another way.

#### Scenario: Own authority
- **WHEN** the operator has configured the certificate of their authority
- **THEN** signed-in users can download it and see its fingerprint with the advice to compare it

#### Scenario: File with a private key
- **WHEN** the configured file contains a private key
- **THEN** the server refuses to start and names the reason
