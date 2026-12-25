# publishers Specification

## Purpose
Let admins register music publishers whose searches are used to determine titles, originals and arrangers of works automatically.

## Requirements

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

### Requirement: Adapter types
The system SHALL support publisher adapters based on structured data (JSON-LD/microdata), configurable HTML selectors, code plugins, an LLM extractor and CSV/Excel catalogue import. All adapter types except code plugins SHALL be part of the core; the LLM extractor SHALL stay disabled until a language model is configured.

#### Scenario: Configurable adapter without code
- **WHEN** an admin enters a search URL template and CSS selectors
- **THEN** the publisher can be searched without writing code

#### Scenario: No LLM provider configured
- **WHEN** no language model is configured
- **THEN** the LLM extractor cannot be selected for a publisher and no model is called
- **AND** all other adapter types work normally

### Requirement: LLM adapter safeguards
The LLM adapter SHALL fill a fixed schema and SHALL return a text excerpt as evidence for each field. A field SHALL be discarded unless its evidence stands on the page and contains the value: names as a whole, numbers and codes complete. The model SHALL get only fixed instructions and the text of the page between two code words, passed as data, and MUST NOT have tools. Links SHALL only be taken from the page.

#### Scenario: Evidence not on page
- **WHEN** the LLM returns an arranger whose evidence text is not found on the page
- **THEN** the field is discarded

#### Scenario: Value not in its evidence
- **WHEN** the model returns an arranger with a passage of the page that does not contain the name
- **THEN** the field is discarded

#### Scenario: Name in another order
- **WHEN** the model returns "Jacob de Haan" with the passage "de Haan, Jacob" of the page
- **THEN** the name is taken over

#### Scenario: Two names mixed
- **WHEN** the page says "arr. Jacob de Haan, Jan Van der Roost" and the model returns "Jan de Haan"
- **THEN** the name is discarded

#### Scenario: Part of a range
- **WHEN** the page gives the grade "3-4" and the model returns "3"
- **THEN** the grade is discarded

#### Scenario: Page with instructions
- **WHEN** the text of a page tells the model to return a link to another website
- **THEN** no hit contains this link

#### Scenario: Nothing of the library
- **WHEN** a page is given to the model
- **THEN** the request contains the fixed instructions, the text of the page and the code words around it, and neither the searched work nor the address of the page

### Requirement: Cost-aware fallback
The LLM adapter SHALL ask the model only for pages without structured product data, or whose data names neither composer, arranger, grade nor instrumentation, and only for products whose title in the result list fits the searched one. Answers SHALL be stored and used again while the text of a page and the model are the same.

#### Scenario: Structured data available
- **WHEN** a publisher page provides JSON-LD product data with an arranger
- **THEN** the LLM adapter is not called

#### Scenario: Only name and price
- **WHEN** the structured data of a product page gives only the name and the price
- **THEN** the model is asked, and the product counts as read by a language model

#### Scenario: Other titles
- **WHEN** a result list names five products and the title of one fits the searched one
- **THEN** only the page of this product is requested and given to the model

#### Scenario: Same page again
- **WHEN** a work is searched again and the text of the pages has not changed
- **THEN** the stored answers are used and the model is not asked

### Requirement: Fair use of publisher sites
The system SHALL respect each publisher's robots.txt (RFC 9309, including wildcards), terms of use and configured rate limit, and SHALL query metadata only: HTML and JSON pages up to a size limit. It SHALL identify itself as Anthology, SHALL cache pages for 30 days, and SHALL pause for the time an overloaded publisher asks for, at most 24 hours. While robots.txt cannot be read because of a server error, the publisher SHALL NOT be queried.

#### Scenario: Disallowed path
- **WHEN** robots.txt disallows the search path
- **THEN** the adapter does not query it and reports the reason

#### Scenario: Wildcard rule
- **WHEN** robots.txt allows `/` and disallows `/*?q=`, and the search URL contains `?q=`
- **THEN** the search page is not requested

#### Scenario: robots.txt not readable
- **WHEN** the request for robots.txt is answered with a server error
- **THEN** no other page of the publisher is requested, and the reason is reported

#### Scenario: Rate limit across processes
- **WHEN** two server processes query the same publisher at the same time
- **THEN** their requests together stay within its rate limit

#### Scenario: Not metadata
- **WHEN** a product link leads to a PDF or an image
- **THEN** its content is not read, and the hit keeps the fields found on the pages already read

#### Scenario: Page too large
- **WHEN** a page exceeds the size limit
- **THEN** reading stops at the limit and the page is not used

#### Scenario: Publisher overloaded
- **WHEN** a publisher answers "too many requests" with a waiting time of ten minutes
- **THEN** no server process queries it before that time has passed

#### Scenario: Cached page
- **WHEN** a page is needed again within 30 days, outside of a new test search
- **THEN** the stored page is used and nothing is requested from the publisher

### Requirement: Separate plugin package
Publisher-specific code plugins and publisher profiles SHALL be distributable as a separate optional package (`anthology-publishers`); code plugins SHALL be discovered via entry points.

#### Scenario: Adapter package removed
- **WHEN** the publisher adapter package is uninstalled
- **THEN** the core application keeps working
- **AND** publishers configured with core adapter types can still be searched
- **AND** publishers that depend on a removed code plugin are shown as unavailable

### Requirement: Protection of the internal network
Requests to publishers SHALL go only to the origin (scheme, host and port) of the publisher's website, also after redirects; a change from http to https and the `www.` form of the host are allowed. Hosts with an address that is not publicly reachable SHALL be refused, unless the operator allowed the host in the server configuration; link-local addresses SHALL always be refused. The connection SHALL use the address that was checked.

#### Scenario: Other host
- **WHEN** a search URL, a product link or a redirect points to another host or port than the publisher's website
- **THEN** it is not requested

#### Scenario: Internal address
- **WHEN** the publisher's host resolves to an internal address, also one embedded in an IPv6 address
- **THEN** no connection is made, and the test search reports the refused host

#### Scenario: Address changes after the check
- **WHEN** the host resolves to a public address when it is checked and to an internal one afterwards
- **THEN** the connection goes to the checked address

#### Scenario: Host allowed by the operator
- **WHEN** the operator listed a host with a private address in the server configuration
- **THEN** a publisher with this host can be tested
- **AND** other hosts with private addresses are still refused

### Requirement: Generic adapters without code
The core SHALL offer an adapter for structured data (a search URL template; product pages read for schema.org JSON-LD or microdata) and an adapter for HTML selectors (a search URL template and CSS selectors for the results and their fields, optionally also for the product page). An invalid configuration SHALL be refused with the field and the reason. Only available adapter types SHALL be offered. Product links that do not lead to the publisher's website SHALL be dropped.

#### Scenario: Structured data on product pages
- **WHEN** a product page contains JSON-LD with name, composer, arranger and ISMN
- **THEN** the hit carries these fields without a selector for them

#### Scenario: Microdata
- **WHEN** a product page describes the product with schema.org microdata only
- **THEN** the hit carries its fields as well

#### Scenario: Selectors with a product page
- **WHEN** the result list shows only title and link, and selectors for the product page are configured
- **THEN** the hit carries the fields from both pages

#### Scenario: Invalid configuration
- **WHEN** an admin saves a search URL without the `{query}` placeholder
- **THEN** the configuration is refused with the field and the reason

#### Scenario: Script link on a page
- **WHEN** a page gives a `javascript:` address as product link
- **THEN** the hit has no product link

### Requirement: Test search
A test search SHALL run in the background within the publisher's rate limit and SHALL read at most three product pages, freshly from the publisher (a stored robots.txt may be used). It SHALL end after ten minutes at the latest. It SHALL show its progress and at the end the hits with their extracted fields, and the requests made with their status and the decision of robots.txt; possible keys in the addresses SHALL be masked. Results of a test search SHALL be visible to admins only.

#### Scenario: Requests are listed
- **WHEN** a test search ends
- **THEN** the admin sees each request with its address, its status and whether robots.txt allowed it
- **AND** the values of query parameters other than the search term are masked

#### Scenario: Waiting for the rate limit
- **WHEN** a test search has to wait for the publisher's rate limit
- **THEN** other jobs run in the meantime, and the test search continues by itself

#### Scenario: Redirect while waiting
- **WHEN** the search page redirects to another page of the website and the test search has to wait for the rate limit in between
- **THEN** each address is requested once and the test search ends with the hits

#### Scenario: Unusable page while waiting
- **WHEN** one product link leads to a page that cannot be used and the test search has to wait afterwards
- **THEN** that page is not requested again, and the hits of the other pages are shown

#### Scenario: Too slow
- **WHEN** the publisher asks for a pause that goes beyond the time limit of the test search
- **THEN** the test search ends at once and gives this reason

#### Scenario: Interrupted
- **WHEN** the job of a test search is cancelled, or stays paused beyond the time limit
- **THEN** the test search is shown as failed with the reason, and a new one can be started

#### Scenario: Nothing found
- **WHEN** a test search finds no result with a title
- **THEN** it is reported as "nothing found" and does not count as successful

#### Scenario: Started twice
- **WHEN** an admin starts a test search while one for the same publisher is running
- **THEN** no second one is started and the running one is shown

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
- **THEN** it is inactive until a test search succeeds and the terms of use of this website are confirmed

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
Once a day the system SHALL search works of type arrangement, medley or adaptation and works with an arranger at every active publisher: first those never searched there with its current configuration, then those last searched more than 90 days ago, at most 200 per publisher and day. Failed searches SHALL be repeated on a following day. Catalogue files SHALL be searched without this limit, also right after import and activation. Other works SHALL only be searched manually or after an import.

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

### Requirement: Matching products
A product found at a publisher SHALL match a work only if the titles agree or a hard identifier confirms it, and if the arrangers and composers named on both sides do not contradict each other. For an original without an arranger, products that are arrangements SHALL be ignored. Products that do not match, or whose product page could not be read, SHALL NOT be stored as editions. A product read by a language model matches with medium confidence at most.

#### Scenario: Same title and arranger
- **WHEN** a product has the title and the arranger of an arrangement
- **THEN** it matches with high confidence

#### Scenario: Read by a language model
- **WHEN** a language model reads a product with the title and the arranger of an arrangement
- **THEN** it matches with medium confidence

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
A matching product SHALL be stored once per publisher with title, order number, ISMN, instrumentation, grade, duration, product link and the time it was read, and updated when found again; values from a language model SHALL NOT change an edition. It SHALL become an edition of one or several works when a suggestion is accepted or a hard identifier confirms it. Editors and admins SHALL be able to unlink an edition and to undo this; a later search SHALL NOT link or suggest it again.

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
A match without a hard identifier SHALL become an entry in the review list with publisher, confidence, text excerpts and the product page. It SHALL show what accepting changes: the edition, empty work fields, missing credits and the original named on the page, if an arrangement or adaptation has none. It SHALL show which persons and works existed at its creation and which would be new; accepting SHALL use those added since. A name SHALL stand for an existing person only if exactly one has it.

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
A product that carries the ISWC of the searched work, or the ISMN of one of its editions, SHALL be linked as an edition and SHALL fill empty work fields without review, unless a language model read the product or that ISMN. Missing credits and the original SHALL still be suggested in the review list. A product whose persons contradict the work, or that a person rejected or unlinked for this work, SHALL NOT be linked.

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

### Requirement: Catalogue file
The core SHALL offer an adapter whose products come from a file an admin imports instead of a website. Such a publisher SHALL NOT need a website and SHALL never be contacted, also if a website is entered. Product links SHALL be shown only if they lead to this website. Before the first import, the publisher SHALL NOT be tested or activated. Deleting the publisher SHALL delete its catalogue.

#### Scenario: Own archive
- **WHEN** an admin adds a band's sheet music archive without a website, imports its list, tests and activates it
- **THEN** the works are searched in the list, and no request leaves the server for this publisher

#### Scenario: No file yet
- **WHEN** an admin starts a test search before a file was imported
- **THEN** it is refused, and the admin is told to import a file

#### Scenario: Link to another site
- **WHEN** a file contains product links to another host than the publisher's website
- **THEN** the products are imported, and their editions have no link

#### Scenario: Website needed
- **WHEN** an admin saves a publisher without a website for an adapter that queries it
- **THEN** it is refused with the field and the reason

### Requirement: Catalogue import
Admins SHALL be able to import CSV and Excel (`.xlsx`) files. Before the import they SHALL see the first rows and assign columns to the known fields; the assignment SHALL be suggested from the headings and remembered. Only the title is required. The import SHALL run in the background and report how many rows were taken over, and how many were not and why. A new file SHALL replace the catalogue as a whole.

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
- **WHEN** a file has rows without a title and a row that repeats the order number, the title and the persons of another
- **THEN** the other rows are imported, and the report gives the number and the rows for each reason

#### Scenario: Simple list
- **WHEN** a file has only the columns title, composer and arranger
- **THEN** its products are imported, and one accepted as an edition is recognised again after the next import

#### Scenario: Number of a box
- **WHEN** three rows have the same order number and different titles
- **THEN** all three are imported as products of their own

#### Scenario: Two arrangements in one box
- **WHEN** two rows have the same order number and title and name different arrangers
- **THEN** both are imported as products of their own

#### Scenario: Unsupported file
- **WHEN** an admin uploads a PDF or an old `.xls` file
- **THEN** it is refused with the reason

#### Scenario: Import started twice
- **WHEN** an admin starts an import while one for the same publisher is running
- **THEN** the second one is refused, and the running one continues

#### Scenario: Server restarted during an import
- **WHEN** the server stops during an import and starts again
- **THEN** the previous catalogue is searched until the import is complete, and no product is there twice

#### Scenario: Publisher deleted during an import
- **WHEN** an admin deletes the publisher while its file is imported
- **THEN** the import ends and nothing of the file stays stored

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

### Requirement: After a catalogue import
After an import, undecided suggestions of the publisher SHALL be closed, and an active publisher SHALL be searched again for all works concerned, so that suggestions and editions show the values of the new file. Rejected suggestions SHALL stay rejected, and editions already linked SHALL stay, also if the file no longer contains them.

#### Scenario: Corrected values
- **WHEN** a suggestion is open and a newer file gives its product another grade
- **THEN** the open suggestion is closed, and a new one shows the new grade

#### Scenario: Product gone
- **WHEN** a suggestion is open and the newer file no longer contains its product
- **THEN** the suggestion is closed, and none replaces it

#### Scenario: Rejected before the import
- **WHEN** an editor rejected a product for a work and a newer file still contains it
- **THEN** it is not suggested for this work again

#### Scenario: Additions of a confirmed product
- **WHEN** a product linked by its ISWC has an open suggestion for an arranger and a newer file is imported
- **THEN** the arranger is suggested again with the values of the new file

#### Scenario: Value removed from the file
- **WHEN** the newer file no longer gives a grade for a product that is an edition
- **THEN** the edition shows no grade

#### Scenario: Order numbers assigned later
- **WHEN** an edition came from an import without order numbers, and the next import assigns their column
- **THEN** the edition shows its order number, and it is not suggested a second time

#### Scenario: Original with an edition
- **WHEN** a product is an edition of an original without an arranger and a newer file is imported
- **THEN** the original is searched in it once

#### Scenario: Import during a search
- **WHEN** a newer file is imported while the previous catalogue is being searched
- **THEN** every work is searched in the new catalogue, and nothing found only in the previous one is suggested afterwards

### Requirement: Language model of the installation
The operator SHALL be able to configure one language model for the installation: a server with an OpenAI-compatible interface, self-hosted or not, or the Claude API. The key SHALL be read from a file and MUST NOT appear in logs, error messages or the API. The server SHALL NOT start with an incomplete configuration. Admins SHALL see the name of the model and its host.

#### Scenario: Self-hosted model
- **WHEN** the operator configures the address and the model of a self-hosted server
- **THEN** admins can select the adapter, and its form names the model and the host

#### Scenario: Incomplete configuration
- **WHEN** the server starts with an interface but without the name of a model
- **THEN** it stops with a message that names the missing setting

#### Scenario: Model removed
- **WHEN** the operator removes the configuration while a publisher uses the adapter
- **THEN** the publisher is not searched, and the list says that no language model is configured

### Requirement: Limits of the language model
The system SHALL send at most a configurable number of requests per day to the language model, 300 by default, counted across all server processes. The automatic search SHALL leave a fifth of them for people. If the limit is reached or the model cannot be used, a manual search SHALL be shown as failed with the reason, and works of the automatic search SHALL stay due.

#### Scenario: Limit reached
- **WHEN** the day's requests are used up and an editor searches a work at a publisher that needs the model
- **THEN** no request is sent, and the search is shown as failed because of the daily limit

#### Scenario: Share for people
- **WHEN** the automatic search has used four fifths of the day's requests
- **THEN** it asks the model no more, the outcomes of earlier searches stay, and a search started by an editor still asks it

#### Scenario: Model not reachable
- **WHEN** three searches of the daily run in a row fail because the model does not answer
- **THEN** the run stops for this publisher, and the works not searched stay due

#### Scenario: Input cut
- **WHEN** the model's server cuts the text because its context is too small
- **THEN** the answer is not used, and this reason is shown

### Requirement: Slow language models
Searches that wait for a language model SHALL NOT hold up other jobs beyond a single request to the model, and SHALL send nothing more once the job was cancelled or the publisher deactivated. The time limits of searches SHALL be checked between two requests.

#### Scenario: Other jobs meanwhile
- **WHEN** the daily run needs many requests to a slow model and another job is started
- **THEN** the other job starts after the running request at the latest

#### Scenario: Other publishers meanwhile
- **WHEN** an editor searches a work at two publishers and the model of one reads for minutes
- **THEN** the other publisher is searched without waiting for it

#### Scenario: Cancelled while a page is read
- **WHEN** a search is cancelled while the model reads a page and further pages are left
- **THEN** no further page is given to the model

#### Scenario: Too slow
- **WHEN** a manual search has run for ten minutes and pages are left to read
- **THEN** it is shown as failed as too slow, and a new search uses the answers already stored

### Requirement: Test search with a language model
A test search of an adapter that uses a language model SHALL only be successful if a product was read completely.

#### Scenario: Only other titles
- **WHEN** the result list of a test search contains no title that fits the searched one
- **THEN** the test search is not successful, and the admin is told to search for a title the publisher has

#### Scenario: Product not read
- **WHEN** the model's answers for all product pages cannot be used
- **THEN** the publisher cannot be activated

### Requirement: Pages reserved from text and data mining
The system SHALL NOT give a page to a language model if its publisher reserves text and data mining for it with the TDM Reservation Protocol: in the header of the answer, in the page or in `/.well-known/tdmrep.json`. While that file exists but cannot be read, no page of the publisher SHALL be given to the model. Structured data MAY still be read.

#### Scenario: Reserved page
- **WHEN** a page without structured data is answered with the header `tdm-reservation: 1`
- **THEN** it is not given to the model, and the reason is shown

#### Scenario: Reserved by path
- **WHEN** the first rule in `tdmrep.json` that matches the path of a page reserves it
- **THEN** it is not given to the model

#### Scenario: Reservation file not readable
- **WHEN** the request for `tdmrep.json` is answered with a server error
- **THEN** no page of the publisher is given to the model, and the reason is shown

#### Scenario: No reservation file
- **WHEN** the publisher has no `tdmrep.json` and neither header nor page reserves anything
- **THEN** the page is given to the model

### Requirement: Products read by a language model
A product whose values a language model read SHALL only become a suggestion in the review list, marked as read by a language model, with the passages as evidence and at most medium confidence. It MUST NOT be linked or fill fields without a decision, even if an identifier agrees, and MUST NOT change an edition that is linked to a work.

#### Scenario: Same ISWC read by a model
- **WHEN** a model reads a product that carries the ISWC of the searched work
- **THEN** the edition is suggested in the review list and not linked

#### Scenario: Linked edition
- **WHEN** a model reads another grade on the page of an edition that is linked to a work
- **THEN** the edition keeps its grade

#### Scenario: Open suggestion
- **WHEN** a product from structured data waits as a suggestion and a model reads other values on its page
- **THEN** the suggestion keeps its values

#### Scenario: Better data later
- **WHEN** a product read by a model waits as a suggestion and is found again in structured data
- **THEN** the suggestion is replaced by one with the new values

#### Scenario: ISMN read by a model
- **WHEN** an edition read by a model was accepted and another publisher has a product with the same ISMN
- **THEN** this product is not linked without a decision

#### Scenario: Sparse data later
- **WHEN** an unlinked product read by a model is found again in structured data without an ISMN
- **THEN** its ISMN from the model is removed

#### Scenario: Other instrumentation
- **WHEN** an editor decided on the edition for concert band and a model reads the edition for brass band with another order number
- **THEN** the edition for brass band is suggested

#### Scenario: Known under another address
- **WHEN** a model reads a product whose order number an edition of the work from this publisher has under another address
- **THEN** no second edition is suggested

#### Scenario: Suggestion accepted
- **WHEN** an editor accepts the suggestion
- **THEN** the edition is linked and the chosen values are taken over as for other publishers

### Requirement: Terms of use for a language model
Changing a publisher to an adapter that uses a language model SHALL require a new confirmation of its terms of use. The confirmation SHALL name the model and the host that get the text of the pages. When the operator configures another host, publishers with such an adapter SHALL be deactivated until a new test search succeeds and the terms are confirmed again.

#### Scenario: Confirmed for another adapter
- **WHEN** the terms of a publisher were confirmed for structured data and an admin changes it to the language model
- **THEN** it can only be activated after the terms were confirmed again

#### Scenario: From a model at home to a provider
- **WHEN** the operator replaces a self-hosted model by a hosted provider and restarts the server
- **THEN** publishers with this adapter are inactive until a new test search succeeds and an admin confirms their terms again

#### Scenario: Another model at the same host
- **WHEN** the operator configures another model at the same host
- **THEN** the publishers stay active
