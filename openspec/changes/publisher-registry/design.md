# Design

## Context

`server/anthology/publishers/` is empty. ADR 0011 discovers adapters via entry points; `playback/outputs/registry.py` is the existing example. `metadata_lookup` has a request schedule in the database that keeps a rate limit across server processes, but with a fixed table of targets. Job items can wait without holding a slot (`ItemResult.wait_seconds`).

The draft `publishers-core` was split: this change contains everything up to an activated publisher, `publisher-editions` everything that touches works, the review list and the search.

## Goals / Non-Goals

**Goals:**
- An admin registers a publisher with a generic adapter, tests it and activates it, without code.
- Every request to a publisher follows its robots.txt and rate limit, and cannot be used to reach the operator's network.

**Non-Goals:**
- Searching works, publications, suggestions, the search filter (`publisher-editions`).
- Profiles, code plugins, the plugin volume, CSV/Excel import (`publisher-adapters-core-split`) and the LLM extractor.
- Any login at a publisher's site.

## Decisions

### Module and adapter interface

`publishers` depends on `jobs`, `users`, `sync`, `core` and the text folding of `search.normalize`; no other domain imports it.

```python
class PublisherAdapter(Protocol):
    interface_version: ClassVar[int]        # 1
    fields: ClassVar[Sequence[ConfigField]] # name, kind (url_template | selector | integer), required, default
    def validate(self, config: dict, website: Origin) -> dict       # raises ConfigError(field, reason)
    async def search(self, client: PublisherClient, config: dict, query: Query, limit: int) -> list[Hit]
```

- `load_adapters()` reads the entry point group `anthology.publishers`. An adapter that fails to load or has another interface version is logged and left out.
- `fields` drives the form in the client: it shows one input per field, with a translated label for the fields it knows and the field name otherwise. A later plugin needs no client change.
- `Query` has a title and an optional person. `Hit` has title, composers, arrangers, original title, instrumentation, grade, duration, order number, ISMN, ISWC, product link and an excerpt per field.
- `adapter_type` is a plain string (the entry point name), because plugins bring their own.
- `PublisherClient` is the only way to the network; adapters get no HTTP library.

### Generic adapters

- **`structured_data`:** `search_url` (with `{query}`, URL-encoded), `result_link` (selector of the product links; empty: the links of a JSON-LD `ItemList`). Product pages are read for JSON-LD (`Product`, `MusicComposition`, `CreativeWork`, also inside `@graph`, in `about` and in `mainEntity`) and microdata of the same types and properties. The first filled property counts:

  | Hit field | Properties |
  |---|---|
  | title | `name` |
  | composers | `composer`, else `author` (names of persons, or text) |
  | arrangers | `arranger`, `contributor` with `roleName` or `jobTitle` containing "arrang" or "bearb" |
  | original title | `isBasedOn.name`, `exampleOfWork.name` |
  | instrumentation | `musicalInstrumentation`, else `additionalProperty` named "instrumentation" or "Besetzung" |
  | grade | `educationalLevel`, else `additionalProperty` named "grade", "difficulty" or "Schwierigkeitsgrad" |
  | duration | `duration`, else `timeRequired` |
  | order number | `sku`, else `mpn`, else `productID` |
  | ISMN | the first valid ISMN in `ismn`, `gtin13`, `gtin`, `isbn`, `identifier` |
  | ISWC | `iswcCode` |
  | product link | `url`, else the address of the page |

- **`html_selectors`:** `search_url`, `item` (one result), a selector relative to the item per field, and optional `detail_<field>` selectors for the product page. The fields are `title`, `composer`, `arranger`, `original`, `instrumentation`, `grade`, `duration`, `order_number`, `ismn`, `iswc` and `link`; `title` is required. A selector takes the text of the element, `selector@attribute` an attribute; for `link` the address (`href`) is the default. For `composer` and `arranger` every matching element is a person, for the other fields the first match counts. Values of the product page only fill fields the result list left empty.
- **`limit`** is the number of hits looked at, in the order of the page, and so also the highest number of product pages.
- **Validation:** refuses a template without `{query}`, a URL outside the website's origin, selectors that do not parse, more than 300 characters per selector and unknown fields.
- **Normalisation:** grade as text, duration in seconds (ISO 8601, `5:30`, `5'30"`), ISMN as 13 digits with a valid check digit (also from the old form `M-…`), otherwise left out. Text fields are cut at 500 characters. A product link that is not http(s) on the website's origin is dropped, so a page can never plant a script link.
- **Parsing:** `beautifulsoup4` with the standard library's `html.parser`, also for XHTML; no XML parser, so no entities. It runs in a thread, with a page limit of 1 MB. The charset of the HTTP header is passed to the parser. Broken JSON-LD and pages nested too deeply (`RecursionError`) count as "no data".

`lxml` was rejected: its wheels bundle native libraries whose license notices we would have to track, and speed does not matter at a few pages per minute.

### Request slots in `core`

`Schedule` and its table move from `metadata_lookup` to `core/request_slots.py`, with the interval as an argument; `metadata_lookup` passes its rates and keeps its behavior and its `Turns`. New:

- `try_reserve(target, interval) -> float`: reserves the slot if it is free and returns 0, otherwise the seconds until it is free, without reserving or sleeping.
- `forget(target)`: removes the row (a deleted publisher).

The table keeps its name; `target` grows from 32 to 64 characters for `publisher:<uuid>`.

### `PublisherClient`

`get(url)` returns a page or raises one of `RobotsDisallowed`, `Refused(reason)`, `NotMetadata`, `TooLarge`, `Overloaded(seconds)`, `Failed(reason)`, `Wait(seconds)`.

**Every outcome is stored**, not only pages, because a job item that waited for its slot starts again from the beginning: without it, a redirect or an unusable page would be requested again on every run. Pages and redirects are kept for 30 days, refusals and failures for one hour. A stored outcome is answered again without a request; the caller can ask to ignore outcomes from before a point in time. `Wait` and `Overloaded` are not stored, also not for robots.txt: the moved slot already keeps every process away, and the address is requested again after the pause.

Steps:

1. **Origin.** Scheme, host and port must equal the website's; the only difference allowed is http → https on default ports, and `www.` with or without. URLs with user info are refused.
2. **Stored outcome.** If there is a valid one, it answers without any request, also without robots.txt.
3. **robots.txt** of the origin that is requested (so `www.` and https each have their own), stored for 24 hours, fetched through steps 1, 4 and 5 and parsed with `protego` (wildcards, longest match). Following RFC 9309: a 4xx answer except 429 allows everything; a 5xx answer, a network failure or a refused redirect forbids everything for one hour; 429 and 503 are overload (step 7). Any content type is read as text, and only the first 500 KB are used. `Crawl-delay` counts if it is slower than the configured rate.
4. **Slot.** `try_reserve`; a busy slot raises `Wait`, and the job item returns `wait_seconds`. Nothing sleeps in a job slot. Every request takes a slot, also robots.txt and redirects.
5. **Request.** See the next section. At most three redirects (robots.txt: five), each checked from step 1.
6. **Response.** Only `text/html`, `application/xhtml+xml`, `application/json` and `application/ld+json`. The content type is checked before the body is read; the body is read as a stream and stopped at 1 MB of decoded bytes. The request asks for `Accept-Encoding: identity`, and an answer compressed anyway is refused.
7. **Overload.** 429 and 503 move the next slot for every process by `Retry-After` (seconds or HTTP date), at most 24 hours, or by 60 s without it, and raise `Overloaded`.

Requests carry `Anthology/<version> (<project URL>)`, no cookies and no referrer. Timeouts: 10 s to connect, 20 s in total (`asyncio.timeout`, because httpx has no limit for the whole request).

### Protection of the internal network

A check before httpx resolves the name again would leave a gap (DNS rebinding). So the client resolves the host itself, checks **every** address, and connects to the checked addresses in their order until one answers (containers often have no IPv6), within the connect timeout. The original name goes into the `Host` header, with the port if it is not the default one, and is the TLS server name (`sni_hostname`), so the certificate is still verified for the name. International names are converted to ASCII first. Connections are not kept alive: the pool would reuse one for another publisher at the same address, whose certificate was checked for the first name. It uses `trust_env=False`, because a proxy would resolve the name itself.

An address is allowed only if it is `is_global` and not multicast. IPv4 addresses inside IPv6 (mapped, 6to4, NAT64 `64:ff9b::/96`, Teredo) are unwrapped and checked as well.

`ANTHOLOGY_PUBLISHERS_PRIVATE_HOSTS` lists hosts (`host` or `host:port`, comma-separated) that may have internal addresses, for a catalogue in the intranet and for tests. Link-local addresses stay refused even then: cloud metadata services live there. Only the operator can set it, not an admin in the application, and there is no switch for all hosts.

The resolver is a parameter of the client, so tests can prove the rules without DNS.

### Test search

`POST /publishers/{id}/test` stores a new `publisher_tests` row and creates a job `publisher_test` (interactive priority, one item). It reads at most three product pages, which at the default rate of six requests per minute takes about 40 seconds. While a slot is busy the item waits without holding a job slot and starts again; outcomes since the start of the test are reused, older ones are ignored, except for robots.txt with its 24 hours. The list of requests is built from these outcomes, so a restart adds no line twice.

`publisher_tests` holds the last test per publisher: query, configuration version, job, start time, state (`running`, `ok`, `nothing_found`, `failed` with a code), hits with excerpts, and the requests (URL, status, cached, robots decision). A test is successful if at least one hit has a title.

- A second test while one is running returns the running one. The start is a conditional write, so two processes cannot start two.
- A test lasts at most ten minutes. If the next wait would go beyond that, it ends at once: with `overloaded` if the publisher asked for the pause, otherwise with `too_slow`. A test still `running` after its limit (for example because its job was paused) counts as `timeout` when it is read or started again, and its job is stopped.
- The handler stores `failed` for every unexpected error. Results are written only while the row is `running` and belongs to this job, so nothing overwrites a cancelled test.
- The start and the end of a test write a change entry of the publisher, so the list shows them live.
- If the configuration changed during the test, its result counts for the old version and does not allow activation. If the publisher was deleted, the item ends without a result. A cancelled job leaves the test as `failed` with `cancelled`.
- `job.items` is visible to every signed-in user, as are the titles of jobs, so titles and messages name the publisher and the outcome code, never the search term, a URL or a hit.
- In the request log, values of query parameters other than the search term are replaced by `…`, because a search URL may contain a key.

### Registry and activation

`publishers`: the fields of the diagram, `website` required, plus `config_version`, `terms_confirmed_by`, `terms_confirmed_at`. The name is unique through a second column with the folded name (`search.normalize.fold`), which also sorts the list. Rate limit: 1 to 60 per minute, default 6.

- `config_version` grows when the website, the adapter type or the adapter configuration changes. That deactivates the publisher and drops its stored outcomes. A changed origin of the website also removes the terms confirmation: other site, other terms.
- Activation locks the row and requires a loaded adapter, a successful test of the current `config_version` and the terms confirmation; otherwise `409` with `adapter_unavailable`, `test_required` or `terms_required`. The confirmation comes with the request or is already stored from an earlier activation.
- Changing name, country or rate limit keeps the publisher active. So does a repeated test that fails: the site may be down for a moment, and the admin sees the result in the list.
- Deleting removes the publisher with its test, cached pages and request slot. `publisher-editions` extends this for editions.
- Changes are audited with the user. For the adapter configuration only the names of the changed fields are recorded, because a value may contain a key.
- `last_queried_at` is written once per job, not per request.

### Cache

`publisher_pages` (publisher, SHA-256 of the URL, URL, outcome, status, redirect target, content type, compressed body if it is a page, robots decision, fetched and expiry time), deleted with its publisher. After every job that queries publishers, expired rows are removed, and the oldest ones while the bodies exceed 200 MB.

### API and stream

- `GET /publishers/adapters` (types with their fields), `POST /publishers`, `GET/PATCH/DELETE /publishers/{id}`, `GET/POST /publishers/{id}/test`, `POST /publishers/{id}/activate` (with `terms_confirmed`), `POST /publishers/{id}/deactivate`; admins only.
- An invalid configuration answers `422` with the field and the reason.
- Stream `publishers.list` (admins): name, country, website, adapter type, status (`active`, `inactive`, `unavailable`), rate limit, last query, state of the last test. Sorted by folded name and ID, keyset paging and deltas like every stream.

### Client

`client/src/features/publishers/`: a settings section for admins with the list and an editor (form from the adapter's fields, errors at their field), the test search with its progress, hits and requests, the terms checkbox and activate/deactivate. The adapter form explains why activation is not possible yet.

### Logging

httpx logs every URL at INFO, which would write keys in search URLs to the log. The server sets that logger to WARNING.

### Tests, end-to-end test and walkthrough

`tools/fake-publisher` is a small generated publisher site in the style of `tools/fake-source-service` (search page, product pages with JSON-LD, microdata and plain HTML, robots.txt, and switches for overload, redirects and wrong content types). Server tests run it on a local port; the end-to-end test and the walkthrough start it and allow it with `ANTHOLOGY_PUBLISHERS_PRIVATE_HOSTS`. No real publisher is contacted, and none is named in the repository.

### Progressive loading

`publishers.list` holds a handful of rows and still follows the stream conventions. The client loads test results on demand.

## Risks / Trade-offs

- [A publisher blocks search pages in robots.txt] → such a publisher cannot be used with these adapters; the test search says so. CSV/Excel import follows in `publisher-adapters-core-split`.
- [Sites change their markup] → the test search can be repeated at any time; profiles follow later.
- [Terms of use vary] → the admin confirms them per publisher; the manual says that the operator is responsible.
- [Server behind a mandatory proxy] → publishers cannot be reached; documented in the manual.
- [`html.parser` is slow on large pages] → 1 MB limit and a thread.
