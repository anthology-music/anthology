# Spec Delta

## MODIFIED Requirements

### Requirement: Publisher registry
Admins SHALL be able to add, configure, test, activate, deactivate and delete publishers with name, country, website, adapter type, adapter configuration and rate limit. A publisher whose adapter type is not available SHALL be shown as unavailable and SHALL NOT be queried. Deleting a publisher SHALL keep the editions of works found there with the publisher's name and SHALL close its open suggestions; renaming it SHALL rename it at its editions.

#### Scenario: Test search
- **WHEN** an admin runs a test search for a newly added publisher
- **THEN** the found results and extracted fields are shown before the publisher is activated

#### Scenario: Only admins
- **WHEN** an editor or a listener calls the publisher administration
- **THEN** the request is refused, and the client does not offer it to them

#### Scenario: Unavailable adapter
- **WHEN** the adapter type of a publisher is not installed any more
- **THEN** the publisher is shown as unavailable and can be neither tested nor activated

#### Scenario: Publisher deleted
- **WHEN** an admin deletes a publisher
- **THEN** it disappears from the list together with its test result and its cached pages

#### Scenario: Editions of a deleted publisher
- **WHEN** an admin deletes a publisher that has an edition linked to a work and an open suggestion
- **THEN** the work still lists the edition with the publisher's name
- **AND** the suggestion is closed as obsolete

#### Scenario: Publisher renamed
- **WHEN** an admin renames a publisher with editions
- **THEN** the editions show the new name, and the search filter finds their works by it

#### Scenario: Deleted publisher registered again
- **WHEN** a publisher was deleted and is registered again, and a search finds the product of a kept edition
- **THEN** the edition belongs to the new publisher and no second one is suggested

## ADDED Requirements

### Requirement: Searching a work at publishers
Editors and admins SHALL be able to search a work at all active publishers. The search SHALL run in the background within each publisher's rate limit, and the work page SHALL show them the last outcome per active publisher: matches found, nothing found, or failed with the reason. While a search for a work is running, no second one SHALL be started. A publisher SHALL hold up the search for at most ten minutes. Stored pages MAY be used.

#### Scenario: Manual search
- **WHEN** an editor starts "Search publishers" for a work while two publishers are active
- **THEN** the work is searched at both, and the outcome of each is shown

#### Scenario: One publisher fails
- **WHEN** one of two publishers cannot be reached during a search
- **THEN** its outcome is "failed" with the reason, and the matches of the other publisher are processed

#### Scenario: One publisher overloaded
- **WHEN** one of two publishers asks for a pause of an hour during a search
- **THEN** its outcome is "failed" with this reason, and the other publisher is searched without waiting for it

#### Scenario: Started twice
- **WHEN** an editor starts a search for a work while one is running
- **THEN** no second one is started and the running one is shown

#### Scenario: Publisher deactivated during a search
- **WHEN** an admin deactivates a publisher while a work is searched there
- **THEN** nothing found there afterwards is stored or suggested

#### Scenario: No active publisher
- **WHEN** no publisher is active
- **THEN** the search is not offered on the work page, and a request for it is refused

#### Scenario: Search not for listeners
- **WHEN** a listener opens a work page
- **THEN** the search and its outcomes are not shown, and a request for a search is refused

### Requirement: Automatic publisher search
Once a day the system SHALL search works of type arrangement, medley or adaptation and works with an arranger at every active publisher: first those never searched there with its current configuration, then those whose last search is more than 90 days ago, at most 200 works per publisher and day. A work whose search failed SHALL be searched again on a following day. Other works SHALL only be searched manually.

#### Scenario: New medley
- **WHEN** a medley was created and a publisher is active
- **THEN** the next daily run searches it there without anyone starting a search

#### Scenario: Plain original
- **WHEN** an original without an arranger exists
- **THEN** the daily run does not search it

#### Scenario: Searched recently
- **WHEN** an arrangement was searched at a publisher ten days ago
- **THEN** the daily run does not search it there again

#### Scenario: New publisher
- **WHEN** a second publisher is activated after all arrangements were searched at the first one
- **THEN** the daily run searches them at the second one

#### Scenario: Publisher not reachable
- **WHEN** three searches in a row fail because the publisher cannot be reached or refuses requests
- **THEN** the run stops asking this publisher, and the works not searched stay due

### Requirement: Matching products
A product found at a publisher SHALL match a work only if the titles agree or a hard identifier confirms it, and if the arrangers and composers named on both sides do not contradict each other. For an original without an arranger, products that are arrangements SHALL be ignored. Products that do not match, or whose product page could not be read, SHALL NOT be stored.

#### Scenario: Same title and arranger
- **WHEN** a product has the title and the arranger of an arrangement
- **THEN** it matches with high confidence

#### Scenario: Another arranger
- **WHEN** a product has the title of an arrangement but names a different arranger
- **THEN** it does not match

#### Scenario: Arrangement of the searched original
- **WHEN** an original without an arranger is searched and a product with its title names an arranger
- **THEN** the product is ignored

#### Scenario: Title only
- **WHEN** a product has the title of a medley and names no persons
- **THEN** it matches with medium confidence

#### Scenario: Unknown arranger
- **WHEN** a work without an arranger of type arrangement and a product with its title and composer that names an arranger are compared
- **THEN** the product matches with medium confidence

#### Scenario: Product page not readable
- **WHEN** the result list shows the title of a searched original and the product page cannot be read
- **THEN** nothing is suggested, and the search is shown as failed with this reason

#### Scenario: Different number in the title
- **WHEN** the work is "Suite Nr. 1" and the product is "Suite Nr. 2"
- **THEN** it does not match

### Requirement: Editions of works
A matching product SHALL be stored once per publisher with title, order number, ISMN, instrumentation, grade, duration, product link and the time it was read, and SHALL be updated when it is found again. It SHALL become an edition of the work when a suggestion is accepted or a hard identifier confirms it; one product MAY be an edition of several works. Editors and admins SHALL be able to unlink an edition and to undo this; a later search SHALL NOT link or suggest an unlinked edition again.

#### Scenario: Found again
- **WHEN** a search finds the product of an existing edition again with another grade
- **THEN** the edition shows the new grade, no second edition is added and nothing is suggested

#### Scenario: Product with two works
- **WHEN** suggestions for the same product are accepted for two works
- **THEN** both works list it as an edition

#### Scenario: Unlinked edition
- **WHEN** an editor unlinks an edition and the work is searched again
- **THEN** the edition is neither linked nor suggested again, and the work's fields and credits are as before

#### Scenario: Unlinking refused for listeners
- **WHEN** a listener tries to unlink an edition
- **THEN** the change is refused and the edition stays

#### Scenario: Unlinking undone
- **WHEN** an editor undoes the unlinking of an edition
- **THEN** the work lists it again

### Requirement: Publisher suggestions
A match without a hard identifier SHALL become an entry in the review list with publisher, confidence, text excerpts and the product page. The entry SHALL show what accepting changes: the edition, empty work fields, missing credits and, for an arrangement or adaptation without an original, the original named on the page. It SHALL show whether each person and the original existed when it was created or would be new, and accepting SHALL use one that was added since; a name SHALL stand for an existing person only if exactly one person has it.

#### Scenario: Accept a suggestion
- **WHEN** an editor accepts a suggestion with an arranger, grade 3 and the original "Eisfeld" for an arrangement whose grade a person set to 2
- **THEN** the product is an edition of the arrangement, the arranger is credited and "Eisfeld" is linked as its original
- **AND** the grade stays 2

#### Scenario: Original not in the library
- **WHEN** an editor accepts a suggestion whose original is shown as new
- **THEN** the original is created as a work with its composer and linked

#### Scenario: Same new original twice
- **WHEN** two suggestions for different arrangements show the same original as new and both are accepted
- **THEN** the original is created once and both arrangements are linked to it

#### Scenario: Known arranger
- **WHEN** a product names an arranger and exactly one person with this name exists
- **THEN** the suggestion shows the existing person, and accepting creates no second one

#### Scenario: Several persons with the name
- **WHEN** a product names an arranger and two persons have this name
- **THEN** the suggestion shows that a new person would be created and why

#### Scenario: Rejected suggestion
- **WHEN** an editor rejected a suggestion and the work is searched again
- **THEN** the same product is not suggested for this work again
- **AND** another product, or the same product for another work, is still suggested

#### Scenario: Work deleted meanwhile
- **WHEN** a work with an open suggestion is deleted
- **THEN** the suggestion is closed as obsolete

#### Scenario: Suggestions of one publisher
- **WHEN** an editor filters the review list by a publisher and accepts all matching suggestions
- **THEN** a job accepts them and leaves the suggestions of other publishers open

### Requirement: Products confirmed by an identifier
A product that carries the ISWC of the searched work, or the ISMN of one of its editions, SHALL be linked as an edition and SHALL fill empty work fields without review. Missing credits and the original SHALL still be suggested in the review list. A product whose persons contradict the work, or that a person rejected or unlinked for this work, SHALL NOT be linked.

#### Scenario: Same ISWC
- **WHEN** a product carries the ISWC of the searched arrangement, a grade the work lacks and an arranger the work lacks
- **THEN** the edition is linked and the grade is filled without a decision
- **AND** the arranger waits as a suggestion in the review list

#### Scenario: Nothing to add
- **WHEN** a confirmed product adds neither a credit nor an original
- **THEN** no entry appears in the review list

#### Scenario: Cleared field
- **WHEN** a person cleared the grade of a work and a confirmed product names a grade
- **THEN** the grade stays empty

#### Scenario: Rejected before
- **WHEN** an editor rejected a product for a work, the work gets an ISWC afterwards, and the product carries the same ISWC
- **THEN** the product is not linked

#### Scenario: Addition rejected
- **WHEN** an editor rejects the credits suggested for a confirmed product
- **THEN** the edition stays linked and the credits are not added
