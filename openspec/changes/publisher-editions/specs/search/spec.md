# Spec Delta

## ADDED Requirements

### Requirement: Publisher filter
The filter `publisher` SHALL be available for works, as text syntax and as a filter chip, and SHALL match the names of the publishers of a work's editions.

#### Scenario: Works of a publisher
- **WHEN** a user types `publisher:Nordverlag`
- **THEN** only works with an edition of a publisher named Nordverlag are returned

#### Scenario: Edition linked
- **WHEN** an edition of Nordverlag is linked to a work, or its last one is unlinked
- **THEN** the filter finds the work, or no longer finds it, without a rebuild of the index
