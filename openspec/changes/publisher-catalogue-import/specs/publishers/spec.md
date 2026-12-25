# Spec Delta

## ADDED Requirements

### Requirement: Catalogue file
The core SHALL offer an adapter whose products come from a file an admin imports instead of a website. Such a publisher SHALL NOT need a website and SHALL never be contacted. Product links from the file SHALL be kept only if they lead to the website entered for the publisher. Before the first import, the publisher SHALL NOT be tested or activated.

#### Scenario: Own archive
- **WHEN** an admin adds a band's sheet music archive without a website, imports its list, tests and activates it
- **THEN** the works are searched in the list, and no request leaves the server for this publisher

#### Scenario: No file yet
- **WHEN** an admin starts a test search before a file was imported
- **THEN** it is refused, and the admin is told to import a file

#### Scenario: Link to another site
- **WHEN** a file contains product links to another host than the publisher's website
- **THEN** the products are imported without these links

#### Scenario: Website needed
- **WHEN** an admin saves a publisher without a website for an adapter that queries it
- **THEN** it is refused with the field and the reason

### Requirement: Catalogue import
Admins SHALL be able to import CSV and Excel (`.xlsx`) files. Before the import they SHALL see the first rows and assign columns to the known fields; the assignment SHALL be suggested from the headings and remembered. The title and one of product link, order number or ISMN are required. The import SHALL run in the background and report how many rows were taken over, and how many were not and why. A new file SHALL replace the catalogue as a whole.

#### Scenario: Columns suggested
- **WHEN** an admin uploads a file with the headings "Titel", "Komponist", "Arrangeur" and "Bestellnummer" below two lines of address
- **THEN** the heading row and the four columns are suggested, and the preview shows the first products

#### Scenario: Assignment remembered
- **WHEN** an admin assigned the column "Ref" to the order number and later uploads a newer file with the same headings
- **THEN** the same assignment is suggested, and after the import the publisher is still active

#### Scenario: Other assignment
- **WHEN** an admin imports a newer file with another assignment
- **THEN** the publisher is inactive until a new test search succeeds

#### Scenario: Rows left out
- **WHEN** a file has rows without a title, rows without link, order number and ISMN, and a row that repeats an order number
- **THEN** the other rows are imported, and the report gives the number and the rows for each reason

#### Scenario: Newer file
- **WHEN** a newer file no longer contains a product that is an edition of a work
- **THEN** the product is not found any more, and the work keeps the edition

#### Scenario: Import fails
- **WHEN** an import is cancelled, or the file cannot be read or has no usable row
- **THEN** the reason is shown, and the previous catalogue is still searched

#### Scenario: Too large
- **WHEN** a file exceeds the limit for its size, its unpacked size or its rows
- **THEN** it is refused with the limit, and nothing of it is imported

#### Scenario: Not for editors
- **WHEN** an editor or a listener uploads a catalogue file
- **THEN** the request is refused

### Requirement: Searching a catalogue
A search in a catalogue SHALL find products whose title agrees with the work's up to small differences in spelling and word order, and SHALL prefer those that name the searched person. What is found SHALL be treated like products found on a website: matched, suggested or linked, and stored as editions with the time of the import.

#### Scenario: Found in the catalogue
- **WHEN** a catalogue contains the title and the arranger of an arrangement
- **THEN** the review list suggests the product with the grade, the instrumentation and the order number of its row

#### Scenario: Several products with one title
- **WHEN** a catalogue contains twenty products with the title of an arrangement and one of them names its arranger
- **THEN** this one is suggested

#### Scenario: Small difference in the title
- **WHEN** the work is "The Harbour Lights" and the catalogue lists "Harbor Lights"
- **THEN** the product is found

#### Scenario: Large catalogue
- **WHEN** a work is searched in a catalogue of 100,000 products on PostgreSQL
- **THEN** the search in the catalogue takes less than 200 milliseconds (95th percentile)

## MODIFIED Requirements

### Requirement: Activation gate
A publisher SHALL only be activated after a successful test search with its current configuration and, if its adapter queries a website, after an admin confirmed that its terms of use allow this; the confirmation SHALL be stored with user and time. Changing the website, the adapter type or the adapter configuration SHALL deactivate the publisher until a new test search succeeds; a website with another origin SHALL also need a new confirmation.

#### Scenario: Activation without a successful test
- **WHEN** an admin tries to activate a publisher whose last test search found nothing, or was run with an older configuration
- **THEN** the publisher stays inactive, and the admin is told to run a test search

#### Scenario: Terms not confirmed
- **WHEN** an admin tries to activate a tested publisher without confirming its terms of use
- **THEN** the publisher stays inactive

#### Scenario: Activated
- **WHEN** an admin confirms the terms of use of a successfully tested publisher and activates it
- **THEN** the publisher is active, and the confirmation is stored with the admin and the time

#### Scenario: Deactivated and activated again
- **WHEN** an admin deactivates a publisher and activates it again without changing its configuration
- **THEN** neither a new test search nor a new confirmation is needed

#### Scenario: Later test fails
- **WHEN** a repeated test search of an active publisher fails
- **THEN** the publisher stays active, and the list shows the failed test search

#### Scenario: Configuration changed
- **WHEN** an admin changes the search URL of an active publisher
- **THEN** the publisher becomes inactive until a new test search succeeds

#### Scenario: Configuration changed during a test
- **WHEN** the configuration changes while a test search is running
- **THEN** its result does not allow the activation

#### Scenario: Other website
- **WHEN** an admin changes the website of a publisher to another host
- **THEN** the terms of use have to be confirmed again

#### Scenario: Catalogue without terms
- **WHEN** a test search of a publisher with a catalogue file succeeded and an admin activates it
- **THEN** it is active without a confirmation of terms of use

#### Scenario: From a catalogue to a website
- **WHEN** an admin changes a publisher with a catalogue file to an adapter that queries its website
- **THEN** it is inactive until a test search succeeds and the terms of use are confirmed

### Requirement: Automatic publisher search
Once a day the system SHALL search works of type arrangement, medley or adaptation and works with an arranger at every active publisher: first those never searched there with its current configuration, then those last searched more than 90 days ago, at most 200 per publisher and day. Failed searches SHALL be repeated on a following day. Catalogue files SHALL be searched without this limit, also right after an import and their activation. Other works SHALL only be searched manually.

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

#### Scenario: New catalogue
- **WHEN** a newer file is imported for an active publisher and 300 arrangements exist
- **THEN** all 300 are searched in it at once, also those searched there the day before

#### Scenario: Catalogue activated
- **WHEN** an admin activates a publisher with a catalogue file
- **THEN** the arrangements are searched in it without waiting for the daily run
