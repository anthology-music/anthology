# Proposal

## Why

Some publishers offer neither structured data nor pages whose parts can be named with CSS selectors for long. For them a language model can read a product page as text and say what is the title, who arranged it and which grade it has. The publishers spec already describes this LLM extractor and its safeguards, but nothing is built: it was open which provider reads the pages (`docs/roadmap.md`). The maintainer decided: **the operator of an installation chooses between a self-hosted model and a hosted provider; without configuration the function is off.**

This change began as the split between the core and `anthology-publishers` (ADR 0001 and 0011 amended, generic adapters in the core). The parts of that split are built by `publisher-registry`, `publisher-profiles` and `publisher-catalogue-import`; the LLM extractor is what remains.

## What Changes

- The operator configures one language model for the installation: a server with an OpenAI-compatible interface (Ollama, vLLM, llama.cpp and others, also hosted ones) or the Claude API. ADR 0024 records this.
- A new adapter "Language model" needs only a search URL. It reads structured data where a page has some and asks the model only for pages without.
- Every value the model returns is checked: it has to stand in a passage that stands on the page. The model names neither addresses nor persons that are not in the text, has no tools, and gets nothing but the text of the page.
- What a model read is always decided by a person, never linked by an identifier, and never overwrites an edition that is linked already.
- Answers are stored, and requests to the model are limited per day.
- Pages whose publisher reserves text and data mining (TDMRep) are not given to the model.
- Admins see which model at which host reads the pages, and confirm the terms of use for this adapter separately.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `publishers`: "Adapter types", "LLM adapter safeguards" and "Cost-aware fallback" become concrete; new requirements for the configuration of the model, its limits, slow models, test searches, reserved pages, terms of use and products read by a model; "Matching products", "Editions of works" and "Products confirmed by an identifier" get the exception for such products.

## Impact

- **Domains:** publishers; review (origin `llm`); core (client of the language model).
- **Depends on:** `publisher-catalogue-import` (attributes of adapters, `PublisherAccess.client`); implemented after it.
- **Data model:** migration 0031: `publisher_extractions`, `language_model_usage`, `publisher_pages.mining_reserved`, `publications.from_model`, `publishers.confirmed_model_host`, review origin `llm`.
- **API:** `GET /publishers/language-model` names the model and its host; hits say whether a model read them.
- **Dependencies:** `anthropic` (license checked and recorded by the license report) for the Claude API; the OpenAI-compatible interface uses httpx.
- **Docs:** ADR 0024, configuration and publishers pages of the manual, deployment files, roadmap.
- **Non-functional requirements (2 s, 500,000 tracks):** not affected; the model is only asked in jobs.
