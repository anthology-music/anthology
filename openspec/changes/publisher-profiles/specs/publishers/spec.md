# Spec Delta

## MODIFIED Requirements

### Requirement: Separate plugin package
Publisher-specific code plugins and publisher profiles SHALL be distributable as a separate optional package (`anthology-publishers`); code plugins SHALL be discovered via entry points.

#### Scenario: Adapter package removed
- **WHEN** the publisher adapter package is uninstalled
- **THEN** the core application keeps working
- **AND** publishers configured with core adapter types can still be searched
- **AND** publishers that depend on a removed code plugin are shown as unavailable

## ADDED Requirements

### Requirement: Publisher profiles
Admins SHALL be able to import a publisher profile (name, country, website, adapter type, adapter configuration, rate limit) from a file or an https address instead of entering these values. The values SHALL be shown and editable before the publisher is saved, and the publisher SHALL record the profile's identifier, version and address. A profile SHALL NOT activate a publisher or confirm its terms of use. An invalid profile SHALL be refused with the reason, and nothing SHALL be stored.

#### Scenario: Import a ready-made profile
- **WHEN** an admin imports a profile and saves the publisher
- **THEN** the publisher has the profile's settings and is inactive until a test search succeeds and an admin has confirmed the publisher's terms of use

#### Scenario: Edited before saving
- **WHEN** an admin changes the rate limit of an imported profile before saving
- **THEN** the publisher has the changed rate limit and still records the profile and its version

#### Scenario: Invalid profile
- **WHEN** an admin imports a document that is no profile, or whose configuration the adapter refuses
- **THEN** the reason is shown and no publisher is created

#### Scenario: Adapter of the profile not installed
- **WHEN** a profile needs an adapter type that is not installed
- **THEN** the import names the missing adapter type and no publisher is created

#### Scenario: Profile address in the internal network
- **WHEN** the address of a profile, or a redirect from it, leads to a host with an internal address that the operator did not allow
- **THEN** no connection is made and the refused host is reported

### Requirement: Profile updates
The system SHALL offer an update when it knows a newer version of a publisher's profile: for profiles from an address after a weekly check or a check on demand, for others when an admin imports the newer file. Before anything is changed, the admin SHALL see every difference and choose which values to take; values changed locally SHALL be marked and kept unless the admin chooses otherwise. An update SHALL be subject to the activation gate like any change.

#### Scenario: Newer profile version available
- **WHEN** a check finds a newer version of an imported profile
- **THEN** the list shows that an update is available, and the publisher itself stays unchanged

#### Scenario: Local change kept
- **WHEN** an admin changed a selector that the newer profile also changes, and applies the update without choosing the profile's value
- **THEN** the local selector stays, and the other changes of the profile are applied

#### Scenario: Updated configuration
- **WHEN** an update changes the search URL of an active publisher
- **THEN** the publisher becomes inactive until a new test search succeeds

#### Scenario: Changed while the update was open
- **WHEN** the publisher or the offered version changed since the admin opened the update
- **THEN** nothing is applied, and the differences are shown again

#### Scenario: Profile address not reachable
- **WHEN** the address of a profile cannot be read during a check
- **THEN** the publisher keeps working and shows that the last check failed

### Requirement: Code plugins
The server SHALL load publisher adapters from the plugin folder at its start. A plugin that cannot be loaded, has an unsupported interface version or uses the name of a built-in adapter SHALL be left out without affecting the server or other adapters. Admins SHALL see each plugin with its version, declared license and state. Plugins SHALL NOT be installable through the user interface or the API.

#### Scenario: Plugin installed
- **WHEN** the operator puts a plugin into the plugin folder and restarts the server
- **THEN** its adapter type is offered for publishers, and admins see the plugin with version and license

#### Scenario: Broken plugin
- **WHEN** a plugin raises an error while it is loaded
- **THEN** the server starts with all other adapters, and the plugin is shown as failed with the reason

#### Scenario: Name of a built-in adapter
- **WHEN** a plugin registers an adapter with the name of a built-in one
- **THEN** the built-in adapter is used, and the plugin is shown as failed with the reason
