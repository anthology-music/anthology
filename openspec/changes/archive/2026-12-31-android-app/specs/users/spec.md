## MODIFIED Requirements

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
