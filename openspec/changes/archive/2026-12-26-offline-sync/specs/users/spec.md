# Spec Delta

## MODIFIED Requirements

### Requirement: Settings per user and device
The system SHALL store streaming bitrate, offline bitrate, maximum video resolution, offline limit, default output, Wi-Fi-only sync and view preferences per combination of user and device.

#### Scenario: Same user, two devices
- **WHEN** a user sets "Original" on the PC and 128 kbit/s on the phone
- **THEN** each device uses its own setting

#### Scenario: Offline bitrate
- **WHEN** a user sets the offline bitrate of a device to 256 kbit/s
- **THEN** its streaming bitrate stays as it was

### Requirement: Server not reachable
If the server cannot be reached when a client starts, the client SHALL say so, SHALL offer to try again and SHALL keep the stored sign-in; an installed app with offline content of this user SHALL show that content instead (see offline). An answer that arrives after signing out SHALL NOT sign the user in again.

#### Scenario: Server restarts
- **WHEN** a signed-in user opens the client while the server is restarting, and tries again afterwards
- **THEN** the user is signed in without entering the password

#### Scenario: Signing out during a renewal
- **WHEN** a user signs out while the client is renewing the sign-in
- **THEN** the user stays signed out, also after a restart
