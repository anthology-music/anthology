# Spec Delta

## MODIFIED Requirements

### Requirement: Desktop app
The system SHALL offer a desktop app for Linux, Windows and macOS with the same interface as the web client. The interface SHALL be part of the app and SHALL start without a connection to a server.

#### Scenario: Start without a network
- **WHEN** a user without offline content starts the app while the server cannot be reached
- **THEN** the app opens and says that the server is not reachable
- **AND** it offers to try again and to change the server, and keeps the stored sign-in

### Requirement: Changing the server
The app SHALL be connected to one server at a time. Changing it SHALL sign the device out at the previous server if it can be reached, and SHALL remove the sign-in, all cached data and all offline content of the previous server from the computer. If there is offline content, or a play or a change of a favorite that was not sent yet, the app SHALL say so and ask before.

#### Scenario: Moving to another server
- **WHEN** a signed-in user changes the server
- **THEN** the app shows the sign-in of the new server
- **AND** no lists, images or audio of the previous server are shown or kept

#### Scenario: Offline content would be lost
- **WHEN** a user with offline content changes the server
- **THEN** the app names what will be removed and changes the server only after the user confirms

#### Scenario: Unsent plays and favorites would be lost
- **WHEN** a user changes the server while plays or changes of favorites were not sent yet
- **THEN** the app names how many of each are lost and changes the server only after the user confirms

#### Scenario: Previous server not reachable
- **WHEN** a user changes the server while the previous one cannot be reached
- **THEN** the change succeeds and the stored sign-in of the previous server is removed

#### Scenario: New server does not answer
- **WHEN** the new address cannot be used
- **THEN** the app stays connected and signed in to the previous server
