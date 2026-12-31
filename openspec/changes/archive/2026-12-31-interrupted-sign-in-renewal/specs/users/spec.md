## MODIFIED Requirements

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
