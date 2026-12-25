# Tasks

## 1. Documentation and data model

- [x] 1.1 Amend ADR 0001: `anthology-publishers` holds only publisher-specific code plugins and profiles; generic adapters are in the core; verify the ADR states both
- [x] 1.2 Amend ADR 0011: in-process plugins (publishers) are loaded from the plugin volume `/data/plugins` via entry points; verify the ADR names the volume and the license constraint
- [x] 1.3 Add `Publisher.profileRef : String [0..1]` to `docs/architecture/data-model.puml`; verify the diagram renders without errors on the PlantUML server

## 2. Core adapters

- [x] 2.1 Moved: the CSV/Excel catalogue import is the change `publisher-catalogue-import`
- [ ] 2.2 Hide and skip the LLM extractor when no provider is configured; verify with a test that it is neither selectable nor called
- [ ] 2.3 (with the LLM extractor) Its hits become `work_assignment` entries of `publisher-editions`, always reviewed, never confirmed by an identifier; verify with a test

## Workflow follow-up

- Archive the change after review and verify `openspec validate --all --strict` passes.
