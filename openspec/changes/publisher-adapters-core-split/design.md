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
| `ANTHOLOGY_LLM_TIMEOUT_SECONDS` | 180; local models without a graphics card are slow |
| `ANTHOLOGY_LLM_DAILY_REQUESTS` | 300; 0: no limit |

An incomplete or invalid configuration stops the start with a message that names the variable, as an unknown time zone does. The key is a `SecretStr`, is read at the start, and appears in no log, error or answer of the API. There is no default model: what a page costs depends on it.

The address comes from the operator, like `ANTHOLOGY_TAGGER_URL`, so it may be internal and is not reached through `PublisherClient`. Redirects are not followed, so the key goes nowhere else.

Alternative considered: settings in the app. Rejected for now: a key in the database needs the handling of `source_credentials`, and the choice belongs to who runs the server.

### The client of the model

`core/language_model.py` is infrastructure without knowledge of publishers:

```python
class LanguageModel(Protocol):
    name: str          # the model
    host: str          # shown to admins
    async def answer(self, instructions: str, text: str, schema: dict) -> dict: ...
```

Two implementations:

- **`openai`**: `POST {url}/chat/completions` with httpx; `response_format` of type `json_schema` with `strict`, `max_completion_tokens`, no temperature (some models refuse it). Usable only with `finish_reason` `stop` and without `refusal`.
- **`anthropic`**: the official SDK (`AsyncAnthropic`), `messages.create` with `output_config.format` (`json_schema`). Key and base URL are always passed, so no variable of the environment changes them. Usable only with `stop_reason` `end_turn`; `refusal`, `max_tokens` and `schema_enforcement_failed` are not. No fallback to another model: the operator chose one.

Both limit the answer to 8,000 tokens including the model's reasoning, and the read body to 1 MB, repeat a request at most once, and send no tools. The answer is validated with pydantic in any case: not every server enforces the schema.

Errors: `Unavailable` (connection, timeout, 429, 5xx), `Rejected` (other 4xx: key, model name, request), `Unusable` (this answer), `ContextTooSmall`, `LimitReached`. They carry no text of the server, which may repeat the page or the key.

**Context length.** Ollama gives models 4,096 tokens on machines with less than 24 GiB of video memory, cuts longer inputs, and its OpenAI-compatible interface cannot change that. If a server reports `usage.prompt_tokens` below an eighth of the characters sent, the input was cut: `ContextTooSmall`. The manual says how to set 16,000 or more.

Alternatives considered: LiteLLM (many dependencies for two request formats); the Claude API through an OpenAI-compatible interface (one implementation, but the structured answers and stop reasons this relies on are defined for the Messages API).

### The daily limit

`language_model_usage` (`day`, `requests`) has one row per day in the installation's time zone. Before a request, an upsert adds one only if the limit is not reached, so it holds across processes. A request counts whether or not it succeeds. The automatic search uses at most four fifths, so that a person can still search in the evening. Rows older than 90 days are deleted.

At most two requests per server process run at the same time.

### Reaching the model

An adapter declares `uses_model: bool` (optional class attribute, false if missing). Adapters that declare it are left out of `PublisherAccess.adapters` without a configured model: they are not offered, not searched, and a publisher that has one is `unavailable`, as with a missing plugin. The core asks for the attribute, never for a name, so that a plugin can use the model under the same rules. `GET /publishers/adapters` returns, besides the usable adapters, the model's name and host, and which known adapters lack a model, so that the client can say what is missing.

`PublisherClient` gets two methods; without `uses_model` they refuse (`no_model`):

- `products_on(page) -> list[(title, address)]`, for a page of results
- `product_on(page) -> Hit | None`

Both go through `publishers/extraction.py`: reservation, text, stored answer, limit, model, check. An adapter cannot reach the model with a text of its own or skip a check.

### The adapter `language_model`

Fields: `search_url` (required) and `result_link` (optional selector, as in `structured_data`).

1. Read the search page. Results come from its structured data, else from `result_link`, else from `products_on`.
2. Keep the results whose title is similar to the searched one (`matching.similar_titles`); results without a title are kept. Only their product pages are requested. The others are returned with title and link only, for the test search.
3. Read each product page: structured data, else `product_on`. Without a product the hit is `complete=False`, as today.

One query therefore needs at most six requests to the model, usually two. The functions of `structured_data` that read pages move to a module both adapters use.

Alternative considered: a switch "use a language model if nothing is found" for every website publisher. Rejected: a selector that stopped working would go unnoticed and be paid for, and each publisher would have two ways to a value.

### The text

From HTML only; other pages give `None`. BeautifulSoup removes `script`, `style`, `template`, `nav`, `header`, `footer`, `aside`, `form` and hidden elements; blocks become lines. Links to the publisher's website become `[12] text`. The text is cut at 30,000 characters.

The request consists of fixed instructions and this text, marked as data. **Nothing else is sent**: not the address, not the searched title, no data of the library. (A page of results usually repeats the search term itself; the manual says so.)

### The answer and its check

Fields of a product: title, composers, arrangers, original title, instrumentation, grade, duration, order number, ISMN, ISWC; each value with `evidence`, the passage it was read from, both empty if the page does not say it. A result has a title, evidence and the number of its link.

Text, evidence and value are compared in NFKC, casefolded and with single spaces. A value counts only if

1. its evidence has at most 300 characters and stands on the text given to the model, and
2. every word of the value stands in the evidence. "Jacob de Haan" may thus be read from "de Haan, Jacob", but nothing is translated, completed or known by heart.

Everything else is discarded. The rest goes through `adapters/normalize.py`; the evidence becomes `Hit.excerpts`. Without a title there is no product. Link numbers that do not exist are discarded, so the model cannot invent an address; `Hit.link` is the address of the page.

A page can lie to the model as it can lie in its structured data. What it can reach is a value from its own text in a suggestion.

### Stored answers

`publisher_extractions`: `publisher_id` (cascade), `key`, `answer_json`, `created_at`, `used_at`. The key is the hash of API, host, model, version of instructions and schema, kind of page and text. The same text is thus asked once, whatever its address, also in a new test search. The checked answer is stored, also an empty one; an unusable answer is stored for a day. Entries not used for a year are deleted by `client.cleanup`.

### Reserved pages

TDMRep (W3C community report) lets a site reserve text and data mining, which the EU's copyright directive provides for. Before a page goes to the model, the client checks:

- the header `tdm-reservation` of the answer, kept as `publisher_pages.mining_reserved`,
- `<meta name="tdm-reservation">`,
- `/.well-known/tdmrep.json`: the first rule whose `location` matches the path. It is requested like robots.txt: through the rate limit, kept for 24 hours, 4xx means there is none, a server error means it is unknown and nothing is given to the model.

If one of them says 1, the page is not given to the model (`mining_reserved`), hosted or not. Structured data is still read. The migration empties `publisher_pages`: it is a cache, and the header of the stored pages is unknown.

### Outcomes

Codes of `PublisherError`: `model_unavailable`, `model_rejected`, `model_context`, `model_limit`, `mining_reserved`. They end the search of a work as failed, and belong to `PUBLISHER_FAILURES`: after three in a row the daily run stops, and the remaining works stay due. `Unusable` concerns one page: on a page of results the search fails with `model_unusable`, on a product page the hit is incomplete.

A repeated item (waiting for a slot of the publisher) finds its answers stored.

### Hits read by a model

`Hit.from_model: bool` is set by `product_on`, per hit: a product from structured data of the same publisher is treated as before. In `store_match` such a hit

- is never confirmed: an equal ISWC or ISMN counts as an agreement of the titles does, and the edition is suggested, not linked;
- has at most medium confidence, so that accepting all entries of high confidence does not include it;
- changes no publication that is linked to a work, and is recognised only by its address, not by the order number;
- gives an entry of origin `llm`, whose card says that a language model read the page.

What a person accepts gets the provenance `review`, as before.

### Terms of use

The confirmation given for another adapter covers reading metadata, not giving pages to a model. Changing to an adapter with `uses_model` therefore removes it. The activation names model and host, and its text says that the page's text is given to them. If the operator later changes the model, nothing has to be confirmed again; the settings show the new host.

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
- [A publisher's text goes to a third party] → only by the operator's choice, shown at the activation, never for reserved pages.
- [A hostile page fills the text with instructions] → no tools, nothing secret in the request, checked values.
- [The first answer of a cold local model takes minutes] → 180 s; a manual search still ends after ten minutes.

## Migration Plan

Migration 0031 adds the two tables and the column, empties `publisher_pages`, and extends the check constraints of `review_items.origin` and `review_counters.origin` as migration 0028 did; no table that others refer to with a cascade may be rebuilt on SQLite with foreign keys on. The downgrade closes nothing: entries of origin `llm` become `publisher`, with the counters summed.
