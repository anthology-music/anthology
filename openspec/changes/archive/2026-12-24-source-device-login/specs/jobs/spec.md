# Spec Delta

## ADDED Requirements

### Requirement: Waiting without a slot
A job whose current work asks to wait for something outside the system SHALL free its slot while it waits, SHALL stay listed as unfinished with the reason, and SHALL be tried again regularly until it can continue or is cancelled.

#### Scenario: More waiting jobs than slots
- **WHEN** as many jobs wait as there are slots of their priority class
- **THEN** another job of that class starts without waiting for them

#### Scenario: Waiting ends
- **WHEN** what the job waits for has happened and a slot is free
- **THEN** the job continues at its first unfinished item within a minute

#### Scenario: Waiting job cancelled or paused
- **WHEN** a user cancels or pauses a waiting job
- **THEN** it is not tried again unless it is resumed

#### Scenario: Restart while waiting
- **WHEN** the server restarts while a job waits
- **THEN** the job is tried again afterwards
