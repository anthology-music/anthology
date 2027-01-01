# users Specification

## Purpose
Support several users on shared and personal devices: the music is shared by all, settings and personal data belong to each user and device.

## Requirements

### Requirement: Shared library
All users SHALL see the same library, works, jobs and videos.

#### Scenario: Music added by another user
- **WHEN** one user imports an album
- **THEN** all users see the album

### Requirement: Settings per user and device
The system SHALL store streaming bitrate, offline bitrate, maximum video resolution, offline limit, default output, Wi-Fi-only sync, the preference for stored music and view preferences per combination of user and device.

#### Scenario: Same user, two devices
- **WHEN** a user sets "Original" on the PC and 128 kbit/s on the phone
- **THEN** each device uses its own setting

#### Scenario: Offline bitrate
- **WHEN** a user sets the offline bitrate of a device to 256 kbit/s
- **THEN** its streaming bitrate stays as it was

#### Scenario: Stored music or best quality
- **WHEN** a user switches "Prefer stored music" off on the PC
- **THEN** the phone goes on preferring its stored copies

### Requirement: Personal data
Favorites, playlists and play history SHALL belong to a single user; playlists MAY be shared explicitly.

#### Scenario: Favorites are private
- **WHEN** a user marks a track as favorite
- **THEN** other users do not see this favorite

### Requirement: Roles
The system SHALL support the roles Admin (everything, including users, sources, publishers, server settings), Editor (acquire, edit tags, works and files) and Listener (listen and personal settings).

#### Scenario: Listener edits tags
- **WHEN** a listener tries to change a tag
- **THEN** the action is rejected

### Requirement: Authentication and devices
The system SHALL authenticate users with username and password (Argon2 hashes) or with a one-time code of a signed-in device, register each device on first sign-in, and let users list and sign out their devices. A client that learns that its sign-in has ended SHALL show the sign-in page at once.

#### Scenario: Sign out a lost phone
- **WHEN** a user signs out a device in "My devices"
- **THEN** that device's refresh token becomes invalid

#### Scenario: Device signed out while it is in use
- **WHEN** a device shows a page, is connected to the server, and is signed out on another device
- **THEN** it shows the sign-in page without the user doing anything
- **AND** after signing in there, the user is back on the same page

### Requirement: Audit log
Every change to shared data SHALL be recorded with user and timestamp.

#### Scenario: Who changed the tags
- **WHEN** an admin looks at the history of a track
- **THEN** each change shows the user and time

### Requirement: One account per device at a time
A device SHALL have at most one signed-in account at a time; signing in with another account SHALL sign out the previous one on that device, while each account's offline content stays separated and is shown again when that account signs in.

#### Scenario: Family tablet
- **WHEN** a second person signs in on the family tablet with their own account
- **THEN** the previous account is signed out on the tablet
- **AND** the tablet shows the second person's settings, favorites and offline titles

#### Scenario: Back to the first account
- **WHEN** the first person signs in again on the same tablet
- **THEN** their offline titles are available again without downloading them a second time

### Requirement: Initial setup
While no account exists, the system SHALL offer an initial setup that creates the first account with the role Admin and signs it in on the current device; once an account exists, the setup SHALL be rejected.

#### Scenario: First start
- **WHEN** a user opens a fresh installation without accounts
- **THEN** the setup asks for user name, display name and password
- **AND** the created account is an admin and is signed in

#### Scenario: Setup after the first account
- **WHEN** someone calls the setup after an account exists
- **THEN** the request is rejected and no account is created

### Requirement: Account administration
Admins SHALL be able to create accounts with a role, change roles and display names, deactivate and reactivate accounts, and reset passwords; every such change SHALL be recorded in the audit log.

#### Scenario: Forgotten password
- **WHEN** an admin resets the password of a user
- **THEN** the user can sign in with the new password
- **AND** all devices of that user are signed out

#### Scenario: Listener manages accounts
- **WHEN** a listener or editor tries to create an account
- **THEN** the request is rejected

### Requirement: Last admin protection
The system SHALL NOT allow demoting or deactivating the last active admin.

#### Scenario: Only one admin
- **WHEN** the only active admin tries to change their own role to Editor
- **THEN** the change is rejected with an explanation

### Requirement: Refresh token rotation
Every use of a refresh token SHALL replace it with a new one. As long as neither the new one nor an access token issued with it was used, the answer may have been lost: the replaced one SHALL be accepted again and answered with a further new one, and the unused refresh token SHALL become invalid. Any other use of a replaced refresh token SHALL sign out that device for that user. A client SHALL use a renewed sign-in only after storing it, unless its storage does not answer within a few seconds.

#### Scenario: Stolen refresh token
- **WHEN** a refresh token is presented again after its replacement, or an access token issued with it, was used
- **THEN** the request is rejected and the device is signed out for that user

#### Scenario: Answer lost
- **WHEN** a device renews its sign-in, never receives the answer, and renews again with the token it still has, also several times and hours later
- **THEN** it gets a new sign-in and stays signed in

#### Scenario: App ends while the new sign-in is being stored
- **WHEN** an app receives a renewed sign-in and ends before it has stored it
- **THEN** it is still signed in at its next start

#### Scenario: Stolen token used before the answer
- **WHEN** a replaced refresh token is accepted again because its replacement was not used yet, and that replacement is presented afterwards
- **THEN** the request is rejected and the device is signed out for that user

### Requirement: Deactivated accounts
Requests of a deactivated account or a signed-out device SHALL be rejected immediately, even if their access token has not expired yet.

#### Scenario: Account deactivated during use
- **WHEN** an admin deactivates a user whose access token is still valid
- **THEN** the user's next request is rejected

### Requirement: Origins of the apps
The server SHALL let web content of other origins read its answers only for the fixed origins of the Anthology apps, and SHALL NOT rely on credentials that a browser adds by itself (cookies).

#### Scenario: Desktop app
- **WHEN** the desktop app sends a sign-in or a request with an access token
- **THEN** the server answers and allows the app's origin to read the answer

#### Scenario: Android app
- **WHEN** the Android app sends a sign-in or a request with an access token
- **THEN** the server answers and allows the app's origin to read the answer

#### Scenario: Foreign website
- **WHEN** a page of another website sends a request to the server
- **THEN** the answer does not allow that page to read it

### Requirement: Server not reachable
If the server cannot be reached when a client starts, the client SHALL say so, SHALL offer to try again and SHALL keep the stored sign-in; an installed app with offline content of this user SHALL show that content instead (see offline). An answer that arrives after signing out SHALL NOT sign the user in again.

#### Scenario: Server restarts
- **WHEN** a signed-in user opens the client while the server is restarting, and tries again afterwards
- **THEN** the user is signed in without entering the password

#### Scenario: Signing out during a renewal
- **WHEN** a user signs out while the client is renewing the sign-in
- **THEN** the user stays signed out, also after a restart

### Requirement: One-time sign-in codes
A signed-in user SHALL be able to create a code that signs in one further device. A code SHALL be valid once and for at most five minutes, SHALL be stored only as a hash, and SHALL replace the user's earlier codes. Creating and redeeming SHALL be recorded in the audit log without the code.

#### Scenario: Code redeemed
- **WHEN** a device redeems a valid code
- **THEN** it is signed in as the user who created the code and appears in "My devices"

#### Scenario: Code used twice or too late
- **WHEN** a used, replaced, expired or unknown code is presented, or the account has been deactivated
- **THEN** the request is rejected with the same answer in every case

#### Scenario: Creating device signed out
- **WHEN** the device that created a code is signed out, and even if it signs in again, before the code is redeemed
- **THEN** the code is rejected
