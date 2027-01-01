## MODIFIED Requirements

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
