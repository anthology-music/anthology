## MODIFIED Requirements

### Requirement: Authentication and devices
The system SHALL authenticate users with username and password (Argon2 hashes) or with a one-time code of a signed-in device, register each device on first sign-in, and let users list and sign out their devices. A client that learns that its sign-in has ended SHALL show the sign-in page at once.

#### Scenario: Sign out a lost phone
- **WHEN** a user signs out a device in "My devices"
- **THEN** that device's refresh token becomes invalid

#### Scenario: Device signed out while it is in use
- **WHEN** a device shows a page, is connected to the server, and is signed out on another device
- **THEN** it shows the sign-in page without the user doing anything
- **AND** after signing in there, the user is back on the same page
