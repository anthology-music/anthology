# Proposal

## Why

Setting up a publisher needs a search URL and CSS selectors, which few admins can write. Someone who has done it once should be able to share the result, and a publisher whose site needs custom logic should be able to come as a plugin. ADR 0001 and ADR 0011 plan both (profiles and code plugins, distributed outside the core), but the server can load neither.

## What Changes

- Admins import a publisher profile (a JSON document) from a file or an https address; it fills the form of a new publisher, which stays editable and goes through the test search and the activation gate like any other.
- A publisher remembers the profile it came from. On demand, an admin looks for a newer version at the address or opens a newer file, and sees field by field what changes and what was changed locally.
- The server loads code plugins from the plugin folder (`/data/plugins`) at startup and lists them for admins with version, license and state.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `publishers`: new requirements "Publisher profiles", "Profile updates" and "Code plugins"; "Separate plugin package" is narrowed to publisher-specific plugins and profiles.

## Impact

- **Domains:** publishers (server and client). No other domain's behavior changes; the output adapters use the same helper to leave out the plugin folder.
- **Data model:** new table `publisher_profiles` with the imported values and the address; migration `0029`.
- **Deployment:** optional volume for `/data/plugins` in the image, `deploy/compose.yaml` and the Quadlet files.
- **Security:** the server requests an address an admin entered; it uses the checks for publisher sites (`publishers/network.py`). Plugins run in the server process.
- **Dependencies:** none new.
- **Other changes:** taken out of `publisher-adapters-core-split`, which keeps the CSV/Excel import and the LLM extractor.
- **Non-functional requirements (2 s, 500,000 tracks):** not affected.
