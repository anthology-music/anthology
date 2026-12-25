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
The LLM adapter SHALL fill a fixed schema and SHALL return a text excerpt as evidence for each field. A field SHALL be discarded unless its evidence stands on the page and contains every word of its value. The model SHALL get only fixed instructions and the text of the page, passed as data, and MUST NOT have tools. Links SHALL only be taken from the page.

#### Scenario: Evidence not on page
- **WHEN** the LLM returns an arranger whose evidence text is not found on the page
- **THEN** the field is discarded

#### Scenario: Value not in its evidence
- **WHEN** the model returns an arranger with a passage of the page that does not contain the name
- **THEN** the field is discarded

#### Scenario: Name in another order
- **WHEN** the model returns "Jacob de Haan" with the passage "de Haan, Jacob" of the page
- **THEN** the name is taken over

#### Scenario: Page with instructions
- **WHEN** the text of a page tells the model to return a link to another website
- **THEN** no hit contains this link

#### Scenario: Nothing of the library
- **WHEN** a page is given to the model
- **THEN** the request contains the fixed instructions and the text of the page, and neither the searched work nor the address of the page

### Requirement: Cost-aware fallback
The LLM adapter SHALL ask the model only for pages without structured product data, and only for product pages whose title in the result list is similar to the searched one. Answers SHALL be stored, so that the same text is not given to the same model twice.

#### Scenario: Structured data available
- **WHEN** a publisher page provides JSON-LD product data
- **THEN** the LLM adapter is not called

#### Scenario: Other titles
- **WHEN** a result list names five products and one has a title similar to the searched one
- **THEN** only the page of this product is requested and given to the model

#### Scenario: Same page again
- **WHEN** a work is searched again and the text of the pages has not changed
- **THEN** the stored answers are used and the model is not asked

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
The system SHALL send at most a configurable number of requests per day to the language model, 300 by default, counted across all server processes. The automatic search SHALL leave a fifth of them for people. When the limit is reached, or the model cannot be used, a search SHALL be shown as failed with the reason and be repeated on a following day.

#### Scenario: Limit reached
- **WHEN** the day's requests are used up and an editor searches a work at a publisher that needs the model
- **THEN** no request is sent, and the search is shown as failed because of the daily limit

#### Scenario: Share for people
- **WHEN** the automatic search has used four fifths of the day's requests
- **THEN** it asks the model no more, and a search started by an editor still does

#### Scenario: Model not reachable
- **WHEN** three searches of the daily run in a row fail because the model does not answer
- **THEN** the run stops for this publisher, and the works not searched stay due

#### Scenario: Input cut
- **WHEN** the model's server reports that it read far less than was sent
- **THEN** the answer is not used, and the reason shown is that the model's context is too small

### Requirement: Pages reserved from text and data mining
The system SHALL NOT give a page to a language model if its publisher reserves text and data mining for it with the TDM Reservation Protocol: in the header of the answer, in the page or in `/.well-known/tdmrep.json`. While that file cannot be read because of a server error, no page of the publisher SHALL be given to the model. Structured data MAY still be read.

#### Scenario: Reserved page
- **WHEN** a page without structured data is answered with the header `tdm-reservation: 1`
- **THEN** it is not given to the model, and the reason is shown

#### Scenario: Reserved by path
- **WHEN** the first rule in `tdmrep.json` that matches the path of a page reserves it
- **THEN** it is not given to the model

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

#### Scenario: Suggestion accepted
- **WHEN** an editor accepts the suggestion
- **THEN** the edition is linked and the chosen values are taken over as for other publishers

### Requirement: Terms of use for a language model
Changing a publisher to an adapter that uses a language model SHALL require a new confirmation of its terms of use. The confirmation SHALL name the model and the host that get the text of the pages.

#### Scenario: Confirmed for another adapter
- **WHEN** the terms of a publisher were confirmed for structured data and an admin changes it to the language model
- **THEN** it can only be activated after the terms were confirmed again
