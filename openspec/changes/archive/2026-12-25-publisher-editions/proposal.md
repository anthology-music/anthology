# Proposal

## Why

Admins can register publishers since `publisher-registry`, but nothing uses them yet. Arrangements and medleys for wind bands rarely appear in MusicBrainz; their arranger, original, instrumentation, grade, duration and order number are in the publishers' catalogues.

## What Changes

- **Search a work at the publishers:** editors start "Search publishers" on a work page; the search runs as a job and shows the outcome per publisher. Every day a job per active publisher searches arrangements, medleys, adaptations and works with an arranger, first those never searched there, then those searched more than 90 days ago. Plain originals are only searched manually.
- **Matching:** a hit matches by title and persons. A hit that names another arranger never matches, and for a plain original every hit that is an arrangement is ignored (suggesting a new work: issue #72).
- **Editions:** a matching product is stored with publisher, order number, ISMN, instrumentation, grade, duration and product link. One product can be an edition of several works. The work page lists the editions; editors can unlink one and undo that.
- **Suggestions:** a match becomes an entry `work_assignment` in the review list with the evidence from the page. Accepting it links the edition, fills empty work fields, adds missing credits and links the original of an arrangement, creating it if the library does not have it; the entry shows which persons and works exist and which would be new.
- **Confirmed hits:** a hit with the work's ISWC, or with the ISMN of one of its editions, is linked and fills empty fields without review; credits and the original still go to the review list.
- **Rejection:** holds for this publisher's product and this work only, also if an identifier confirms the product later. `review-list` said otherwise and is adjusted.
- **Search:** the filter `publisher` works for works.
- **Deleting a publisher** keeps its editions with its name and closes its open suggestions.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `publishers`: new requirements for searching works, matching, editions, suggestions, confirmed hits and the automatic search; the registry keeps editions when a publisher is deleted.
- `works`: a work page offers the editions; publishers' data never overwrite or restore what a person set or cleared.
- `search`: the filter `publisher` for works.

## Impact

- **Domains:** publishers (owner of editions and suggestions), works (new service functions, no knowledge of publishers), review (new type and origin; closes the publisher part of task 3.6 of `review-list`), search, jobs (new job types).
- **Data model:** `Publication`, `PublicationWork` (instead of "edition of exactly one work"), `PublisherSearch`; review type `WORK_ASSIGNMENT` and origin `PUBLISHER`. Migration `0028` is needed; the search index is rebuilt once in the background.
- **API:** `POST /api/v1/works/{work_id}/publisher-search`, `DELETE` and `PUT /api/v1/works/{work_id}/editions/{publication_id}`; streams `publishers.editions` and `publishers.searches`.
- **Dependencies:** none new. **Adapter interface:** still version 1; hits get the optional mark `complete`.
- **Load on publishers:** at most 200 works per publisher and day, at most five product pages per search, within the rate limit.
- **Non-functional requirements (2 s, 500,000 tracks):** none expected; the lists per work are short, and the filter uses the existing search documents. Checked with the existing performance tests.
