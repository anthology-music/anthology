# Spec Delta

## ADDED Requirements

### Requirement: Editions on the work page
The page of a work SHALL list its editions (see publishers) for every signed-in user, with publisher, title, order number, ISMN, instrumentation, grade, duration and a link to the publisher's product page.

#### Scenario: Edition shown
- **WHEN** a listener opens a work with an edition
- **THEN** its publisher, order number and grade are shown with a link to the product page

#### Scenario: No editions
- **WHEN** a work has no edition
- **THEN** the page shows no section for editions

### Requirement: Values from other sources
A value that a publisher or another automatic source gives for a work SHALL only fill an empty field that no person cleared, and its source SHALL be recorded; a value accepted in the review list SHALL count as set by the person who accepted it.

#### Scenario: Automatic value
- **WHEN** a publisher's confirmed product fills the duration of a work
- **THEN** the duration is recorded with the source "publisher", and a person can change it

#### Scenario: Accepted value
- **WHEN** an editor accepts a suggestion with a grade
- **THEN** the grade counts as set by this editor
