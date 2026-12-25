# Design

## Context

`publisher-registry` brought the registry, the adapters (`search(client, config, query, limit) -> list[Hit]`), `PublisherClient` (rate limit, robots.txt, stored pages, `Wait`) and the test search. `works` has works, persons, credits and relations; `review` has typed entries with handlers. The maintainer's decisions are in `docs/agent-notes.md`.

## Goals / Non-Goals

**Goals:** arrangements and medleys get editions, arrangers, originals and grades from publishers' catalogues, with a person deciding unless an identifier confirms the product.

**Non-Goals:** suggesting new works (issue #72); contents of a medley (pages name them too irregularly); lyricists; sheet music, prices and availability; the LLM extractor, profiles and CSV import (`publisher-adapters-core-split`).

## Decisions

### Ownership

`publishers` owns publications, their links to works, the searches and the review handler. It calls `works.service`; `works` never imports `publishers`. The routes below `/works/{id}` are in `publishers/api.py`.

New in `works.service`, without mentioning publishers:

- `on_deleted(hook)`: async hooks that `delete_work` calls in its transaction before the delete, like `library.service.on_identified`. `publishers` registers one that closes the entries (`review.service.close_subject`, `subject_gone`) and removes links and searches. A change listener cannot do this: it is synchronous.

- `find_persons(session, name)`: persons whose folded name equals the folded name (`Haan, Jacob de` is read as `Jacob de Haan`), over the new indexed column `persons.name_key`.
- `find_works(session, title, types)`: works whose folded, bracket-free title is equal, with their credits, over the new indexed column `works.title_key`. `works.service` maintains both columns with the same rules as the lookup ("Last, First", brackets) and cuts them to their length, because folding can make a text longer.
- `fill_empty(session, work_id, fields, *, user_id, source)`: writes only fields that are empty and that no person cleared (a provenance row by people with an empty value counts as set), records provenance with `source` and an audit row, and returns what it wrote. For a decision the source is `REVIEW` with the deciding user, for a confirmed hit `PUBLISHER` without a user. Values longer than the column are left out. Publishers pass instrumentation, grade and duration only, never the ISWC: a wrong one would confirm further products.
- `closes_cycle(session, source_id, target_id)`: the check of `add_relation` as a question.
- `touched(session, work_ids)`: records the works as changed, which updates their search documents, and open lists and searches follow.
- `lock_creation(session)`: locks the row `all` of `work_counters`, which `create_work` updates anyway. Whoever looks up a person or an original in order to create a missing one takes it first, so that two transactions do not both create it.

### Tables (migration 0028)

- `works.title_key`, `persons.name_key` (indexed, filled by the migration in batches), `publishers.catalogue_job_id`.
- `publications`: `id`, `publisher_id` (null after the publisher is deleted), `publisher_name`, `product_key`, `title`, `composer`, `arrangers_json`, `original_title`, `instrumentation`, `grade`, `duration_sec`, `order_number`, `ismn`, `iswc`, `link`, `fetched_at`. Unique: `(publisher_id, product_key)`; index on `ismn`.
- `publication_works`: `publication_id`, `work_id` (cascade), `state` (`linked`, `unlinked`, `rejected`), `origin` (`identifier`, `review`), `created_at`; primary key of both IDs. `unlinked` and `rejected` remember a person's decision: no search links or suggests the product for this work again, also not when an identifier confirms it later.
- `publisher_searches`: `publisher_id`, `work_id` (both cascade), `searched_at`, `config_version`, `outcome` (`found`, `nothing_found`, `failed`), `code`, `matches`, `next_at`, `job_id` (the running or last manual search), `started_at` (first attempt of the running search); all but the IDs are nullable, because a row can exist before anything was searched; primary key of both IDs, index on `(publisher_id, next_at)`.
- `review_items`/`review_counters`: check constraints with `work_assignment` and `publisher`. An index on `(status, type, group_source)`. `search_documents`: column `publisher`.
- Downgrade: delete the `work_assignment` rows of both review tables first; drop the column of `search_documents` with `op.drop_column`, because `batch_alter_table` rebuilds the table on SQLite and loses the full-text triggers.

`product_key` is the hash of the product link, else of the order number, else of the ISMN. A hit with none of them cannot be recognised again and is not used. A hit whose link is new but whose order number belongs to a publication of the same publisher updates that publication; so does a publication without a publisher (a deleted one that is registered again) with the same product link, which then belongs to the new publisher. An update writes only values the page gives, never empty ones. Only matching products are stored; other hits are discarded.

The publication's composer is the first one the page names; a product has one composer and any number of arrangers.

### Query and matching

The first query is the title without bracketed additions plus the last name of the first arranger, else of the first composer; if it finds nothing, the title alone is queried. `limit` is 5.

Both adapters return a hit with only title and link when its product page gives nothing. Matching would then miss the arranger. `Hit` gets `complete: bool = True`, which an adapter sets to false whenever it is meant to read a product page and got no product data: no usable link, page not usable, or no product on it. `html_selectors` without selectors for the product page stays complete. The check for empty hits ignores the mark; an adapter that does not know the field keeps working, so the interface stays at version 1. Incomplete hits are neither matched nor used for updates. If the title of one agrees with the work's, the outcome is `failed` with the code `page_unreadable`, so the work is searched again. The test search shows them as before.

`publishers/matching.py` is a pure function `match(work, hit) -> Match | None`, on folded texts (`search.normalize.fold`):

1. **Kind:** a plain original (type `original`, no arranger) never matches a hit that names an arranger or an original title.
2. **Persons:** if both sides name arrangers, at least one must be equal; if both name composers, at least one must be equal. A medley is exempt from the rule for composers, because pages name its compiler or one of many. Persons are equal when their last names are equal and their first names do not contradict each other (`J.` and `Jacob` agree). "Traditional", "Anonymous", "Various" and their German forms count as no name.
3. **Confirmed:** the ISWCs are equal (compared without punctuation and case), or the hit's ISMN is that of an edition linked to the work (13 digits; `M-…` equals `979-0-…`). The title is not compared.
4. **Title:** equal without bracketed additions and leading articles, or a `difflib` ratio of the sorted words of at least 0.9; numbers in the titles must be the same ("Suite Nr. 1" is not "Suite Nr. 2").
5. **Confidence:** high if the title is equal and either the arrangers agree, or neither side names one and the composers agree; otherwise medium. A work without an arranger and a product with one is medium: it may be another arrangement.

### After a match

One transaction per hit. It first locks and reads the publisher and the work again: if either is gone, or the publisher is not active or has another `config_version`, nothing is written and the item ends with this reason; a foreign key error (SQLite has no row locks) means the same. Then it stores or updates the publication:

- already linked: only the publication's data are updated; nothing is suggested again;
- unlinked or rejected by a person: nothing;
- confirmed: close an open entry for the same product (`close_suggestion`), whose key would suppress the new one; link (`identifier`, on conflict do nothing, so that a removal at the same time wins), `works.fill_empty` with source `PUBLISHER`; if credits or an original are missing, an entry with only these;
- otherwise: one entry with the link, the empty fields, the missing credits and the original.

The entry (`review.service.propose`, origin `publisher`, subject the work) has the suppression key `work:<id>|publisher:<id>|product:<product_key>`, so a rejection holds for this product and work only. The group column `source` holds the publisher's ID (`uuid.hex`, 32 characters); the existing filter `source` then selects one publisher, also for bulk decisions. The counters do not know this column, so `ReviewItemsStream.meta` counts directly while a group filter is set, as the conflict list does. Editors cannot read `publishers.list`; they choose the publisher in an entry ("All of this publisher"), whose evidence has its name. `review.service.close_source(session, type, source, reason)` closes the entries of a deleted publisher, and `close_suggestion(session, type, suppression, reason)` the open or deferred entry of one product and work.

- **Proposal:** publication ID, `link` (false if already linked), `fields`, `credits` (`role`, `name`, `person_id` or null for a new person), `original` (`title`, `work_id` or null for a new work, `composer` with `person_id` or null).
- **Evidence:** publisher, product link, the excerpts per field.
- **Persons:** exactly one person with this name: that person; none or several: a new person, and with several the entry says so.
- **Credits:** arrangers the work does not have; the composer only if the work has none.
- **Original:** only for arrangements and adaptations without one, and only if the page names it. Exactly one matching original in the library (title equal, composers not contradicting): that work. None: a new one. Several, or one that would close a cycle: none is proposed.

### Deciding

`WorkAssignmentHandler` in `publishers/review.py`. `still_applies` returns `subject_gone` (work or publication deleted) or `source_changed` (the link was made or removed by someone else meanwhile). `apply` on accept, in the decision's transaction: link (`review`), `fill_empty` with the entry's fields (values set meanwhile stay), add the credits and the original. A person or original to be created is looked up again first, so that two entries accepted one after the other create it once; a person merged or deleted meanwhile is looked up by name. The lookup runs after `lock_creation`. An original that would close a cycle by now is left out; the edition is still linked. Rejecting an entry with `link` stores the state `rejected`; rejecting the additions of a confirmed product keeps its link. Unlinking an edition closes its open additions (`close_suggestion`).

Accepting is all or nothing; single values are corrected on the work page afterwards.

### Lock order

Every transaction takes its locks in the same order, or two of them could deadlock on PostgreSQL: publisher, review entries of the work, `work_counters` (`lock_creation`), work, `review_counters`. The hook for deleted works therefore locks the entries and calls `lock_creation` before it closes them, and storing a hit locks the work's entries before the work.

### Jobs

Both use one function `search_work(publisher, work)`, which returns the outcome or lets `Wait`/`Overloaded` end the item with `wait_seconds`; stored pages make the repetition cheap.

- `publisher_search` (manual): one item per active publisher; interactive priority class; title with the work's title. The start locks the publishers and the work, returns the job in `publisher_searches.job_id` if it is unfinished (`jobs.service.is_unfinished`), and otherwise stores the new one in the rows of all active publishers. The first attempt of an item sets `started_at`; storing an outcome or a new start (also of the daily job) clears it. A publisher gets at most ten minutes from then: a pause that goes beyond ends its item as `failed` with `overloaded` or `too_slow`, as in the test search, because a waiting item puts the whole job back. A cancelled job only needs change entries (`jobs.on_cancelled`).
- `publisher_catalogue` (automatic): one job per active publisher. The schedule has its own type `publisher_catalogue_daily` (05:00), because the scheduler skips an occurrence while a job of its type is unfinished; its start function creates a job for each publisher whose `catalogue_job_id` is not unfinished. The job gets the IDs of at most 200 due works in its parameters, as the metadata refresh does, so that an item that waited continues with the same work. An item whose work is gone or was searched meanwhile ends as done with the message `skipped`. Due: type arrangement, medley or adaptation, or an arranger credit, and no row in `publisher_searches`, an empty `searched_at` (e.g. after a cancelled manual search; both count as never searched), `next_at` passed, or a row with an older `config_version`; never searched ones first, failed ones last. `next_at` is 90 days after a search, one day after a failure. A pause the publisher asked for (`Overloaded`, or `Wait` with `asked`) that goes beyond one hour after `started_at` ends the item as `failed` with `overloaded`; waiting for the own rate limit never fails here. Failures of the publisher are `unreachable`, `server_error` (HTTP 5xx), `overloaded` and the robots.txt codes; after three in a row (read from the rows of the job's previous works, so it survives a restart) the remaining items end as `skipped` and their works stay due. Other errors, such as a 404 for "nothing found", do not count.

A publisher that is deactivated, changed or deleted while a job runs ends the items with this reason. One job per publisher keeps a slow publisher from holding up the others, since a waiting item puts its whole job back.

### Streams and API

- `publishers.editions` (`work_id`; everyone): the linked publications by publisher name and title. Entity `work_edition` with the publication's ID, scope shared; the rows carry the time the page was read.
- `publishers.searches` (`work_id`; editors and admins): one row per active publisher with the last outcome, its time and the running job. Entity `publisher_search` with the work's ID; it also reacts to activated, deactivated and renamed publishers. It is empty without an active publisher; then the client offers no search. This way editors learn nothing else about the registry, which stays with admins.
- `POST /works/{id}/publisher-search` → 202 with the job ID, 409 `no_active_publisher`; `DELETE`/`PUT /works/{id}/editions/{publication_id}` (unlink; undo of an unlink, 404 if there never was a link). Editors and admins.

### Search

`search_documents.publisher` holds the folded names of the publishers of a work's editions (`_work_docs`); linking, unlinking and renaming a publisher call `works.service.touched`. `search/matching.py` treats `publisher` like `arranger` (part of a name, not equality). `publisher` moves from `LATER_FIELDS` to the work filters; `index.VERSION` is raised.

### Renaming and deleting a publisher

A new name is written to its publications and reported for their editions and works. Deleting stops its daily job, closes its open suggestions, removes publications without a linked work and keeps the others with the name.

### Client

Work page: section "Editions" (hidden while empty) and, for editors with a non-empty `publishers.searches`, "Search publishers" with the outcomes; unlinking offers "Undo". Review list: row and detail of `work_assignment` with current and proposed values, "exists"/"new" at persons and the original, the excerpts and the product link (http(s) only, `noopener noreferrer`); filter by publisher. Search: filter chip `publisher`. The delete dialog of a publisher says that editions stay.

### Progressive loading

The two streams follow the conventions (keyset keys, chunks, deltas); an average work has a handful of rows. The automatic job selects at most 200 due works over an index. The search filter uses the search documents, no join at query time.

## Risks / Trade-offs

- [Wrong matches of common titles] → contradicting persons exclude a hit, everything without an identifier is reviewed.
- [An ISMN printed on the wrong product page] → only the link and empty fields are written automatically, and both can be undone on the work page.
- [A large library needs weeks for the first round] → 200 works per day and publisher are deliberate; the manual search is always possible.
- [Stored pages are up to 30 days old] → a manual search uses them as well, which is fast and spares the publishers; every edition shows when its page was read.
- [Publishers change product addresses] → recognised by order number; otherwise the product appears once more as a suggestion.
