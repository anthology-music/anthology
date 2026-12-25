# Spec Delta

## ADDED Requirements

### Requirement: Origins of the apps
The server SHALL let web content of other origins read its answers only for the fixed origins of the Anthology apps, and SHALL NOT rely on credentials that a browser adds by itself (cookies).

#### Scenario: Desktop app
- **WHEN** the desktop app sends a sign-in or a request with an access token
- **THEN** the server answers and allows the app's origin to read the answer

#### Scenario: Foreign website
- **WHEN** a page of another website sends a request to the server
- **THEN** the answer does not allow that page to read it

### Requirement: Server not reachable
If the server cannot be reached when a client starts, the client SHALL say so, SHALL offer to try again and SHALL keep the stored sign-in. An answer that arrives after signing out SHALL NOT sign the user in again.

#### Scenario: Server restarts
- **WHEN** a signed-in user opens the client while the server is restarting, and tries again afterwards
- **THEN** the user is signed in without entering the password

#### Scenario: Signing out during a renewal
- **WHEN** a user signs out while the client is renewing the sign-in
- **THEN** the user stays signed out, also after a restart
