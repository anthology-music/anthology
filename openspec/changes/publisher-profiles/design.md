# Design

## Context

Since `publisher-registry`, a publisher is a row with adapter type and configuration; changing the configuration raises `config_version`, deactivates the publisher and requires a new test search. Adapters come from the entry point group `anthology.publishers`, read once at startup (`load_adapters`). `Publisher.profile_ref` exists and is unused. Requests go through `publishers/network.py`, which checks and pins addresses; `PublisherClient` above it is bound to one publisher's website.

## Goals / Non-Goals

**Goals:**
- An admin sets up a publisher from a shared profile without knowing CSS selectors.
- Updates never silently overwrite local changes and never bypass the activation gate.
- A plugin can be installed and removed without another server image.

**Non-Goals:**
- The repository `anthology-publishers` and its contents, and browsing a directory of profiles.
- Exporting a publisher as a profile, and attaching a profile to a publisher that was set up by hand.
- Looking for newer versions without an admin asking: it would contact third parties unattended and needs a job, a schedule and a stored offer.
- Installing plugins from the user interface: whoever may do that can run code on the server.
- CSV/Excel import and the LLM extractor (`publisher-adapters-core-split`).

## Decisions

### Profile document

```json
{
  "format": 1,
  "id": "example-music",
  "version": 3,
  "name": "Example Music",
  "country": "CH",
  "website": "https://example.com/",
  "adapter_type": "html_selectors",
  "adapter_config": { "search_url": "https://example.com/search?q={query}", "item": ".product" },
  "rate_limit_per_min": 6
}
```

`id` matches `[a-z0-9][a-z0-9-]{0,63}`, `version` is a positive 32-bit integer. `format` is checked first (`unsupported_format`). Then a pydantic model with the limits of `PublisherIn` parses the document; unknown keys and documents above 64 KB are refused. The adapter validates the configuration as for a manual entry, so the first problem is reported with field and reason. A profile never activates a publisher and cannot confirm terms of use.

Errors carry only codes of our own and the names of known fields, never pydantic's text: it contains the input, and with an address the input is an answer the admin may not be meant to see.

The document travels as text, not as a JSON object, in every request and answer below: the size limit and invalid JSON are easy to check, and a hash covers exactly the same characters.

### Importing

`POST /publishers/profiles/read` takes `{document}` or `{url}` and stores nothing. It answers with the parsed profile, or refuses it with field and reason. It also names publishers that use the same profile or name already, as a hint: several publishers may use one profile. The client opens the normal form filled with the values. Saving sends `PublisherIn` with an optional `profile: {document, url}`; the server parses the document again and stores its values as the base of later comparisons. So the admin can edit before saving, and there is one way to create a publisher.

Alternative considered: creating the publisher directly from the document. Rejected: a name that is already taken or a missing adapter would need a second editing path.

### Requests for profiles

`publishers/profiles.py` uses `Network.get` directly, not `PublisherClient`: there may be no publisher yet, and the file is one document an admin asked for, not a site that is searched. The rule in `server/AGENTS.md` is extended accordingly. Requests run outside any transaction.

- https to public hosts. For the host the admin entered, `ANTHOLOGY_PUBLISHERS_PRIVATE_HOSTS` applies as for publishers; http is permitted only if the operator listed that host and port, also for redirects on it.
- At most three redirects, each parsed and checked again. A redirect leads to a public https address or stays on the entered host; the exception for listed hosts does not apply to other hosts, or the owner of a public address could direct the server to an internal one.
- 20 seconds for the whole chain.
- `Network.get` gets parameters for the accepted content types, the size limit and whether listed hosts are allowed; profiles also accept `text/plain`, which code hosting sites send for raw files.
- An address may contain an access token: it is shown to admins only, and is neither logged nor written to the audit log.

### Storage

Migration `0029` adds the table `publisher_profiles`: `publisher_id` (primary key, cascade), `base_json`, `url` (nullable), `updated_at`. `base_json` holds the profile's values **as the server would store them**: website, name and configuration normalised by the same functions as a publisher, with the defaults of the adapter. Compared with the raw document, every default would look like a local change. `publishers.profile_ref` holds `id@version` for the list. A table of its own keeps the document out of every query for publishers. `DELETE /publishers/{id}/profile` deletes the row, clears `profile_ref` and leaves the publisher as it is, with a change and an audit entry. `PublisherOut` gets `profile_ref` and the address.

### Updating

`POST /publishers/{id}/profile/compare` takes a `{document}`, or nothing to read the stored address. It stores nothing and answers with the document, its version, the changes and a token. Refusals: `no_profile`, `no_address` (nothing to read), `other_profile` (another `id`), `not_newer` (with the version), `adapter_missing`, and the errors of a read. A newer version that cannot be used is therefore never offered.

The comparison is a pure function of three sets of values: base, current and new (normalised). Adapter options count as single fields; "missing" is a value like any other, which covers added and removed options.

- Current equals new, or base equals new: nothing to show. So values changed only locally stay.
- Current equals base: the new value is preselected.
- All three differ: both values are shown and marked as a conflict; the local one is preselected.
- If the adapter type changes, type and options are one single choice, a conflict if any of them was changed locally.

`POST /publishers/{id}/profile/update` takes `{document, token, take: [field…]}`. The update parses and checks the document like `compare` and calculates the changes again, because it comes from the client; `take` may only name fields from them. The token is a hash of the current values, the base and the document; it is compared under the publisher's lock, and `changed` is answered if it differs. `config_version` is not enough: it does not rise for name, country and rate limit. The taken values go through `service.update_publisher`, so the publisher is deactivated and needs a test search if website, adapter type or configuration changed, and a new confirmation of the terms for another origin. A choice that is invalid as a whole (a search URL without its website, a name already taken) is refused with field and reason, and nothing is applied.

The new document becomes the base even if no value was taken; a declined value then counts as a local change. The update always writes a change entry and an audit row `profile_update` with both versions and the names of the fields taken.

### Plugins

- `ANTHOLOGY_PLUGINS_DIR` (default `<data_dir>/plugins`), used as an absolute path. Built-in adapters are loaded first, without the folder. Then the server **appends** the folder to `sys.path` once, so installed packages of the server win, and reads its distributions one by one with `importlib.metadata.distributions(path=[folder])`, in the order of their names. Each is guarded, also against `SystemExit`: with `entry_points()`, one damaged metadata file fails for all packages.
- Only the group `anthology.publishers` is read from the folder. The discovery of outputs (`playback/outputs/registry.py`) must not see it, whatever the order at startup; both use one helper in `core` that searches `sys.path` without the folder (`distributions(path=…)`) and takes each distribution name once, the first one found, as `entry_points()` does. Filtering the result of `entry_points()` would not do: it fails for all packages if one in the folder is damaged.
- After loading, the interface version, `fields` (all `ConfigField`), and that `validate` and `search` can be called are checked. An unexpected exception of a plugin's `validate` becomes a `ConfigError`.
- `load_adapters` returns the adapters and a list of plugins: distribution, version, license (`License-Expression`, else `License`, else the classifiers; shortened), adapter names, state (`loaded`, or `failed` with `invalid_metadata`, `import_error`, `invalid_adapter`, `interface_version`, `name_taken`). `name_taken` also applies to a second plugin with the same name. If the metadata cannot be read, the name of its folder is shown. Details are only logged.
- `GET /publishers/plugins` returns the list; the settings section shows it only if there are plugins.
- The operator places a plugin and its dependencies in the folder and restarts every server process. The image creates the folder owned by root, after the `chown` of `/data`, and gives `/data` itself to root with the sticky bit, so that the server cannot replace the folder without a volume either; Compose and Quadlet mount a volume read-only (Quadlet without `:U`). Otherwise a bug that writes files would become one that runs code. `docs/install.md` gives the command that fills the volume.
- Plugins must be MIT-compatible (ADR 0004). The server shows the declared license and does not enforce it.

## Risks / Trade-offs

- [A plugin is code with the rights of the server] → only the operator can place files in the folder; no upload; the list shows what is loaded.
- [A profile points the search at a wrong or hostile site] → the form shows the website before saving; test search, confirmation of terms and the network checks apply unchanged.
- [An address is used to reach the internal network] → same resolver, address check and pinning as for publishers, stricter redirects, and errors without content.
- [A publisher changes its site and nobody looks for a new version] → searches then mostly find nothing, which the work page shows, and a new test search confirms it; a check by schedule can be added later.
- [Keeping a local value in a conflict may leave the search broken] → conflicts are marked in the dialog, and the test search shows it before activation.
