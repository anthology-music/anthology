# Spec Delta

## MODIFIED Requirements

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

## ADDED Requirements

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
