## MODIFIED Requirements

### Requirement: Refresh token rotation
Every use of a refresh token SHALL replace it with a new one. A client may never have received the answer: as long as neither the new refresh token nor an access token issued with it has been used, the replaced one SHALL be accepted again and SHALL be answered with a further new one, and the unused refresh token SHALL become invalid. A client SHALL use a renewed sign-in only after storing it, unless its storage does not answer within a few seconds. If any other replaced refresh token is used, the system SHALL sign out that device for that user.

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
