# Proposal

## Why

Wind band arrangements and medleys rarely appear in MusicBrainz. The facts a band needs (arranger, original, instrumentation, grade, duration, order number) are in the publishers' catalogues. The `publishers` spec describes a registry and adapters, but nothing is implemented, and `publisher-adapters-core-split` (profiles, code plugins, CSV/Excel import) assumes a registry that does not exist yet.

This change builds the foundation: admins register publishers, and Anthology can query their sites safely and fairly. Searching works, suggestions and editions follow in `publisher-editions`, so this change alone has no effect on works yet.

## What Changes

- **Publisher registry** for admins: add, edit, delete, test, activate and deactivate publishers (name, country, website, adapter type, adapter configuration, rate limit).
- **Two generic adapters in the core**, discovered via the `anthology.publishers` entry point like any adapter:
  - **Structured data:** a search URL template; the product pages found through it are read for schema.org JSON-LD or microdata.
  - **HTML selectors:** a search URL template and CSS selectors for the results and their fields, optionally applied to the product page as well.
- **Fair use:** robots.txt is followed with wildcards and longest match (RFC 9309), the rate limit holds across all server processes, only metadata is fetched, pages are cached, and requests carry Anthology's user agent.
- **Protection of the internal network:** requests go only to the origin of the publisher's website and never to internal addresses, unless the operator allows a host in the server configuration.
- **Test search:** runs as a job, reads at most three product pages, and shows the extracted fields and the requests made.
- **Activation gate:** a successful test of the current configuration, and the admin's confirmation that the publisher's terms of use allow automated metadata queries.
- **Client:** publisher administration in the settings (admins). The user manual (both languages) and the walkthrough cover it with a generated publisher site.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `publishers`: "Publisher registry" and "Fair use of publisher sites" are extended; new requirements for the protection of the internal network, the generic adapters, the test search and the activation gate.

## Impact

- **Domains:** publishers (new module), metadata-lookup (its request schedule moves to `core`, no change of behavior).
- **Data model:** `Publisher` gains the configuration version and the terms confirmation; new `PublisherTest` (last test) and `PublisherPage` (stored answers). `lookup_schedule.target` becomes wider.
- **Migration:** `0027_publishers`.
- **API:** publisher administration under `/api/v1/publishers`; sync stream `publishers.list` (admins).
- **Configuration:** `ANTHOLOGY_PUBLISHERS_PRIVATE_HOSTS`.
- **Dependencies:** `beautifulsoup4` (MIT) with `soupsieve` (MIT) for HTML and CSS selectors, `protego` (BSD-3-Clause) for robots.txt.
- **Logging:** the server no longer logs the full URLs of outgoing requests at level INFO.
- **Non-functional requirements (2 s, 500,000 tracks):** none; publishers are few, and requests to them run in jobs.
