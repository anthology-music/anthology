# Design

## Context

ADR 0001 names `anthology-publishers` as an exception to the monorepo; ADR 0011 discovers publisher adapters via the `anthology.publishers` entry point. Since the change `publisher-registry`, the core has the registry, the adapter interface and the adapters for structured data and HTML selectors; `Publisher.adapterType` is the name of an entry point, not an enumeration. See proposal.md for the motivation.

## Goals / Non-Goals

**Goals:**
- Publisher search works in a core-only installation.
- Publisher-specific knowledge stays removable without touching the core.

**Non-Goals:**
- Choosing an LLM provider (separate decision; until then the LLM extractor is disabled).
- Defining the format of individual publisher plugins beyond the existing adapter interface.

## Decisions

### Split by specificity, not by adapter type

Generic adapters live in `server/anthology/publishers/` and are registered as built-in entry points. `anthology-publishers` holds only (a) code plugins for publishers whose sites need custom logic and (b) profiles – JSON documents with the fields of `Publisher` for generic adapters. A publisher objecting to Anthology can be removed from `anthology-publishers` without a core release.

Alternative considered: keep everything in `anthology-publishers` (status quo). Rejected: core-only installations would lose the whole feature, although the generic adapters carry no publisher-specific risk.

### Profiles and code plugins

Both are built by the change `publisher-profiles`; see its design.

### LLM extractor gated by configuration

The LLM adapter type is only selectable when a provider is configured; otherwise it is hidden in the UI and the cost-aware fallback skips it. All safeguards of the publishers spec remain unchanged.

### Progressive loading

Not affected.

## Risks / Trade-offs

- [An LLM invents values] → the safeguards of the publishers spec: evidence per field, always reviewed.
