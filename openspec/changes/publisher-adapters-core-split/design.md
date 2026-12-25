# Design

## Context

Adapters turn a query into hits and reach the outside only through `PublisherClient` (origin of the website, robots.txt, rate limit, stored pages). `matching`, `editions`, `review`, the test search and the activation gate work on hits. `publisher-catalogue-import` adds optional class attributes to adapters and lets `PublisherAccess.client` build a client that fits them. See proposal.md for the motivation; the mockup `docs/design/mockups/Einstellungen-Server.html` shows the adapter as a fallback that only makes suggestions.

## Goals / Non-Goals

**Goals:**
- A publisher can be searched with nothing but its search URL.
- A wrong or manipulated answer of the model costs at most a rejected suggestion.
- The operator decides where the text goes, and what it may cost.

**Non-Goals:**
- Choosing the model in the app, several models, or one per publisher.
- Letting a model write CSS selectors or profiles.
- Reading images, PDF files or pages that need JavaScript.
- Using the model outside publishers; the client in `core` would allow it later.
- Running a model as part of Anthology's pod.

## Decisions

### Configuration

| Variable | Meaning |
|---|---|
| `ANTHOLOGY_LLM_API` | `openai` (OpenAI-compatible) or `anthropic` (Claude API); empty: off |
| `ANTHOLOGY_LLM_MODEL` | name of the model, required |
| `ANTHOLOGY_LLM_URL` | base URL; required for `openai`, optional for `anthropic` |
| `ANTHOLOGY_LLM_API_KEY_FILE` | file with the key (secret); required for `anthropic` |
| `ANTHOLOGY_LLM_CONTEXT_TOKENS` | 16,000, at least 8,000; what the model reads and writes in one request |
| `ANTHOLOGY_LLM_TIMEOUT_SECONDS` | 180; local models without a graphics card are slow |
| `ANTHOLOGY_LLM_DAILY_REQUESTS` | 300; 0: no limit |

An incomplete or invalid configuration stops the start with a message that names the variable, as an unknown time zone does. A URL with a user name, a query or a fragment is refused, and these messages never repeat the value. The key is a `SecretStr`, is read at the start, and appears in no log, error or answer of the API. There is no default model: what a page costs depends on it.

The address comes from the operator, like `ANTHOLOGY_TAGGER_URL`, so it may be internal and is not reached through `PublisherClient`. Redirects are not followed, so the key goes nowhere else.

Alternative considered: settings in the app. Rejected for now: a key in the database needs the handling of `source_credentials`, and the choice belongs to who runs the server.

### The client of the model

`core/language_model.py` is infrastructure without knowledge of publishers:

```python
class LanguageModel(Protocol):
    name: str          # the model
    host: str          # shown to admins
    async def answer(self, instructions: str, text: str, schema: dict, *, share: float) -> dict: ...
```

Two implementations:

- **`openai`**: `POST {url}/chat/completions` with httpx; `response_format` of type `json_schema` with `strict`, `max_completion_tokens`, no temperature (some models refuse it). Usable only with `finish_reason` `stop` and without `refusal`.
- **`anthropic`**: the official SDK (`AsyncAnthropic`), `messages.create` with `output_config.format` (`json_schema`). Usable only with `stop_reason` `end_turn`; `refusal`, `max_tokens` and `schema_enforcement_failed` are not, `model_context_window_exceeded` is `ContextTooSmall`. No fallback to another model: the operator chose one.

The SDK must do nothing the configuration does not say: key and base URL are passed, it gets an own HTTP client without redirects and without proxy variables, `max_retries=0`, and variables of the environment that add headers have no effect. The HTTP client of the `openai` implementation reads no variables of the environment either, those for proxies and certificates included.

Both send no tools and read at most 1 MB of the answer. Our own layer repeats a request once after a refused connection, 429 or 5xx, never after a timeout; both attempts together have the time of one. The answer is validated with pydantic in any case: not every server enforces the schema.

Errors: `Unavailable` (connection, timeout, 429, 5xx), `Rejected` (other 4xx: key, model name, request), `Unusable` (this answer), `ContextTooSmall`, `LimitReached`. They carry no text of the server, which may repeat the page or the key.

**Context length.** Ollama gives models 4,096 tokens on machines with less than 24 GiB of video memory, cuts longer inputs without an error, and its OpenAI-compatible interface cannot change that. Therefore:

- The answer, with the model's reasoning, gets at most 8,000 tokens and at most half of `ANTHOLOGY_LLM_CONTEXT_TOKENS`. The text gets the rest less 1,000 tokens for the instructions, at three characters per token, and at most 30,000 characters.
- The text stands between two code words, common short words picked from a list by its hash. Instructions and schema only describe them ("the first and the last word of the text") and never contain them, also not as `const` or `enum`; the server compares them after the answer. If one is missing or wrong, the model did not see the whole text or did not follow the instructions: `ContextTooSmall`, whose message names both causes. It is not stored: the operator repairs it in the model's server, which changes no key. Counting the tokens the server reports does not work: 4,096 are plausible for a text of 15,000 characters.

The manual says how to set the context length of Ollama.

Alternatives considered: LiteLLM (many dependencies for two request formats); the Claude API through an OpenAI-compatible interface (one implementation, but the structured answers and stop reasons this relies on are defined for the Messages API).

### The daily limit

`language_model_usage` (`day`, `requests`) has one row per day in the installation's time zone. Before a request, an upsert adds one only if the limit is not reached, so it holds across processes. Every attempt counts, also a repeated or failed one. Rows older than 90 days are deleted.

`share` is the part of the limit a request may use up to. Publishers pass 0.8 for the automatic search and 1 for people, test searches included; the core knows no kinds of searches. `search_work` gets `manual` from its handler and hands it to the client.

At most two requests per server process run at the same time.

### One request per run of an item

A model may need minutes, and a job handler is not interrupted while it runs. So an item of a search asks the model at most once per run: the client stores the answer and raises `Wait` for a second (`asked=False`). The item then starts again, with pages and answers from the store. This way

- the ten minutes of a manual search and of a test search are checked between two requests; a search can exceed them by one request,
- the job slot is free between two requests, so other jobs are not held up for hours,
- a cancelled job, a deactivated or a changed publisher sends nothing more: outside of test searches the client reads `active`, `config_version` and `confirmed_model_host` again before each request.

The runner starts a job again only when all its items that run together have ended, so in one job with others a slow model would delay every publisher. `start_search` therefore creates a job of its own for each publisher whose adapter uses a model; `publisher_searches.job_id` is kept per publisher already, and `start_search` returns one of the IDs.

If both places of the process are taken, the client raises `Wait` as well instead of holding the slot. No transaction is open during a request.

### Reaching the model

An adapter declares `uses_model: bool` (optional class attribute, false if missing). `loading._usable` checks that it is a bool and refuses it together with `reads_catalogue`, which would skip the terms. The core asks for the attribute, never for a name, so that a plugin can use the model under the same rules.

Adapters that declare it are filtered out **once, at the start**, after `load_adapters`; the routes, `PublisherAccess` and the streams all get the filtered set, so the list and the detail agree. They are then not offered and not searched, and a publisher that has one is `unavailable`, as with a missing plugin. The names of all adapters stay reserved, so that no plugin can take `language_model`. Where a missing adapter is reported today (`profiles`, `start_test`, `activate`), a known one that lacks a model gives `model_missing`.

`GET /publishers/adapters` stays as it is. `GET /publishers/language-model` returns name and host of the model, or null, and the adapter types that need one.

`PublisherClient` gets two methods; without `uses_model` they refuse (`no_model`):

- `products_on(address) -> list[(title, address)]`, for a page of results
- `product_on(address) -> Hit | None`

They take an address, not a page: the client uses the page it read itself, so no adapter can hand in a text of its own. Both go through `publishers/extraction.py`: reservation, text, stored answer, limit, model, check.

### The adapter `language_model`

Fields: `search_url` (required) and `result_link` (optional selector, as in `structured_data`).

1. Read the search page. Results come from its structured data, else from `result_link`, else from `products_on`; a selector that finds nothing leaves the page to the model.
2. Keep the results whose title is similar to the searched one (`matching.similar_titles`) or contains all its words ("Highland Cathedral – Concert Band"); results without a title are kept. Only their product pages are requested. The others are returned with title and link only, for the test search.
3. Read each product page: structured data, else `product_on`. Many shops publish only name and price: if the structured data names neither composer, arranger, grade nor instrumentation, the model is asked as well and the adapter fills what is missing. If the model answered, the hit has `from_model`, even if nothing was added; if there is no usable answer or the page is reserved, the hit is incomplete. Without a product the hit is `complete=False`, as today.

One query needs at most six requests to the model, usually two. The functions of `structured_data` that read pages move to a module both adapters use.

**Test search.** Today any hit with a title is a success. For an adapter with `uses_model` only a complete hit is: otherwise a test would succeed although the model read no product. If no title was similar, the result says so (`nothing_found` with the code `no_similar_title`).

Alternative considered: a switch "use a language model if nothing is found" for every website publisher. Rejected: a selector that stopped working would go unnoticed and be paid for, and each publisher would have two ways to a value.

### The text

From HTML only; other pages give `None`. Removed are `script`, `style`, `template`, hidden elements, the controls of forms (not the forms: some shops wrap the whole page in one), and `nav`, `header`, `footer` and `aside` outside of `main` and `article`, unless they contain an `h1`. Blocks become lines; the `title` element of the page is text like any other. Links to the publisher's website become `[12] text`. A text that is too long is cut at a line or a space, and a link marker left without its text is dropped.

The request consists of fixed instructions and this text, marked as data. **Nothing else is sent**: not the address, not the searched title, no data of the library. (A page of results usually repeats the search term itself; the manual says so.)

### The answer and its check

Fields of a product: title, composers, arrangers, original title, instrumentation, grade, duration, order number, ISMN, ISWC, each as written on the page, with `evidence`, the passage it was read from; both empty if the page does not say it. A result has a title, evidence and the number of its link.

For the comparison, text, evidence and value are brought to NFKC, casefolded, with single spaces, one form of quotes, dashes and fractions, without soft hyphens and zero-width characters; link markers are no part of the text. The evidence has at most 300 characters and must stand on the text given to the model. The value must stand in its evidence:

| Field | Condition |
|---|---|
| title, original title, instrumentation, order number | a consecutive passage, at word boundaries |
| persons | consecutive words in the same order, or turned around one comma (`de Haan, Jacob`) |
| ISMN, ISWC | the same code after normalising |
| grade, duration | a complete token: no digit, separator or range next to it (`3` does not stand in `3-4` or `2,3`) |

Everything else is discarded; nothing is translated, completed or known by heart. The rest goes through `adapters/normalize.py`, whose `duration` learns minutes and seconds in words (`5 Min. 30 Sek.`); the evidence becomes `Hit.excerpts`. Without a title there is no product. Link numbers that do not exist are discarded, so the model cannot invent an address.

`Hit.link` is the address the product was requested at, not the one after redirects: `client.read` knows it by this one, and products redirected to a start page would otherwise all be the same.

A page can lie to the model as it can lie in its structured data. What it can reach is a value from its own text in a suggestion.

### Stored answers

`publisher_extractions`: `publisher_id` (cascade), `key`, `answer_json`, `created_at`, `used_at`. The key is the hash of API, host, model, kind of page, text, and a version that is raised with the instructions, the schema or the rules of the check. The same text is thus asked once, whatever its address, also in a new test search; two processes that ask at the same moment are accepted. The checked answer is stored, also an empty one; an unusable answer is stored for a day. `used_at` is written at most once a day. Entries not used for a year are deleted by `client.cleanup`. An `IntegrityError` on storing means that the publisher was deleted (`PublisherGone`).

### Reserved pages

TDMRep (W3C community report) lets a site reserve text and data mining, which the EU's copyright directive provides for. Before a page goes to the model, the client checks:

- the header `tdm-reservation` of the answer, kept as `publisher_pages.mining_reserved`,
- `<meta name="tdm-reservation">`,
- `/.well-known/tdmrep.json` of the page's origin: the first rule whose `location` matches the decoded path, with `*` and `$` as in robots.txt. It is read like robots.txt: whatever its content type, through the rate limit, kept for 24 hours, before a model request is counted. 4xx means there is none. A server error, invalid JSON, or a robots.txt that forbids the file mean it is unknown, and nothing is given to the model.

If one of them says 1, the page is not given to the model, hosted or not. The protocol lets the page override the header and the header the file; that any reservation counts is stricter on purpose. Structured data is still read. The migration empties `publisher_pages`: it is a cache, and the header of the stored pages is unknown.

### Outcomes

| Code | On a page of results | On a product page | Counts as a failure of the publisher |
|---|---|---|---|
| `model_unavailable`, `model_rejected`, `model_context` | search failed | search failed | yes |
| `mining_unreadable` (the reservation file) | search failed | search failed | yes |
| `mining_reserved` | search failed | hit incomplete | no |
| `model_unusable` | search failed | hit incomplete | no |
| `model_limit` | see below | see below | – |

After three failures of the publisher in a row the daily run stops, and the remaining works stay due. When the limit is reached, a manual search is shown as failed; the daily run ends at once for this publisher without recording an outcome, so that earlier outcomes stay.

An item cannot end its job: the item that meets the limit ends without an outcome, and every following one checks the share first and ends as skipped.

The client remembers why a product page was not read (`mining_reserved`, `model_unusable`). If no product was read completely, the search and the test search report this reason instead of `page_unreadable` or "nothing found".

The new errors are no subclasses of those in `pages.UNUSABLE`, or adapters would swallow them.

### Hits read by a model

`Hit.from_model: bool` (`compare=False`: adapters compare with an empty `Hit()`) is set by the client, per hit: a product from structured data of the same publisher is treated as before. `publications.from_model` keeps it.

- **Never confirmed:** an equal ISWC or ISMN counts as an agreement of the titles does; the edition is suggested, not linked.
- **At most medium confidence**, so that accepting all entries of high confidence does not include it.
- **Changes only what a model read:** such a hit updates a publication only if that has `from_model` and is not linked. Otherwise an open suggestion with high confidence could get values from a model unnoticed.
- **Recognised only by its address**, not by the order number. An edition may have been stored under another address (`url` in structured data): after looking for the address itself, a linked, unlinked or rejected publication of this work and publisher counts as the same product if the order numbers are equal, or, where one of them lacks a number, title and arrangers are equal and the instrumentation is equal or missing on one side. Then nothing is stored or suggested, and the search counts as found. Two different numbers are two products: the edition for brass band is suggested although the one for concert band was decided.
- **No source of identifiers:** `editions.facts` leaves out the ISMN of publications with `from_model`; otherwise it would confirm products of other publishers without a decision. That also holds after the edition was accepted: people check titles and names, hardly thirteen digits.
- **Replaced by better data:** if a hit that no model read updates such a publication, the flag is cleared. If the publication is not linked, all fields are replaced, also by empty ones; if it is linked, it is updated as today, but its ISMN is emptied unless the hit has one. Otherwise values of a model would pass as the publisher's.
- **Replaced suggestions:** if the undecided entry for this work and product has the origin `llm` and the hit was not read by a model, it is closed (`source_changed`) and made again. This depends on the entry, not on the publication: the same product may wait for a second work that is searched later.
- An edition kept from a deleted publisher gets its publisher back and keeps its values.

The entry has the origin `llm`, and its card says that a language model read the page. What a person accepts gets the provenance `review`, as before.

### Terms of use

The confirmation given for another adapter covers reading metadata, not giving pages to a model. Changing to an adapter with `uses_model` therefore removes it. The activation names model and host, and its text says that the page's text is given to them.

`publishers.confirmed_model_host` keeps the host. The host includes the port. If the configured host is another one at the start, publishers with such an adapter are deactivated, their confirmation is removed and `config_version` is raised, with change and audit entries: from a model at home to a provider is a step someone has to confirm, and a test search with the old model says nothing about the new one. This runs before the job runner, locks the publishers in the order of their IDs and checks again under the lock, so that processes starting together do it once.

A process that still runs with the old configuration sends nothing for a publisher confirmed for the new host: before each request outside of test searches the client compares the confirmed host with that of its own model, and ends the search without an outcome if they differ. Whatever removes the confirmation also clears the host. Another model at the same host changes nothing. A missing configuration changes nothing either; the publisher is just unavailable.

### Client

The adapter is offered only with a model. Its form shows "Read by <model> at <host>". Test hits and review entries read by a model carry a tag; the passages are shown as for other adapters. A publisher whose model is gone shows "No language model configured" instead of a missing plugin.

### Tests

`tools/fake-language-model/` answers both interfaces with rules instead of a model, and can invent values, cut inputs, refuse and fail. No test reaches a real provider, and CI needs no key.

### Progressive loading

Not affected.

## Risks / Trade-offs

- [The model invents or mixes up values] → words must stand in the evidence; a person decides. A value under the wrong field (composer as arranger) passes the check; the passage next to it shows the mistake.
- [Small local models read badly] → the test search shows what was found; the manual names what to look for, not a list of models that ages.
- [Costs] → stored answers, similar titles only, the daily limit, and no default model.
- [A publisher blocks crawlers of AI companies in robots.txt but does not use TDMRep] → not taken as a reservation: these rules name other robots. Anthology follows the rules for its own name and `*`, and an admin confirms the terms.
- [A publisher's text goes to a third party] → only by the operator's choice, shown at the activation, never for reserved pages.
- [A hostile page fills the text with instructions] → no tools, nothing secret in the request, checked values.
- [The first answer of a cold local model takes minutes] → 180 s per request; a search ends after ten minutes and at most one request more, and the next one continues with the stored answers.

## Migration Plan

Implemented and archived after `publisher-catalogue-import`: "Matching products" in this delta starts from the text of that change.

Migration 0031 adds the two tables and the columns `publisher_pages.mining_reserved`, `publications.from_model` and `publishers.confirmed_model_host` (plain `ADD COLUMN`; `publishers` and `publications` must not be rebuilt on SQLite), empties `publisher_pages`, and extends the check constraints of `review_items.origin` and `review_counters.origin` as migration 0028 did; no table refers to these two. The downgrade gives the entries of origin `llm` the origin `publisher`, sums the counters, whose key contains the origin, and then narrows the constraints.
