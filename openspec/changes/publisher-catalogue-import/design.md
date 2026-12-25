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
- Finding a product by ISMN when its title differs: like the adapters for websites, products are found by title.
- The LLM extractor (`publisher-adapters-core-split`).

## Decisions

### What an adapter declares

`PublisherAdapter` gets one optional class attribute, `reads_catalogue: bool`, read with `getattr(adapter, "reads_catalogue", False)` and checked to be a bool in `loading._usable`; interface version 1 and existing plugins stay valid. True means: products come from the imported file. The form then has no rate limit and an optional website, no terms are confirmed, there is no daily limit, and the settings offer the import. Core code asks this attribute, never the adapter's name. `GET /publishers/adapters` returns it.

`PublisherAccess.client` builds the client accordingly: with `reads_catalogue`, `get` refuses every request (`not_queried`), whatever website is stored; without it, `catalogue()` refuses. An adapter can therefore not avoid the confirmation of terms and still query a site. Upload and import are refused (`no_catalogue_adapter`) for publishers whose adapter does not read a catalogue.

### Optional website

`Publisher.website` and `PublisherTest.website` become nullable. A publisher whose adapter queries its website needs one (`website`/`required`); an adapter that reads a catalogue gets `Origin | None` in `validate`. `PublisherPatch` tells "not given" from null, so that a website can be removed. The places that need the change: `service.create`, `update_publisher`, `start_test`; `values.validated_config`; `PublisherAccess.client`; the schemas and the row of the stream; in the client `PublisherEditor`, `PublisherSettings`, `PublisherActivation` and `obstacle()`.

Profiles keep their required website, also for this adapter; comparing one with a publisher whose website was removed shows it as a change like any other.

Product links are checked against the website when products are read, not only at the import, so that a changed website never shows links of the old one. Without a website, links are dropped.

### Reaching the products

`PublisherClient.catalogue(query, limit) -> list[Hit]` reads the visible products of its own publisher (`publishers/catalogue.py`). The adapter `catalogue_file` has no configuration fields and only calls it. The client notes the time of the import as the time read, so that `Publication.fetched_at` is the age of the data. `Hit.excerpts` holds the text of the cell per field.

Alternative considered: giving adapters a database session. Rejected: plugins would get it too.

### What a product is recognised by

Rows of a file rarely have links, an archive's number may be a box holding several pieces, and a simple list has neither. `Hit` gets an optional `key`, set only by `catalogue()`; `editions.product_key` uses it if present. It is the hash of the order number with the folded title, else of the ISMN, else of the folded title with the folded persons. A row that gives the same key again is a duplicate; the first one counts. A corrected title or name gives a new product.

`editions._find` looks for a hit with a key by this key only: among the publisher's own publications, then among those kept from a deleted publisher **with the same folded name**. The lookup by order number alone stays for websites. An edition found earlier on the publisher's website is found by order number and folded title, so that a publisher can change from website to file.

### Tables (migration 0030)

- `publisher_catalogues`: `publisher_id` (key, cascade), `generation` (visible, null before the first import), `pending_generation`, `job_id`, `code` (why the last import failed), `file_name`, `columns_json`, `report_json`, `products`, `imported_at`, `imported_by`.
- `catalogue_products`: `id`, `publisher_id` (cascade), `generation`, `position`, `title_key`, `last_names` (folded, separated by spaces), `hit_json`. Index on (`publisher_id`, `generation`, `title_key`); on PostgreSQL a trigram index on `title_key` like that of `search_terms`.

`title_key` holds the sorted `matching.title_words`, the form `similar_titles` compares. Only the assigned columns are stored. The rows are part of no stream and write no change entries; the import does (`publisher`).

**`publishers` must not be rebuilt on SQLite**: Alembic's batch mode drops the table, and with `foreign_keys=ON` that deletes or detaches every row that refers to it. The migration adds a nullable column, copies, drops the old one and renames, in both directions. It is verified with existing tests, pages, searches, profiles and editions.

### Upload and preview

1. `POST /publishers/{id}/catalogue/files?name=…` takes the raw body (at most 20 MB) into the staging folder and returns an upload ID. The upload belongs to this publisher.
2. `GET /publishers/{id}/catalogue/files/{upload}?sheet=&heading_row=` returns the sheets, the first 20 rows, and the suggested or given heading row with suggested columns; also after the admin chose another sheet.
3. `POST /publishers/{id}/catalogue/import` takes upload, sheet, heading row and columns and starts the job `publisher_catalogue_import`. While `jobs.is_unfinished(job_id)` holds, a second one is refused (`import_running`).

The file is deleted after the import and with the publisher; uploads older than a day are deleted unless an unfinished job needs them. A missing file ends the job as `upload_missing`: several server processes have to share the data folder, as for covers.

### Reading a file

By content, not by name: a ZIP container with a workbook is `.xlsx`; other known signatures (`.xls` and encrypted `.xlsx`, PDF), a ZIP without a workbook, and text with NUL characters are refused (`unsupported_file`). CSV: UTF-8 with or without BOM, UTF-16 with BOM, else Windows-1252 with undefined bytes replaced, decided on the whole file; separator `;`, `,` or tab, the one that gives the most equal column counts over the first rows.

`.xlsx` with openpyxl: `read_only`, `data_only` (no formula is calculated), `reset_dimensions()` because the declared size is not trusted, defusedxml installed (PSF license). Before opening, the unpacked sizes in the container are summed: at most 200 MB, and 50 MB for shared strings and styles, which are held in memory. At most 100,000 rows that are not empty and 100 columns. A file beyond a limit is refused as a whole. Preview and import both read in a thread.

**Columns.** Fields are those of `Hit`. Headings are compared folded with a list of German and English names. The suggested heading row is the one of the first 20 with the most known names. An assignment is field → folded heading with its occurrence (for repeated headings); an empty heading is addressed by its position. The assignment of the last import wins if all its headings are present. Only the title is required. A file without a heading row is refused with the advice to add one.

**Values** go through `adapters/normalize.py`; NUL characters are removed. Several persons in a cell are separated at `;`, `/`, `&` and line breaks, not at commas (`de Haan, Jacob`). A duration typed as `5:30` is stored by Excel as five and a half hours and exported as `05:30:00`: a cell of type time, `timedelta` or `datetime`, or a text `h:mm:00`, of at least one hour without seconds is read as minutes and seconds. A date in a column that is no date (a grade `2-3`) is dropped. Numbers lose a trailing `.0`.

The report counts rows taken over, `no_title` and `duplicate`, with the first 20 row numbers each, never contents. An import without any product fails (`no_products`).

### The import job

One item. Every run writes a new `pending_generation` into the catalogue row and its products under it in batches of 1,000, checking `ctx.cancelled()` between them. The **switch** is one transaction under the lock of the publisher: only if `job_id` and `pending_generation` are still this run's, the job is not cancelled and the adapter still reads a catalogue. It makes the generation visible, writes file name, columns, report and time, and does what follows an import (below). A run that lost its lease meanwhile fails this condition and deletes only its own rows. A run that finds its job already switched ends as done. File name and columns of a running import are in the job's parameters, so a failed one changes nothing that the next comparison uses. Rows of other generations are deleted after the switch.

A cancelled job is handled with `jobs.on_cancelled`; an `IntegrityError` means the publisher was deleted. The handler catches every exception and reports a code: messages may contain contents of cells, and neither they nor rows are logged.

### Searching

With the query's `title_key`: PostgreSQL takes rows with `title_key % :key` (trigram index, `pg_trgm.similarity_threshold` 0.3 set with `SET LOCAL`), SQLite those with `similarity()` of at least 0.3; both only with a length between 0.81 and 1.24 times that of the key, which a ratio of 0.9 implies. Order: equal keys, a last name equal to the queried one, similarity, position; the first `limit` are returned. `matching.match` decides as for every hit; hits are always complete. The second, wider query of `matching.queries` finds nothing more in a catalogue, so the adapter ignores the person as a condition and the search ends after the first query.

In a measurement over 100,000 generated pairs of titles that agree at 0.9, about 5 % had a trigram similarity below 0.5 and none below 0.3; the lowest were single words with two differing letters (0.33). A rare one below 0.3 is not found. `db/trigrams.py` pads only the ends of a text; it is extended to pad each word as pg_trgm does, which leaves single words as they are.

### After an import

In the transaction of the switch:

1. Undecided suggestions of this publisher are closed (`review.close_source`, `source_changed`): their values may be outdated or come from a wrong column. Rejected ones stay rejected.
2. All its search results become due, also those of works whose suggestions were closed.
3. If the assignment (field → heading) differs from the last one, `config_version` is raised and the publisher becomes inactive until a test search succeeds. Sheet name and heading row do not count.
4. If it is active, a search of the whole catalogue is started; after a change of the assignment, the activation starts it.

An edition whose product is missing in the new file stays: the piece may still be in the cupboard.

**The search of a whole catalogue** is a job of its own type, `publisher_file_search`, also used by the daily run for these publishers. Each item takes the next 50 due works, as `works_fetch` does, so it carries no list of works and has no upper limit. It is started in `searching` (which `service` must not import), under the lock of the publisher, after stopping an unfinished `catalogue_job_id`; `start_catalogue` takes the same lock, so two processes cannot start two. Works due are the arranged works, and works with a closed suggestion.

`search_work` notes the generation it reads. `store_match` stores nothing if it changed, and `record` then sets `next_at` to now instead of in 90 days, so that a search overlapping an import is repeated.

### Test and activation

The test search runs unchanged, without requests. Without a visible generation it is refused (`no_catalogue`). `activate` asks for terms only if the adapter does not read a catalogue. Changing to a website adapter goes through the normal gate; a confirmation given earlier for the same website still counts. Changing the adapter type away keeps the catalogue; deleting the publisher deletes it and stops an import.

### Client

A publisher of this type shows a "Catalogue" section: file, number of products, date, result of the last import, "Import a file". The assignment is a dialog: sheet, heading row, one selection per field, and the first rows as a preview that follows the selection. All cells are shown as text. The activation view shows no terms and says when a file is missing.

### Progressive loading

The preview has at most 20 rows. The catalogue is never sent to the client.

## Risks / Trade-offs

- [A hostile file] → admins only; limits on size, unpacked size, rows and columns; defusedxml; no contents in logs or job messages.
- [Wrong assignment fills the review list with nonsense] → preview, test search before activation, and the next import closes what is undecided.
- [Deferred suggestions are open again after an import] → accepted: their values may have changed.
- [SQLite compares every title] → meant for small installations and tests; the length limit keeps it usable. The 200 ms budget holds for PostgreSQL.

## Migration Plan

Migration 0030 as described above. The downgrade deactivates publishers without a website and gives them `https://invalid.invalid/`, which cannot be reached.
