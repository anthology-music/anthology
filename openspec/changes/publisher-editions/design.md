# Design

## Context

`publisher-registry` brought the registry, the adapters (`search(client, config, query, limit) -> list[Hit]`), `PublisherClient` (rate limit, robots.txt, stored pages, `Wait`) and the test search. `works` has works, persons, credits and relations; `review` has typed entries with handlers. The maintainer's decisions are in `docs/agent-notes.md`.

## Goals / Non-Goals

**Goals:** arrangements and medleys get editions, arrangers, originals and grades from publishers' catalogues, with a person deciding unless an identifier confirms the product.

**Non-Goals:** suggesting new works (issue #72); contents of a medley (pages name them too irregularly); lyricists; sheet music, prices and availability; the LLM extractor, profiles and CSV import (`publisher-adapters-core-split`).

## Decisions

### Ownership

`publishers` owns publications, their links to works, the searches and the review handler. It calls `works.service`; `works` never imports `publishers`. When a work is deleted, a change listener of `publishers` (`core.changes.add_change_listener`, as playlists do for tracks) removes its links and searches and closes its entries before the commit. The routes below `/works/{id}` are in `publishers/api.py`.

New in `works.service`, without mentioning publishers:

- `find_persons(session, name)`: persons whose folded name equals the folded name (`Haan, Jacob de` is read as `Jacob de Haan`).
- `find_works(session, title, types)`: works whose folded, bracket-free title is equal, with their credits.
- `fill_empty(session, work_id, fields, *, user_id, source)`: writes only fields that are empty and that no person cleared (a provenance row by people with an empty value counts as set), records provenance with `source` and an audit row, and returns what it wrote. For a decision the source is `REVIEW` with the deciding user, for a confirmed hit `PUBLISHER` without a user.

### Tables (migration 0028)

- `publications`: `id`, `publisher_id` (null after the publisher is deleted), `publisher_name`, `product_key`, `title`, `composer`, `arrangers_json`, `original_title`, `instrumentation`, `grade`, `duration_sec`, `order_number`, `ismn`, `iswc`, `link`, `fetched_at`. Unique: `(publisher_id, product_key)`; index on `ismn`.
- `publication_works`: `publication_id`, `work_id` (cascade), `state` (`linked`, `unlinked`), `origin` (`identifier`, `review`), `created_at`; primary key of both IDs. `unlinked` remembers a removal, so that no search links or suggests it again.
- `publisher_searches`: `publisher_id`, `work_id` (both cascade), `searched_at`, `config_version`, `outcome` (`found`, `nothing_found`, `failed`), `code`, `matches`, `next_at`; primary key of both IDs, index on `(publisher_id, next_at)`.
- `review_items`/`review_counters`: check constraints with `work_assignment` and `publisher`. `search_documents`: column `publisher`.

`product_key` is the hash of the product link, else of the order number, else of the ISMN. A hit with none of them cannot be recognised again and is not used. A hit whose link is new but whose order number belongs to a publication of the same publisher updates that publication. Only matching products are stored; other hits are discarded.

The publication's composer is the first one the page names; a product has one composer and any number of arrangers.

### Query and matching

The first query is the title without bracketed additions plus the last name of the first arranger, else of the first composer; if it finds nothing, the title alone is queried. `limit` is 5.

`publishers/matching.py` is a pure function `match(work, hit) -> Match | None`, on folded texts (`search.normalize.fold`):

1. **Kind:** a plain original (type `original`, no arranger) never matches a hit that names an arranger or an original title.
2. **Persons:** if both sides name arrangers, at least one must be equal; if both name composers, at least one must be equal. A medley is exempt from the rule for composers, because pages name its compiler or one of many. Persons are equal when their last names are equal and their first names do not contradict each other (`J.` and `Jacob` agree).
3. **Confirmed:** the ISWCs are equal, or the hit's ISMN is that of an edition linked to the work. The title is not compared.
4. **Title:** equal without bracketed additions and leading articles, or a `difflib` ratio of the sorted words of at least 0.9; numbers in the titles must be the same ("Suite Nr. 1" is not "Suite Nr. 2").
5. **Confidence:** high if the title is equal and a person agrees, otherwise medium.

### After a match

One transaction per hit: store or update the publication, then

- already linked: only the publication's data are updated; nothing is suggested again;
- unlinked by a person: nothing;
- confirmed: link (`identifier`), `works.fill_empty` with source `PUBLISHER`; if credits or an original are missing, an entry with only these;
- otherwise: one entry with the link, the empty fields, the missing credits and the original.

The entry (`review.service.propose`, origin `publisher`, subject the work) has the suppression key `work:<id>|publisher:<id>|product:<product_key>`, so a rejection holds for this product and work only. The group column `source` holds the publisher's ID; the existing filter `source` of the review list then selects one publisher, also for bulk decisions.

- **Proposal:** publication ID, `link` (false if already linked), `fields`, `credits` (`role`, `name`, `person_id` or null for a new person), `original` (`title`, `work_id` or null for a new work, `composer` with `person_id` or null).
- **Evidence:** publisher, product link, the excerpts per field.
- **Persons:** exactly one person with this name: that person; none or several: a new person, and with several the entry says so.
- **Credits:** arrangers the work does not have; the composer only if the work has none.
- **Original:** only for arrangements and adaptations without one, and only if the page names it. Exactly one matching original in the library (title equal, composers not contradicting): that work. None: a new one. Several: none is proposed.

### Deciding

`WorkAssignmentHandler` in `publishers/review.py`. `still_applies` returns `subject_gone` (work or publication deleted) or `source_changed` (the link was made or removed by someone else meanwhile). `apply` on accept, in the decision's transaction: link (`review`), `fill_empty` with the entry's fields (values set meanwhile stay), add the credits and the original. A person or original to be created is looked up again first, so that two entries accepted one after the other create it once; a person merged or deleted meanwhile is looked up by name. If the original would close a cycle, the entry becomes obsolete (`cycle`). Rejecting a suggestion for a confirmed product keeps the link and only refuses the additions.

Accepting is all or nothing; single values are corrected on the work page afterwards.

### Jobs

Both use one function `search_work(publisher, work)`, which returns the outcome or lets `Wait`/`Overloaded` end the item with `wait_seconds`; stored pages make the repetition cheap.

- `publisher_search` (manual): one item per active publisher; interactive priority class; title with the work's title. While one for the same work is unfinished, the running one is returned (conditional insert as for test searches).
- `publisher_catalogue` (automatic): one job per active publisher, scheduled daily at 05:00, only if none is unfinished for this publisher. Every item takes the next due work, at most 200 per job. Due: type arrangement, medley or adaptation, or an arranger credit, and no row in `publisher_searches`, `next_at` passed, or a row with an older `config_version`; never searched ones first. `next_at` is 90 days after a search, one day after a failure. After three failures in a row the job ends its remaining items as skipped, and the works stay due.

A publisher that is deactivated, changed or deleted while a job runs ends the items with this reason. One job per publisher keeps a slow publisher from holding up the others, since a waiting item puts its whole job back.

### Streams and API

- `publishers.editions` (`work_id`; everyone): the linked publications by publisher name and title. Entity `work_edition`, scope shared.
- `publishers.searches` (`work_id`; editors and admins): one row per active publisher with the last outcome, its time and the running job. It is empty without an active publisher; then the client offers no search. This way editors learn nothing else about the registry, which stays with admins.
- `POST /works/{id}/publisher-search` → 202 with the job ID, 409 `no_active_publisher`; `DELETE`/`PUT /works/{id}/editions/{publication_id}` (unlink; undo of an unlink, 404 if there never was a link). Editors and admins.

### Search

`search_documents.publisher` holds the folded names of the publishers of a work's editions (`_work_docs`); links, publications and the deletion of a publisher report the works through `search.index.works_changed`. `publisher` moves from `LATER_FIELDS` to the work filters; `index.VERSION` is raised.

### Client

Work page: section "Editions" (hidden while empty) and, for editors with a non-empty `publishers.searches`, "Search publishers" with the outcomes; unlinking offers "Undo". Review list: row and detail of `work_assignment` with current and proposed values, "exists"/"new" at persons and the original, the excerpts and the product link (http(s) only, `noopener noreferrer`); filter by publisher. Search: filter chip `publisher`. The delete dialog of a publisher says that editions stay.

### Progressive loading

The two streams follow the conventions (keyset keys, chunks, deltas); an average work has a handful of rows. The automatic job reads one due work per item over an index, never a full list. The search filter uses the search documents, no join at query time.

## Risks / Trade-offs

- [Wrong matches of common titles] → contradicting persons exclude a hit, everything without an identifier is reviewed.
- [An ISMN printed on the wrong product page] → only the link and empty fields are written automatically, and both can be undone on the work page.
- [A large library needs weeks for the first round] → 200 works per day and publisher are deliberate; the manual search is always possible.
- [Publishers change product addresses] → recognised by order number; otherwise the product appears once more as a suggestion.
