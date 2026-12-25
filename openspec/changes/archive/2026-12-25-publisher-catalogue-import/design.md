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

Product links are checked against the website when products are read, not only at the import, and `update_publisher` removes links that no longer lead to the website from the publications of such a publisher (with change entries), so that no link of the old one stays. Undecided suggestions of such a publisher are closed as after an import (`source_changed`, `repeat` and due again), because their evidence holds a link; links in the stored result of its last test search are removed. Without a website, links are dropped.

### Reaching the products

`PublisherClient.catalogue(query, limit) -> list[Hit]` reads the visible products of its own publisher (`publishers/catalogue.py`). The adapter `catalogue_file` has no configuration fields and only calls it. The client notes the time of the import as the time read, so that `Publication.fetched_at` is the age of the data. `Hit.excerpts` holds the text of the cell per field.

Alternative considered: giving adapters a database session. Rejected: plugins would get it too.

### What a product is recognised by

Rows of a file rarely have links, an archive's number may be a box holding several pieces, and a simple list has neither. `Hit` gets an optional `key`, set only by `catalogue()`; `editions.product_key` uses it if present. It is the hash of order number, ISMN, title and persons, whatever of them the row has. They are compared in NFKC, casefolded and with single spaces, not with `search.normalize.fold`, which drops all non-Latin letters and would make different titles equal. A row that gives the same key again is a duplicate; the first one counts. The key is also a column of `catalogue_products`.

`editions._find` looks for a hit with a key:

1. by the key among the publisher's own publications;
2. else among its own publications with the same title (compared as above) whose order number is equal, or missing on one side while the persons are equal. Those whose key is in the visible catalogue are left out: they are another row. The result counts only if exactly one is left. This covers a corrected name, a column assigned later, and a publisher that changes from its website to a file;
3. else by the key among those kept from a deleted publisher with the same name (compared as above).

`store` writes the new key to what was found, and for a hit with a key **all** fields, including empty ones: a value removed from the file disappears from the edition. A corrected title gives a new product. The lookup by order number alone stays for websites.

### Tables (migration 0030)

- `publisher_catalogues`: `publisher_id` (key, cascade), `generation` (visible, null before the first import), `pending_generation`, `job_id`, `code` (why the last import failed), `file_name`, `columns_json`, `report_json`, `products`, `imported_at`, `imported_by`.
- `publisher_searches.repeat`: boolean, see After an import.
- `publications.title_hash`: hash of the title as identity compares it, so that a row is looked up by title through an index; filled by the migration.
- `catalogue_products`: `id`, `publisher_id` (cascade), `generation`, `position`, `title_key`, `product_key`, `last_names` (folded, separated by spaces), `hit_json`. Indexes on (`publisher_id`, `generation`, `title_key`) and (`publisher_id`, `generation`, `product_key`); on PostgreSQL a trigram index on `title_key` like that of `search_terms`.

`title_key` holds the sorted `matching.title_words`, the form `similar_titles` compares. Only the assigned columns are stored. The rows are part of no stream and write no change entries; the import does (`publisher`).

**`publishers` must not be rebuilt on SQLite**: Alembic's batch mode drops the table, and with `foreign_keys=ON` that deletes or detaches every row that refers to it. The migration adds a nullable column, copies, drops the old one and renames, in both directions. It is verified with existing tests, pages, searches, profiles and editions.

### Upload and preview

1. `POST /publishers/{id}/catalogue/files?name=…` takes the raw body (at most 20 MB) into the staging folder and returns an upload ID. The upload belongs to this publisher.
2. `GET /publishers/{id}/catalogue/files/{upload}?sheet=&heading_row=` returns the sheets, the first 20 rows, and the suggested or given heading row with suggested columns; also after the admin chose another sheet.
3. `POST /publishers/{id}/catalogue/import` takes upload, sheet, heading row and columns and starts the job `publisher_catalogue_import`. While `jobs.is_unfinished(job_id)` holds, a second one is refused (`import_running`).

The file is deleted after the import and with the publisher; uploads older than a day are deleted unless an unfinished job needs them. A missing file ends the job as `upload_missing`: several server processes have to share the data folder, as for covers.

### Reading a file

By content, not by name: a ZIP container with a workbook is `.xlsx`; other known signatures (`.xls` and encrypted `.xlsx`, PDF), a ZIP without a workbook, and text with NUL characters are refused (`unsupported_file`). CSV: UTF-8 with or without BOM, UTF-16 with BOM, else Windows-1252 with undefined bytes replaced, decided on the whole file; separator `;`, `,` or tab, the one that gives the most equal column counts over the first rows.

`.xlsx` with openpyxl: `read_only`, `data_only` (no formula is calculated), `reset_dimensions()` because the declared size is not trusted, defusedxml installed (PSF license). Before opening, the unpacked sizes in the container are summed: at most 200 MB, and 50 MB for the XML parts that are no worksheets (shared strings, styles and the like), which are held in memory. At most 100,000 rows that are not empty below the heading row, and 100 columns. A file beyond a limit is refused as a whole. Preview and import both read in a thread.

**Columns.** Fields are those of `Hit`. Headings are compared folded with a list of German and English names. The suggested heading row is the one of the first 20 with the most known names. An assignment is field → folded heading with its occurrence (for repeated headings); an empty heading is addressed by its position. The assignment of the last import wins if all its headings are present. Only the title is required. A file without a heading row is refused with the advice to add one.

**Values** go through `adapters/normalize.py`; NUL characters are removed. Several persons in a cell are separated at `;`, `/`, `&` and line breaks, not at commas (`de Haan, Jacob`). A duration typed as `5:30` is stored by Excel as five and a half hours and exported as `05:30:00`: a cell of type time, `timedelta` or `datetime`, or a text `h:mm:00`, of at least one hour without seconds is read as minutes and seconds. A date in a column that is no date (a grade `2-3`) is dropped. Numbers lose a trailing `.0`.

The report counts rows taken over, `no_title` and `duplicate`, with the first 20 row numbers each, never contents. An import without any product fails (`no_products`).

### The import job

One item. Every run writes a new `pending_generation` into the catalogue row and its products under it in batches of 1,000, checking `ctx.cancelled()` between them. The **switch** is one transaction that locks the publisher and then its own job (a new function of `jobs.service`): only if `job_id` and `pending_generation` are still this run's, the job is not cancelled and the adapter still reads a catalogue. It makes the generation visible, writes file name, columns, report and time, and does what follows an import (below). A run that lost its lease meanwhile fails this condition and deletes only its own rows. A run that finds its job already switched ends as done. File name and columns of a running import are in the job's parameters, so a failed one changes nothing that the next comparison uses. The switch clears `pending_generation`. Afterwards rows are deleted that belong neither to `generation` nor to `pending_generation`, compared in the deleting statement itself, so that an import started meanwhile keeps its rows.

A cancelled job is handled with `jobs.on_cancelled`; an `IntegrityError` means the publisher was deleted. The handler catches every exception and reports a code: messages may contain contents of cells, and neither they nor rows are logged.

### Searching

With the query's `title_key`: PostgreSQL takes rows with `title_key % :key` (trigram index, `pg_trgm.similarity_threshold` 0.3 set with `SET LOCAL`), SQLite those with `similarity()` of at least 0.3; both only with a length between 0.81 and 1.24 times that of the key, which a ratio of 0.9 implies. Order: equal keys, a last name equal to the queried one, similarity, position; the first `limit` are returned. `matching.match` decides as for every hit; hits are always complete. The person only affects the order, so the second, wider query of `matching.queries` would find nothing more: `search_work` uses only the first one if the adapter reads a catalogue.

In a measurement over 100,000 generated pairs of titles that agree at 0.9, about 5 % had a trigram similarity below 0.5 and none below 0.3; the lowest were single words with two differing letters (0.33). A rare one below 0.3 is not found. `db/trigrams.py` pads only the ends of a text; it is extended to pad each word as pg_trgm does, which leaves single words as they are.

### After an import

In the transaction of the switch:

1. Undecided suggestions of this publisher are closed (`review.close_source`, `source_changed`): their values may be outdated or come from a wrong column. Rejected ones stay rejected.
2. All its search results become due. For works with a closed suggestion or a linked edition of this publisher, `repeat` is set in `publisher_searches`.
3. If the assignment (field → heading) differs from the last one, `config_version` is raised and the publisher becomes inactive until a test search succeeds. Sheet name and heading row do not count.
4. If it is active, a search of the whole catalogue is started; after a change of the assignment, the activation starts it.

An edition whose product is missing in the new file stays: the piece may still be in the cupboard.

**The search of a whole catalogue** is a job of its own type, `publisher_file_search`, also used by the daily run for these publishers. Each item takes the next 50 due works, as `works_fetch` does, so it carries no list of works and has no upper limit. It is started in `searching` (which `service` must not import), under the lock of the publisher, after stopping an unfinished `catalogue_job_id`; `start_catalogue` takes the same lock, so two processes cannot start two. The number of items is fixed at the start; an item without due works ends as done, and one ends when the publisher was deactivated, changed or deleted (nothing is recorded then, and the same works would be taken again). `ctx.cancelled()` is checked before each work. A found or empty search is due again in 90 days and a failed one a day later, so the job always ends; what becomes due meanwhile waits for the daily run.

**Works that are not arrangements.** `due_works` takes arranged works or those with `repeat`, in all its branches. `record` clears `repeat` after a successful search of the visible generation and keeps it after a failure or a changed generation. A plain original with a suggestion or an edition is thus searched once per import, not every 90 days.

**Additions of confirmed products.** For a product linked by an identifier the open entry holds only credits and the original. With `repeat` set, `store_match` proposes them again for a confirmed match whose link exists (`propose(..., link=False)`); without it nothing changes, so credits a person removed do not come back at every search. Rejected entries suppress it as before.

`search_work` notes the generation it reads. `store_match` stores nothing if it changed, and `record` then sets `next_at` to now instead of in 90 days, so that a search overlapping an import is repeated.

### Lock order

The order in `server/AGENTS.md` becomes: publisher, own job, catalogue row, review entries, `work_counters`, work, `review_counters`, other jobs and `job_counters`. Three places change:

- The switch locks its own job before the catalogue row, as a cancellation does.
- `delete_publisher` closes suggestions first and stops jobs afterwards.
- `review._close` works in sets: one update, audit and change entries in batches, and the counters' differences summed and applied in the order of their keys. Today it updates the counters once per entry in the order of random IDs, which holds rows every decision needs for as long as thousands of entries take, and lets two imports block each other.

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
