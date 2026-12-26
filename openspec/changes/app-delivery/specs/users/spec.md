# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Authentication and devices
The system SHALL authenticate users with username and password (Argon2 hashes) or with a one-time code of a signed-in device, register each device on first sign-in, and let users list and sign out their devices.

#### Scenario: Sign out a lost phone
- **WHEN** a user signs out a device in "My devices"
- **THEN** that device's refresh token becomes invalid
