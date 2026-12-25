# Design

## Context

Adapters (interface version 1) turn a query into hits and reach the outside only through `PublisherClient`. Searching, matching, suggestions, editions, the test search and the activation gate are independent of the adapter. A publisher has a website (`NOT NULL`), which is the origin all requests are bound to. See proposal.md for the motivation; the mockup `docs/design/mockups/Einstellungen-Server.html` shows a band's own archive as such a publisher.

## Goals / Non-Goals

**Goals:** products from a file go the same way as products from a website; no special case for one adapter type outside its adapter, the client and the import.

**Non-Goals:**
- `.xls`, `.ods`, PDF price lists; fetching a file from an address on a schedule.
- Browsing the catalogue, or creating works from it (issue #72 covers new works).
- A website adapter and a catalogue for the same publisher at the same time.
- Column assignments in publisher profiles; prices and stock.
- The LLM extractor (`publisher-adapters-core-split`).

## Decisions

### What an adapter declares

`PublisherAdapter` gets one optional class attribute, `queries_website: bool` (read with `getattr(adapter, "queries_website", True)`, so interface version 1 and existing plugins stay valid). `False` means: no website and no rate limit in the form, no confirmation of terms, no limit per day. Core code asks this attribute, never the adapter's name. `GET /publishers/adapters` returns it.

`Publisher.website` becomes nullable. A publisher whose adapter queries its website needs one (`website`/`required`); for the others an entered website is stored and used only to check product links; without one, links from the file are dropped, because no origin can be checked. `validate` receives `Origin | None`; adapters that query the website never see `None`. `PublisherClient` without a website refuses every request (`other_origin`), so the network protection does not depend on the adapter.

### Reaching the products

`PublisherClient.catalogue(query, limit) -> list[Hit]` reads the imported products of its own publisher (`publishers/catalogue.py`). The adapter `catalogue_file` (`adapters/catalogue_file.py`) has no configuration fields and only calls it; it stays free of database access like the other adapters. The client notes the time of the import as the time read, so that `Publication.fetched_at` is the age of the data.

Alternative considered: giving adapters a database session. Rejected: plugins would get it too.

### Tables (migration 0030)

- `publisher_catalogues`: `publisher_id` (key, cascade), `generation` (the visible import, UUID, null before the first), `file_name`, `columns_json` (heading → field, with sheet name and heading row), `imported_at`, `imported_by`, `products`, `report_json`, `job_id`, `state` (`running`, `ok`, `failed`), `code`.
- `catalogue_products`: `id`, `publisher_id` (cascade), `generation`, `position`, `title_key`, `hit_json`. Index on (`publisher_id`, `generation`, `title_key`); on PostgreSQL a trigram index on `title_key` like that of `search_terms`.

`title_key` holds the sorted `matching.title_words`, the form `similar_titles` compares. Only the assigned columns are stored. The rows are not part of any stream and write no change entries; the import itself does (`publisher`).

### Import

1. `POST /publishers/{id}/catalogue/files` takes the raw body (at most 20 MB, like a cover upload) into the staging folder and answers with an upload ID, the sheets, the first 20 rows, the suggested heading row and the suggested columns. Uploads not imported within a day are deleted.
2. `POST /publishers/{id}/catalogue/import` takes upload ID, sheet, heading row and columns and starts the job `publisher_catalogue_import`; a second one while it is running is refused (`import_running`).
3. The job reads the file in a thread, writes products in batches of 1,000 under a new generation and switches the visible generation in the transaction that writes the report. Old and unfinished generations are deleted afterwards. A crash starts the item again with a new generation; a failed or cancelled import leaves the previous catalogue visible.

The job title names the publisher only. Rows are never logged.

**Reading.** Type by content: a ZIP container is `.xlsx`, else text. CSV: UTF-8 (with or without BOM), UTF-16 with BOM, else Windows-1252; separator `;`, `,` or tab, the one that gives the most equal column counts over the first rows. `.xlsx`: openpyxl, read-only, values only (no formulas are calculated, no macros or external links are read). Before opening, the unpacked size of the container's parts is summed (at most 200 MB), against archive bombs. At most 100,000 rows and 100 columns; more is refused as a whole, never cut silently.

**Columns.** Fields: those of `Hit`. Headings are compared folded with a list of German and English names (`Titel`, `Komponist`, `Arrangeur`, `Bearbeiter`, `Bestellnummer`, `Artikelnummer`, `Schwierigkeitsgrad`, …). The suggested heading row is the one of the first 20 with the most known names. The remembered assignment wins if its headings are all present. Required: the title and at least one of product link, order number and ISMN, because a product is recognised again by them. A field takes one column.

**Values** go through `adapters/normalize.py` as for pages. A cell with several persons is split at `;`, `/`, `&` and line breaks, not at commas (`de Haan, Jacob`). Excel time cells: `5:30` is stored by Excel as five hours thirty; a time of at least one hour without seconds is read as minutes and seconds. Numbers lose a trailing `.0`.

**Rows not taken over** are counted per reason: `no_title`, `not_recognisable` (none of the three), `duplicate` (the same product key again; the first row counts). The report gives the first 20 row numbers per reason, not the contents. An import without any product fails (`no_products`) and changes nothing.

### Searching

Candidates are the products of the visible generation whose `title_key` equals that of the query, then those with `similarity(title_key, …)` of at least 0.5 (pg_trgm; on SQLite the function of `db/trigrams.py`), at most 200, ordered by equality, by whether a person of the product has the queried last name, by similarity and by position. The adapter returns the first `limit`. `matching.match` decides as for every other hit. Products carry everything the file has, so hits are always complete.

### After an import

- The same column assignment as before: the publisher stays active and its configuration version stays. All its stored search results become due (`next_at` = now).
- Another assignment changes what the hits are: the configuration version is raised, which deactivates the publisher until a test search succeeds, as after any change of the configuration.
- Active publisher after an import, or a publisher activated whose adapter does not query a website: `searching.start_catalogue` runs at once for this publisher. `DUE_LIMIT` applies to publishers that are queried; without website the job covers up to 5,000 works, and the daily run takes the rest.

An older catalogue's editions are not removed: a product that is missing in the new file may still be in the band's cupboard. Found again, they are updated like others.

### Test and activation

The test search runs unchanged; its list of requests is empty. Before the first import it is refused (`no_catalogue`). `activate` does not need the terms when `queries_website` is false. Switching such a publisher to a website adapter goes through the normal gate, including the terms.

Changing the adapter type away keeps the catalogue; deleting the publisher deletes it.

### Client

The publisher form shows website (optional) and hides the rate limit for such an adapter. A saved publisher shows a "Catalogue" section: file, number of products, date, the result of the last import, and "Import a file". The assignment is a dialog: sheet, heading row, one selection per field, and the first rows as a preview that follows the selection. All cells are shown as text.

### Progressive loading

The preview has at most 20 rows. The catalogue is never sent to the client.

## Risks / Trade-offs

- [A hostile file] → admins only, limits on size, unpacked size, rows and columns; expat of the standard library limits entity expansion; reading happens in a job, not in a request, except for the first rows.
- [Wrong assignment fills the review list with nonsense] → preview, test search before activation, and suggestions are decided by people. An identifier in the wrong column rarely has a valid check digit (ISMN).
- [Similar titles under the threshold are missed] → 0.5 is far below the 0.9 that matching needs; a test compares both over generated titles.
- [Many suggestions at once after a first import] → suggestions can be filtered by publisher and decided together.

## Migration Plan

Migration 0030 adds the tables and makes the website nullable. The downgrade gives publishers without a website an unreachable one (`https://invalid.invalid/`) and deactivates them.
