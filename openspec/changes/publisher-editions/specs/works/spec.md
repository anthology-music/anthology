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
