# Spec Delta

## MODIFIED Requirements

### Requirement: Adapter types
The system SHALL support publisher adapters based on structured data (JSON-LD/microdata), configurable HTML selectors, code plugins, an LLM extractor and CSV/Excel catalogue import. All adapter types except code plugins SHALL be part of the core; the LLM extractor SHALL stay disabled until an LLM provider is configured.

#### Scenario: Configurable adapter without code
- **WHEN** an admin enters a search URL template and CSS selectors
- **THEN** the publisher can be searched without writing code

#### Scenario: No LLM provider configured
- **WHEN** no LLM provider is configured
- **THEN** the LLM extractor cannot be selected for a publisher and is never called
- **AND** all other adapter types work normally
