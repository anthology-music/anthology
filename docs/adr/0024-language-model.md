# ADR 0024: The operator chooses the language model

- Status: Proposed (change `publisher-adapters-core-split`)
- Date: 2026-12-25

## Context

The LLM extractor reads product pages of publishers that offer no structured data. A model can run in the household (private, free, but needs hardware and reads less reliably) or at a provider (better, but costs money and gives the text of the pages to a third party). Neither fits every installation.

## Decision

- The **operator** configures one model for the installation with environment variables. Without them the function is off and hidden.
- Two interfaces: **OpenAI-compatible** chat completions with a JSON schema (Ollama, vLLM, llama.cpp and many hosted providers), called with httpx, and the **Claude API**, called with Anthropic's SDK.
- Anthology ships no model, starts none and names no default: quality, costs and privacy depend on the choice.
- The model gets the text of public pages and nothing of the library. It has no tools. Its answers are suggestions, checked against the text and decided by a person.
- Requests per day are limited, and pages that reserve text and data mining (TDMRep) are never given to a model, hosted or not.

## Alternatives considered

- **Self-hosted only:** excludes installations on small hardware.
- **Hosted only:** needs an account and sends text away, against the idea of a self-hosted application.
- **LiteLLM:** one call for many providers, but a large dependency for two request formats.
- **A separate service, like the source services:** nothing here is a legal or license risk that has to stay outside the core.

## Consequences

- Two implementations have to follow their interfaces; both are tested against a fake server, and by hand before a release.
- Self-hosted servers differ in how strictly they follow a schema, so the core validates every answer itself.
- Operators of small Ollama servers have to raise the context length; the manual explains it, and a cut input is recognised.
