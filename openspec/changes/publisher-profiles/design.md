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
- Exporting a publisher as a profile.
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

`id` matches `[a-z0-9][a-z0-9-]{0,63}`, `version` is a positive integer. A pydantic model with the limits of `PublisherIn` parses it; unknown keys are refused, and so are documents above 64 KB. The adapter validates the configuration as for a manual entry. A profile never activates a publisher and cannot confirm terms of use; an adapter type that is not installed is reported as such.

### Importing

`POST /publishers/profiles/read` takes `{document}` or `{url}` and stores nothing. It answers with the parsed profile, problems per field, and the publishers that already use this `id`. The client opens the normal form filled with it. Saving sends `PublisherIn` with an optional `profile: {document, url}`; the server parses the document again and stores it as the base of later comparisons. So the admin can edit before saving, and there is one way to create a publisher.

Alternative considered: creating the publisher directly from the document. Rejected: a name that is already taken or a missing adapter would need a second editing path.

### Requests for profiles

`publishers/profiles.py` uses `Network.get` directly, not `PublisherClient`: there is no publisher yet, and the file is one document that an admin asked for, not a site that is searched. The rule in `server/AGENTS.md` is extended accordingly.

- https only, on any public host; `ANTHOLOGY_PUBLISHERS_PRIVATE_HOSTS` applies as for publishers and also permits http for the listed hosts.
- At most three redirects; every step is parsed and checked again.
- `Network.get` gets parameters for the accepted content types and the size limit; profiles also accept `text/plain`, which code hosting sites send for raw files.
- An address may contain an access token: it is shown to admins only, and is neither logged nor written to the audit log.

### Storage

Migration `0029` adds to `publishers`: `profile_json` (the imported document), `profile_url`, `profile_latest_json` (a newer document that was found), `profile_checked_at` and `profile_error` (code of the last failed check). `profile_ref` holds `id@version`. All are nullable. "Removing the profile" clears them and leaves the publisher as it is.

### Updating

An update compares three documents: the base, the publisher's current values and the newer profile. Adapter options count as single fields.

- Only the profile changed a field: the new value is preselected.
- Only the admin changed it: the local value stays and is not listed as a change.
- Both changed it: both values are shown, and the local one is preselected.

`GET /publishers/{id}/profile` returns this list. `POST /publishers/{id}/profile/update` takes `{version, config_version, take: [field…]}` and is refused with `changed` if either version is no longer the one shown. It applies the values through `service.update_publisher`, so the publisher is deactivated and needs a test search if the website, the adapter type or the configuration changed, and a new confirmation of the terms for another origin. The new document becomes the base. If the adapter type changes, the options of the old type make no sense for the new one: type and options are then one single choice.

A newer document is one with the same `id` and a higher `version`. A file is updated through `profiles/read` on the publisher's page (`publisher_id` in the request), which stores it as `profile_latest_json`; an address is read by the check.

### Checking for updates

The job `publisher_profiles` has one item per publisher with a `profile_url`. It runs weekly (its own schedule, which admins can change or switch off) and on demand for one publisher. A failed check stores its code and keeps a version found before. The list shows "update available" through the existing stream `publishers.list`.

### Plugins

- `ANTHOLOGY_PLUGINS_DIR` (default `<data_dir>/plugins`). At startup, before `load_adapters`, the server **appends** the folder to `sys.path`, so a plugin's dependency can never replace a package of the server.
- `load_adapters` returns the adapters and a list of plugins: distribution, version, license, entry points, state (`loaded`, or `failed` with `import_error`, `interface_version`, `name_taken`). Built-in adapters win over a plugin with the same name. The details of an import error are only logged.
- `GET /publishers/plugins` returns the list; the settings section shows it only if there are plugins.
- Publishers whose adapter is missing are already shown as unavailable; nothing changes there.
- The operator installs a plugin by unpacking its wheel into the folder and restarting the server. Compose and Quadlet get the volume, mounted read-only for the server.
- Plugins must be MIT-compatible (ADR 0004). The server shows the declared license and does not enforce it.

Several server processes read the same folder at their start; all have to be restarted.

## Risks / Trade-offs

- [A plugin is code with the rights of the server] → only the operator can place files in the folder; no upload; the list shows what is loaded.
- [A profile points the search at a wrong or hostile site] → the form shows the website before saving; test search, confirmation of terms and the network checks apply unchanged.
- [An address is used to reach the internal network] → same resolver, address check and pinning as for publishers; answers are only returned if they parse as a profile, otherwise just a code.
- [Weekly requests to a third party tell it that this server exists] → only addresses an admin entered; the schedule can be switched off.
