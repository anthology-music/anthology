# tagging – delta

## MODIFIED Requirements

### Requirement: Read-only tagged copies
The tagger SHALL create tagged copies by reading the source read-only and writing complete tags and images into a new file below the cache root. Every tag write SHALL keep the positions stored in the file's own index valid.

#### Scenario: Copy of a referenced original
- **WHEN** a tagged copy of a referenced original is created
- **THEN** the copy carries the requested tags and the original's checksum is unchanged

#### Scenario: Fragmented MP4 with an index
- **WHEN** tags and a cover are written into a fragmented MP4 whose index lists its fragments
- **THEN** every entry of the index points to the start of its fragment
