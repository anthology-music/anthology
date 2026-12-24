# Source service interface (v1)

Contract between the Anthology core and optional source services (ADR 0017). Source services run as separate containers in the Anthology pod, are developed outside the core repository and are reached over the pod network via HTTP/JSON. The core repository contains a reference implementation for tests, `tools/fake-source-service/`, which speaks every endpoint below.

Status: v1, implemented by the core (change `source-service-adapter`).

## Configuration

The core reads `ANTHOLOGY_SOURCE_SERVICES`, a comma-separated list of base URLs (e.g. `http://localhost:8420` in a Quadlet pod). At startup and then every 60 seconds (every 10 seconds while a service is unavailable) it calls `GET /v1/info` and `GET /v1/health` on each. Unreachable services, services with another interface version and services whose login failed are unavailable: they are left out of search and orders, and every user can see the reason in the source status view.

## Services and ports

Source services live in the GitHub organisation `anthology-sources` and are published as `ghcr.io/anthology-sources/<name>`. Ports 8420–8429 are reserved for them (8429: the fake service of the end-to-end tests); in a Quadlet pod they are reached via `localhost:<port>`, with Compose via `<name>:<port>`.

| Service | Port | Wraps |
|---|---|---|
| `anthology-source-streamrip` | 8420 | streamrip (Tidal first) |
| `anthology-source-ytdlp` | 8421 | yt-dlp (YouTube, YouTube Music; audio and video) |
| `anthology-source-spotdl` | 8422 | spotDL (Spotify metadata, audio via YouTube Music) |

The end-to-end tests also use 8428, for a second fake service with a device login.

## Common rules

- Requests and answers are JSON (`Content-Type: application/json`). Unknown fields are ignored on both sides, so a service may add fields; removing or changing a field needs `/v2`.
- Errors answer with an HTTP status ≥ 400 and `{"error": "<code>", "message": "<text>"}`. Codes: `not_found` (unknown ref or task), `unsupported_link`, `login_required`, `login_failed`, `rate_limited` (with `retry_after` in seconds), `invalid_request`, `upstream_failed`, `logout_incomplete` (only `POST /v1/logout`).
- Qualities are named `best`, `flac_hires`, `flac_cd`, `aac_320`, `mp3_320`, `aac_256`, `opus_160`, `aac_128`.
- An **offered quality** describes what a download would deliver: `format` (`flac`, `alac`, `aac`, `mp3`, `opus`, `vorbis`, `wav`), `lossless` (boolean), `bitrate_kbps` (lossy, else `null`), `sample_rate_hz`, `bit_depth` (lossless, else `null`).
- Times are ISO 8601 with time zone.

## Endpoints

### `GET /v1/info`

```json
{
  "id": "streamrip",
  "name": "Tidal",
  "interface": 1,
  "version": "1.4.2",
  "source": "tidal",
  "short": "TD",
  "capabilities": {
    "search": true,
    "video": false,
    "link_patterns": ["^https://(listen\\.)?tidal\\.com/(browse/)?(album|track|playlist)/"],
    "qualities": ["best", "flac_hires", "flac_cd", "aac_320"]
  },
  "login": {"method": "fields",
            "fields": [{"name": "username", "label": "Benutzername", "secret": false},
                       {"name": "password", "label": "Passwort", "secret": true}]}
}
```

`id` identifies the service in the core (stable across versions). `source` is stored with every acquired file and shown to users with `short` (two letters for the source icon). `interface` is the interface version (1). `login` is `null` for services without login.

`login.method` says how the service logs in:

- `fields` (also when `method` is missing): the admin enters the values of `fields`, the core stores them encrypted and sends them with `POST /v1/login`.
- `device`: a person confirms the login on a web page of the provider (OAuth device flow); `fields` is an empty list and the endpoints below `/v1/login/device` are used.

A core that does not know a method shows the service as "login missing".

### `GET /v1/health`

```json
{"ok": true, "version": "1.4.2", "logged_in": true, "rate_limited_until": null, "message": null}
```

`logged_in` is `null` for services without login. While `logged_in` is `false`, the core sends the stored login fields again (`POST /v1/login`). For a device login it reports "login missing" instead, until an admin confirms a new login; a session that the provider revoked or that can no longer be renewed must therefore be reported as `false`. It becomes `false` only when the session is lost, not while the provider is temporarily unreachable during a renewal.

### `POST /v1/login`

Request `{"fields": {"username": "…", "password": "…"}}`; answer `{"logged_in": true, "message": null}`. The service keeps the session itself; it never returns the fields. A wrong login answers `401` with `login_failed`; a service with a device login answers `422` with `invalid_request`.

### `POST /v1/login/device`, `GET /v1/login/device`, `DELETE /v1/login/device`

Only for `login.method` `device`; other services answer `404` with `not_found`. `POST` starts a login or, while one is pending, returns the pending one. `GET` returns the latest login. Both answer:

```json
{"state": "pending", "verification_url": "https://link.example/ABCDE", "user_code": null,
 "expires_at": "2026-01-01T12:05:00+00:00", "interval": 4, "message": null}
```

- `state`: `none` (none started since the service started, or since a cancel or logout), `pending`, `done`, `expired`, `denied`, `failed`.
- `verification_url` is an absolute `https` address; the core refuses others. Services complete addresses that the provider gives without a scheme.
- `user_code` is the code to enter on that page, or `null` when the address already contains it.
- `interval` is the time in seconds between two `GET` requests of the core.
- `verification_url`, `user_code`, `expires_at` and `interval` are `null` unless the login is `pending`.

The service asks the provider itself, at the rate the provider allows, also when nobody calls `GET`; `GET` never triggers a request to the provider, since several admins may ask at once. If the provider cannot be asked, `POST` answers `200` with `failed` and a `message`, not an error. A session that exists stays valid until a new login is `done`. `DELETE` cancels a pending login and answers `204`, also when none is pending.

The core applies these limits: `interval` is kept between 1 and 60 seconds, `user_code` is cut after 64 and `message` after 500 characters, and a `verification_url` longer than 2048 characters is refused.

### `POST /v1/logout`

Ends the session, deletes everything stored of it and cancels a pending device login. Required for `device`, recommended for `fields`.

The service answers `204` only if nothing of the session is stored any more, also when the provider cannot be asked to revoke it and when the service was logged out already. If the stored session cannot be deleted (e.g. the state volume is read-only or broken), the service ends the session in its memory, reports `logged_in: false` and answers `500` with `logout_incomplete` and a `message`. Every further logout tries the deletion again, also when the service is logged out. As long as anything of the session is stored after a logout, the service answers `logout_incomplete`, whatever else failed; a failed revocation alone is still `204`.

The core keeps a logout answered with `logout_incomplete` outstanding and repeats it, whatever `logged_in` says. `404` or `405` means "not supported": the core tells the admin that the session may still exist and does not ask again. After any other failure the core repeats the logout, unless `health` reports `logged_in: false` and no device login is pending.

A logout does not cancel download tasks: they wait (`login_required`) and continue after the next login.

### `POST /v1/search`

Request `{"query": "Polarnacht", "kinds": ["album", "track", "playlist"], "page": 1, "page_size": 20}`; answer:

```json
{"results": [{"ref": "album:41", "kind": "album", "title": "Polarnacht", "artist": "Nordlicht",
              "album": null, "year": 2024, "track_count": 10,
              "offered": {"format": "flac", "lossless": true, "bitrate_kbps": null,
                          "sample_rate_hz": 44100, "bit_depth": 16},
              "url": "https://fake.example/album/41"}],
 "next_page": 2}
```

`ref` is opaque to the core and passed back unchanged. `next_page` is `null` on the last page.

### `POST /v1/resolve`

Request `{"url": "https://…"}` or `{"ref": "album:41"}`; answer `{"item": <a search result>, "tracks": [<track>]}` with tracks in their order:

```json
{"ref": "track:410", "title": "Eisfeld", "artist": "Nordlicht", "album": "Polarnacht",
 "album_artist": "Nordlicht", "disc_number": 1, "track_number": 1, "duration_ms": 214000,
 "isrc": "DEA012400001", "offered": {"format": "flac", "lossless": true, "bitrate_kbps": null,
                                     "sample_rate_hz": 44100, "bit_depth": 16}}
```

A link the service does not handle answers `422` with `unsupported_link`.

### `POST /v1/download`

Request `{"tracks": ["track:410", "track:411"], "quality": "best", "target": "/data/imports/anthology-downloads/<order>"}`; answer `{"task_id": "…"}` (`202`). The service writes one file per track below `target` (a folder in the shared imports volume, created by the service), with the track's tags, and never writes anywhere else. It writes each track under a temporary name (`.<name>.part`), renames it once it is complete and deletes it when the item fails or the task is cancelled. While it is logged out, it answers `401` with `login_required`.

### `GET /v1/tasks/{id}`

```json
{"state": "running", "waiting_until": null, "waiting_reason": null,
 "items": [{"ref": "track:410", "state": "done", "progress": 1.0,
            "file": "01 Eisfeld.flac", "message": null},
           {"ref": "track:411", "state": "running", "progress": 0.4, "file": null,
            "message": null}]}
```

Task `state`: `running`, `waiting`, `done`, `failed`. `waiting_reason` says why a task waits: `rate_limited` (until `waiting_until`; also meant when the field is missing) or `login_required` (the session ended; the task continues after the next login). Item `state`: `queued`, `running`, `waiting`, `done`, `failed`; `file` is relative to `target` once the item is done. Services keep a task at least an hour after it ended.

### `DELETE /v1/tasks/{id}`

Cancels a task and answers `204`, but only once nothing is written for it any more: the core deletes the order's download folder then. A cancelled task stays readable like any ended task, with every track it finished as `done` with its `file`: the core reads it again and imports those. Optional. Without it (`404` or `405`) the task finishes first, and the core deletes the folder once `GET` reports the task as ended or unknown.

## Rules

- Services write only into the `imports` volume, never into the library.
- Credentials are stored by the core (encrypted) and passed to the service with `login`; services never return them.
- A session (tokens, cookies) stays in the service. A service with a device login keeps it across restarts, in a state volume of its own that its Quadlet and Compose files include, in files only its user can read, and renews it itself. No answer, `message` or log contains tokens, passwords or the internal device code.
- The core runs the duplicate check on `resolve` results before calling `download`.
- Services respect the rate limits reported by their upstream: affected items and tasks wait (`waiting`) instead of failing.
