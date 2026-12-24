# publishers Specification

## Purpose
Let admins register music publishers whose searches are used to determine titles, originals and arrangers of works automatically.

## Requirements

### Requirement: Publisher registry
Admins SHALL be able to add, configure, test, activate, deactivate and delete publishers with name, country, website, adapter type, adapter configuration and rate limit. A publisher whose adapter type is not available SHALL be shown as unavailable and SHALL NOT be queried.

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

### Requirement: Adapter types
The system SHALL support publisher adapters based on structured data (JSON-LD/microdata), configurable HTML selectors, code plugins, an LLM extractor and CSV/Excel catalogue import.

#### Scenario: Configurable adapter without code
- **WHEN** an admin enters a search URL template and CSS selectors
- **THEN** the publisher can be searched without writing code

### Requirement: LLM adapter safeguards
The LLM adapter SHALL fill a fixed schema, MUST leave fields empty that are not on the page, SHALL return a text excerpt as evidence for each field, and its results SHALL always become review candidates. Page content MUST be passed as data only and the model MUST NOT have tools.

#### Scenario: Evidence not on page
- **WHEN** the LLM returns an arranger whose evidence text is not found on the page
- **THEN** the field is discarded

### Requirement: Cost-aware fallback
The LLM adapter SHALL be used only when cheaper adapters return no result, and its results SHALL be cached.

#### Scenario: Structured data available
- **WHEN** a publisher page provides JSON-LD product data
- **THEN** the LLM adapter is not called

### Requirement: Fair use of publisher sites
The system SHALL respect each publisher's robots.txt, terms of use and configured rate limit, and SHALL query metadata only: HTML and JSON pages up to a size limit, no other files. It SHALL identify itself as Anthology, SHALL cache pages for 30 days, and SHALL pause for the time a publisher asks for when it reports overload, at most 24 hours. robots.txt SHALL be applied according to RFC 9309, including wildcards and the longest matching rule; while it cannot be read because of a server error, the publisher SHALL NOT be queried.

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
Publisher adapters SHALL be distributable as a separate optional package (`anthology-publishers`) discovered via entry points.

#### Scenario: Adapter package removed
- **WHEN** the publisher adapter package is uninstalled
- **THEN** the core application keeps working without publisher searches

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
A publisher SHALL only be activated after a successful test search with its current configuration and after an admin confirmed that the publisher's terms of use allow automated metadata queries; the confirmation SHALL be stored with user and time. Changing the website, the adapter type or the adapter configuration SHALL deactivate the publisher until a new test search succeeds; a website with another origin SHALL also need a new confirmation.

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
