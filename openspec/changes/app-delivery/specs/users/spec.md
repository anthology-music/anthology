# Spec Delta

## ADDED Requirements

### Requirement: One-time sign-in codes
A signed-in user SHALL be able to create a code that signs in one further device. A code SHALL be valid once and for at most five minutes, SHALL be stored only as a hash, and SHALL replace the user's earlier codes. Creating and redeeming SHALL be recorded in the audit log without the code.

#### Scenario: Code redeemed
- **WHEN** a device redeems a valid code
- **THEN** it is signed in as the user who created the code and appears in "My devices"

#### Scenario: Code used twice or too late
- **WHEN** a used, replaced, expired or unknown code is presented
- **THEN** the request is rejected with the same answer in every case

#### Scenario: Account deactivated in the meantime
- **WHEN** the account is deactivated, or the creating device is signed out, before the code is redeemed
- **THEN** the request is rejected
