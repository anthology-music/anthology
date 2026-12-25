# Spec Delta

## ADDED Requirements

### Requirement: Origins of the apps
The server SHALL accept requests of web content only from its own origin and from the fixed origins of the Anthology apps, and SHALL NOT allow credentials that a browser adds by itself (cookies) for them.

#### Scenario: Desktop app
- **WHEN** the desktop app sends a sign-in or a request with an access token
- **THEN** the server answers and allows the app's origin to read the answer

#### Scenario: Foreign website
- **WHEN** a page of another website sends a request to the server
- **THEN** the answer does not allow that page to read it
