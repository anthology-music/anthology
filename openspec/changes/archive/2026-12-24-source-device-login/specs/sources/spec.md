# Spec Delta

## ADDED Requirements

### Requirement: Device login
For a source service that logs in by device confirmation, the source settings SHALL let admins start the login, SHALL show the service's link, the code if there is one, and the time until it expires, and SHALL show the outcome (logged in, expired, refused or failed) without a reload.

#### Scenario: Login confirmed
- **WHEN** an admin starts the login of such a service and confirms it on the linked page
- **THEN** the settings show "logged in"
- **AND** the source becomes available to all users

#### Scenario: Link without a separate code
- **WHEN** the service gives a link that already contains the code
- **THEN** the settings show the link and no empty code field

#### Scenario: Login expired
- **WHEN** the login is not confirmed before it expires
- **THEN** the settings say that it expired and offer to start again

#### Scenario: Settings closed during the login
- **WHEN** the admin closes the settings and confirms the login afterwards
- **THEN** the service is logged in and becomes available with the next check

#### Scenario: Second admin
- **WHEN** a second admin starts the login while one is pending
- **THEN** both see the same link and the first login stays valid

#### Scenario: Unsafe link
- **WHEN** the service answers with a link that is not an `https` address
- **THEN** the link is not shown and the login is reported as failed

#### Scenario: Login cancelled
- **WHEN** an admin cancels the pending login
- **THEN** its link no longer logs the service in, also for other admins, and the login can be started again

#### Scenario: Cancelling fails
- **WHEN** the service cannot be reached to cancel the pending login
- **THEN** the settings say so and keep showing the pending login

#### Scenario: Unknown login method
- **WHEN** a service reports a login method that the system does not know
- **THEN** the source is unavailable with the reason "login missing"
- **AND** the settings offer neither a form nor a login, and no login fields are accepted or sent

#### Scenario: Not an admin
- **WHEN** an editor or listener requests to start, read or cancel a device login
- **THEN** the request is refused

### Requirement: Device login session
A source service with a device login SHALL keep its session across restarts. When the session has ended, the system SHALL treat the source as unavailable with the reason "login missing" until an admin logs in again.

#### Scenario: Service restarted
- **WHEN** a service that was logged in by device confirmation restarts
- **THEN** it is available again without a new confirmation

#### Scenario: Session revoked
- **WHEN** the session is revoked at the streaming service and the source service reports that it is logged out
- **THEN** the source is left out of search and orders
- **AND** the source status shows the reason "login missing"

### Requirement: Source service logout
Admins SHALL be able to log a source service out; this SHALL delete the login fields stored by the system and SHALL end the session in the service. A logout that the service did not receive SHALL be repeated until the service has confirmed it, and the source SHALL stay unavailable until then.

#### Scenario: Logged out
- **WHEN** an admin logs out a logged-in service
- **THEN** no login fields of the service are stored any more
- **AND** the settings show "not logged in" and the source is unavailable

#### Scenario: Service unreachable
- **WHEN** an admin logs out a service that cannot be reached
- **THEN** the stored login fields are deleted
- **AND** the settings say that the logout follows once the service answers

#### Scenario: Service back after a logout
- **WHEN** a service that missed a logout answers again and still has its session
- **THEN** the system ends the session before the source becomes available to anyone

#### Scenario: New login while a logout is outstanding
- **WHEN** an admin logs in again after a logout that the service missed
- **THEN** the old session is ended first and the new login is kept

#### Scenario: Old session cannot be ended
- **WHEN** an admin logs in again while the service still refuses the outstanding logout
- **THEN** the login is refused, no login fields are stored and the settings say why

#### Scenario: Logout by others
- **WHEN** an editor or listener requests a logout
- **THEN** the request is refused

#### Scenario: Service without logout
- **WHEN** an admin logs out a service that offers no logout
- **THEN** the stored login fields are deleted
- **AND** the settings say that the session in the service may still exist

#### Scenario: Check running during the logout
- **WHEN** a regular check of the service overlaps with the logout
- **THEN** the source stays logged out, and deleted login fields are not used to log in again

## MODIFIED Requirements

### Requirement: Credential protection
The system SHALL store the login fields of sources encrypted on the server and MUST NOT expose them to clients. Sessions and tokens that a source service receives during a login SHALL stay in that service; its interface MUST NOT return them, and the system MUST NOT request, store or log them.

#### Scenario: Client requests source settings
- **WHEN** an admin opens the source settings
- **THEN** the connection state is shown
- **AND** no token or password is returned by the API

#### Scenario: Device login completed
- **WHEN** a device login is completed
- **THEN** the answers of the service and of the API contain the state only, no token and no internal device code

### Requirement: Source service login
For a source service whose login consists of fields, admins SHALL enter the fields the service asks for in the source settings; the system SHALL send them to the service and SHALL send them again whenever the service reports that it is logged out; the settings SHALL show the login state and every stored field masked, so that it is clear that nothing is missing, but never the stored values; a field left empty when changing the login SHALL keep its stored value.

#### Scenario: Login entered
- **WHEN** an admin enters the login fields of a service and saves them
- **THEN** the service is logged in and the settings show "logged in"
- **AND** the API answers with the field names only

#### Scenario: Stored fields masked
- **WHEN** an admin opens the source settings of a service whose login is stored
- **THEN** each stored field is shown masked with the same fixed mask, whatever its length

#### Scenario: Only the password changed
- **WHEN** an admin changes only the password and leaves the user name empty
- **THEN** the stored user name is kept and the service is logged in with the new password

#### Scenario: Service restarted
- **WHEN** a logged-in source service restarts and reports that it is logged out
- **THEN** the system logs it in again with the stored fields

### Requirement: Source status
Every signed-in user SHALL be able to open a status view of the configured source services that shows for each whether it is available and, if not, the reason (unreachable, incompatible interface version, login failed, login missing); the reasons SHALL appear only in that view, which the user opens explicitly, and on orders that wait for a login, while unavailable sources are left out of the search and order options.

#### Scenario: Listener checks why Tidal is missing
- **WHEN** a listener opens the source status while the Tidal service reports an incompatible interface version
- **THEN** the view shows Tidal with the reason "incompatible version"

#### Scenario: Reasons not shown unasked
- **WHEN** a user searches in the Streaming view while one source service is unreachable
- **THEN** that source is not offered and no reason is shown until the user opens the source status

### Requirement: Download orders
Sending an order SHALL create a job with one item per track; tracks that are already present SHALL be marked "already present" without being downloaded; the source service SHALL download the other tracks into the shared imports volume, and each item SHALL report its progress. An item that waits SHALL show the reason: rate limit or missing login.

#### Scenario: Album order with one present track
- **WHEN** an editor orders an album of ten tracks of which one is already present in equal quality
- **THEN** the job has ten items, one of them marked "already present"
- **AND** nine tracks are requested from the source service

#### Scenario: Service rate-limited
- **WHEN** the source service reports a rate limit for an order
- **THEN** its items wait and continue when the service continues

#### Scenario: Source logged out during an order
- **WHEN** the login of a source ends while tracks of an order are still missing
- **THEN** its unfinished items wait with the reason "login missing"
- **AND** they continue without a new order once an admin has logged in again

#### Scenario: Waiting for the login at the last track
- **WHEN** the last track of an order waits for a login and is downloaded afterwards
- **THEN** all downloaded tracks of the order enter the library together

#### Scenario: Waiting order cancelled
- **WHEN** a user cancels an order that waits for a login
- **THEN** the order ends as cancelled and its items no longer show that they wait

#### Scenario: Downloaded tracks of a cancelled order
- **WHEN** a user cancels an order of ten tracks of which seven are downloaded and one is being written
- **THEN** the seven tracks enter the library through the usual import
- **AND** the unfinished track does not, and a new order requests only the missing three

#### Scenario: Incomplete files of a cancelled order
- **WHEN** an order is cancelled while a track is only partly written
- **THEN** the incomplete file is deleted and no complete track is

#### Scenario: Service unreachable during the cancel
- **WHEN** an order is cancelled while its service cannot be reached
- **THEN** the incomplete files are deleted once the service has stopped the download

#### Scenario: Other orders meanwhile
- **WHEN** several orders wait for a login, also while their service cannot be reached
- **THEN** orders of other sources start and finish without waiting for it
