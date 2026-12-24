## MODIFIED Requirements

### Requirement: Source service logout
Admins SHALL be able to log a source service out; this SHALL delete the login fields stored by the system and SHALL end the session in the service. A logout that the service did not receive, or for which it reports that it could not delete the stored session, SHALL be repeated until the service has confirmed it, and the source SHALL stay unavailable until then.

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

#### Scenario: Session cannot be deleted
- **WHEN** an admin logs out a service that ends its session but reports that it cannot delete the stored session
- **THEN** the settings say that the logout is still outstanding and the source stays unavailable, also after the service has restarted
- **AND** the logout is repeated until the service confirms that the stored session is deleted
