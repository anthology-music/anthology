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
Admins SHALL be able to import a publisher profile (name, country, website, adapter type, adapter configuration, rate limit) from a file or an address instead of entering these values. The values SHALL be shown and editable before the publisher is saved, and the publisher SHALL record the profile's identifier, version and address. Several publishers MAY use the same profile. A profile SHALL NOT activate a publisher or confirm its terms of use. An invalid profile SHALL be refused with the reason.

#### Scenario: Import a ready-made profile
- **WHEN** an admin imports a profile and saves the publisher
- **THEN** the publisher has the profile's settings and is inactive until a test search succeeds and an admin has confirmed the publisher's terms of use

#### Scenario: Edited before saving
- **WHEN** an admin changes the rate limit of an imported profile before saving
- **THEN** the publisher has the changed rate limit and still records the profile and its version

#### Scenario: Invalid profile
- **WHEN** an admin imports a document that is no profile, or whose configuration the adapter refuses
- **THEN** the reason is shown and nothing is stored

#### Scenario: Adapter of the profile not installed
- **WHEN** a profile needs an adapter type that is not installed
- **THEN** the import names the missing adapter type and nothing is stored

#### Scenario: Profile removed
- **WHEN** an admin removes the profile from a publisher
- **THEN** the publisher keeps its settings and its state, and no newer version can be looked for

### Requirement: Reading profiles from an address
A profile SHALL be read only from a public https address, unless the operator allowed the entered host in the server configuration; link-local addresses SHALL always be refused, and the connection SHALL use the address that was checked. This SHALL also apply to redirects, which SHALL NOT lead to another allowed internal host. Size and time SHALL be limited. A refusal SHALL NOT reveal the content of the answer.

#### Scenario: Profile address in the internal network
- **WHEN** the entered host has an internal address that the operator did not allow
- **THEN** no connection is made and the refused host is reported

#### Scenario: Redirect to an allowed internal host
- **WHEN** a public address redirects to an internal host that the operator allowed for a publisher
- **THEN** that host is not contacted

#### Scenario: Not a profile
- **WHEN** the address answers with something else than a profile, or with more than the size limit
- **THEN** the import is refused with a reason that contains nothing of the answer

### Requirement: Profile updates
Admins SHALL be able to look for a newer version of a publisher's profile at its address, or to open a newer file. Before anything is changed, the admin SHALL see every value the newer version changes and choose which ones to take; a value that was also changed locally SHALL be marked and kept unless the admin chooses otherwise. An update SHALL be applied completely or not at all, and SHALL be subject to the activation gate like any change.

#### Scenario: Newer version at the address
- **WHEN** an admin looks for a newer version and there is one
- **THEN** the changed values are shown, and the publisher stays unchanged until the admin applies them

#### Scenario: Newer file
- **WHEN** an admin opens a file with a newer version of the publisher's profile
- **THEN** the changed values are shown in the same way

#### Scenario: No newer version
- **WHEN** the address or the file has the same or an older version, or another profile
- **THEN** this is reported and nothing can be applied

#### Scenario: Local change kept
- **WHEN** an admin changed a selector that the newer profile also changes, and applies the update without choosing the profile's value
- **THEN** the local selector stays, and the other changes of the profile are applied

#### Scenario: Updated configuration
- **WHEN** an update changes the search URL of an active publisher
- **THEN** the publisher becomes inactive until a new test search succeeds

#### Scenario: Only the rate limit updated
- **WHEN** an update changes only the rate limit of an active publisher
- **THEN** the publisher stays active with the new rate limit

#### Scenario: Invalid choice
- **WHEN** an admin takes the search URL of another host but not the new website
- **THEN** the update is refused with field and reason, and nothing is applied

#### Scenario: Changed while the update was open
- **WHEN** the publisher was changed since the admin opened the update
- **THEN** nothing is applied, and the admin is asked to compare again

### Requirement: Code plugins
The server SHALL load publisher adapters from the plugin folder at its start. A plugin that is damaged, cannot be loaded, has an unsupported interface version or uses the name of another adapter SHALL be left out without affecting the server or other adapters. Admins SHALL see each plugin with its version, declared license and state. Plugins SHALL NOT be installable through the user interface or the API, and the folder SHALL provide publisher adapters only.

#### Scenario: Plugin installed
- **WHEN** the operator puts a plugin into the plugin folder and restarts the server
- **THEN** its adapter type is offered for publishers, and admins see the plugin with version and license

#### Scenario: Broken plugin
- **WHEN** a plugin has damaged metadata or raises an error while it is loaded
- **THEN** the server starts with all other adapters, and the plugin is shown as failed with the reason

#### Scenario: Unsupported interface version
- **WHEN** a plugin's adapter has an interface version the server does not know
- **THEN** its adapter type is not offered, and the plugin is shown as failed with the reason

#### Scenario: Name already used
- **WHEN** a plugin registers an adapter with the name of a built-in one or of another plugin
- **THEN** the adapter loaded first is used, built-in ones before plugins, and the plugin is shown as failed with the reason

#### Scenario: Other kind of adapter
- **WHEN** a package in the plugin folder registers an output
- **THEN** the output is not loaded
