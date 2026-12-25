# Proposal

## Why

Some publishers offer their catalogue as a CSV or Excel file but no usable search page, and a wind band often keeps its own sheet music archive in such a list. Neither can be searched with the adapters for websites. The `publishers` spec names the CSV/Excel catalogue import as an adapter type, but it does not exist yet.

## What Changes

- A new built-in adapter type **catalogue file**: the publisher's products come from an uploaded CSV or Excel file (`.xlsx`) instead of its website. A publisher of this type needs no website and is never contacted.
- Admins upload the file, see its first rows, and assign its columns to the known fields; the assignment is suggested from the headings and remembered for the next file. The import runs as a job and reports how many rows were taken over and why others were not.
- Only a title is needed per row, so that simple lists of a band work too.
- A newer file replaces the catalogue as a whole; undecided suggestions are replaced by those of the new file, editions already linked to works stay.
- After an import into an active publisher, and when a publisher with a catalogue is activated, its works are searched at once, without the daily limit that protects websites.
- Everything after the search stays as it is: matching, suggestions in the review list, editions, test search and activation. Since nothing is queried, no terms of use for automated queries have to be confirmed.
- `publisher-adapters-core-split` keeps only the LLM extractor.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `publishers`: new requirements "Catalogue file", "Catalogue import", "Searching a catalogue" and "After a catalogue import"; "Activation gate" and "Automatic publisher search" make an exception for publishers that are not queried; "Matching products" says that products not matching are not stored as editions.

## Impact

- **Server:** `publishers` (adapter, import job, API), migration 0030 (products of a catalogue, the import, website optional).
- **Client:** publisher settings (upload, column assignment, result), publisher form without website and rate limit.
- **Data model:** `PublisherCatalogue`, `CatalogueProduct`; `Publisher.website` optional.
- **Dependencies:** openpyxl (MIT, with et-xmlfile, MIT) and defusedxml (PSF) for `.xlsx`; CSV with the standard library.
- **Docs:** manual in both languages, `CHANGELOG.md`, agent notes, roadmap.
- **Non-functional requirements:** a catalogue of 100,000 products is searched through an index; the import streams the file and writes in batches.
