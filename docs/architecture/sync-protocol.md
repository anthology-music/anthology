# Sync protocol

One WebSocket per client carries all list and status subscriptions (ADR 0003, `openspec/specs/sync-protocol/spec.md`). Media never uses the WebSocket: audio is served over HTTP with range requests, video over HLS, both through signed URLs (ADR 0015).

Status: draft – nothing built yet. The normative message schema is generated from the server's pydantic models; client types live in `packages/api-types`.

## Envelope

```json
{ "type": "delta", "sub": "s12", "seq": 184467, "data": { } }
```

| Field | Required | Meaning |
|---|---|---|
| `type` | always | message type (see below) |
| `sub` | subscription-bound messages | subscription ID chosen by the client |
| `seq` | messages carrying a change | global change sequence number |
| `data` | per type | payload |

Clients and servers ignore unknown optional fields and unknown message types they do not need; such additions do not change the protocol version.

## Message types

| Type | Direction | `data` |
|---|---|---|
| `hello` | client → server | `protocol`, `token` (access token), `device_id`?, `last_seq`? |
| `welcome` | server → client | `protocol`, `current_seq`, `oldest_seq` |
| `auth` | client → server | `token` – renewed access token for the open connection |
| `subscribe` | client → server | `stream`, `params`, `since`? (newest `seq` the client has for this list), `start`, `end` (initial window) |
| `unsubscribe` | client → server | – |
| `window` | client → server | `start`, `end` – new visible window (+ buffer) by position |
| `snapshot_meta` | server → client | `total`, `counters`; envelope `seq` = feed position the snapshot is based on |
| `chunk` | server → client | `chunk` (number), `start` (position of the first row), `rows` |
| `ack` | client → server | `chunk` – chunk received (backpressure) |
| `delta` | server → client | `op` (`upsert` or `remove`), `id`, `key` (sort key), `row`?, `total`, `counters`? (subscriptions with counters); envelope `seq` |
| `resync` | server → client | – the client drops its cached rows; `snapshot_meta` and the window follow |
| `error` | server → client | `code`, `message`; connection stays open |

The first message must be `hello` within 10 seconds; the access token is never accepted in the URL.

Deltas are upserts or removals by `id` and must be applied idempotently: a delta may repeat a state that the snapshot already contained (changes committed shortly before the subscription are numbered after it).

## Windows and jumps

Clients request rows by position (`start`, `end`, end exclusive, at most 1,000 rows). The server answers in chunks of 200 rows, the requested window first; a new `window` replaces the previous one. To serve any position without `OFFSET`, the server keeps **anchors** per subscription – the sort key at every 1,000th position, computed in the database on demand (only every 1,000th key is returned) – and reads from the nearest anchor with keyset pagination. At most 4 chunks per subscription are unacknowledged.

## Close codes

| Code | Meaning | Client reaction |
|---|---|---|
| `4401` | access token expired | refresh token, reconnect, resume |
| `4426` | protocol version not supported | ask the user to update |

## Counters

`snapshot_meta.data` = `{ "total": n, "counters": { … } }`. The counter keys of each subscription type are defined by the owning domain's spec (e.g. jobs: `running`, `failed`; review: count per type and status). All values come from maintained counters, never from counting rows on request. Every `delta` of a subscription with counters carries the current `counters` along with `total`, so counter displays stay live without a new snapshot.

## Service availability

The stream `services` (all signed-in users, no parameters) lists the services the installation uses – currently the tagger – with `status` (`available`, `unavailable`, `incompatible`), `version`, `interface` and `message`; counters per status. Every server process checks the services and stores status changes with a change-log entry, so all connections receive the same deltas. Clients use it to hide features of unavailable services.

## Library lists

Seven streams for all signed-in users serve the library, plus a report and a storage summary for admins and the identification summary (`openspec/specs/library/spec.md`). The two entry streams deliver the one row of an artist or release (for page headers and deep links); the lists are one index range scan each; the sort keys are normalized (no case, no diacritics) and stored on the listed rows, and they compare bytewise on both engines (collation `"C"` on PostgreSQL). Row types are published with the message schema (`LibraryArtistRow`, `LibraryReleaseRow`, `LibraryTrackRow` in `packages/api-types`).

| Stream | Params | Sort key | Total | Counters |
|---|---|---|---|---|
| `library.artists` | – | sort name, id | artists | all four |
| `library.releases` | – | album artist sort name, title, id | releases | all four |
| `library.artist` | `artist_id` | id (one entry) | 1, or 0 if unknown | – |
| `library.release` | `release_id` | id (one entry) | 1, or 0 if unknown | – |
| `library.artist.releases` | `artist_id` | title, id | the artist's release count | – |
| `library.release.tracks` | `release_id` | disc number, track number, id | the release's track count | – |
| `library.tracks` | – | artist sort name, title, album title, id | tracks | all four |
| `library.superseded` (admins) | – | path, id | superseded files | `superseded_files`, `superseded_bytes`, `superseded_managed_files`, `superseded_managed_bytes` |
| `library.identification` (editors, admins) | – | one summary row | 1 | recordings per identification outcome |
| `library.storage` (admins) | – | one summary row | 1 | `referenced_files`, `referenced_bytes` (active referenced originals) |
| `quality_analysis.summary` (editors, admins) | – | one summary row | 1 | active originals per quality status and unanalysed |
| `library.maintenance` (admins) | – | started, id (newest first) | maintenance runs kept (the newest 30) | – |
| `library.maintenance.findings` (admins) | `run_id` | path | the run's findings | the run's counts and sizes |
| `review.items` (editors, admins) | `status`, `type`, `origin`, `confidence` | confidence, created, id | entries matching the filter | `status.*`, `type.*` |
| `tagging.changes` (editors, admins) | – | created, id (newest first) | change sets | `pending_writes`, `failed_writes` |
| `tagging.conflicts` (editors, admins) | `status`, `field`, `release_id`, `artist_id`, `source` | confidence, created, id | conflicts matching the filter | `status.*` |
| `playback.state` | – | one row (the queue of this device, or of the zone it controls) | 1, or 0 before the first start | – |
| `playback.queue` | `generation` | position, id | the queue's entries | – |
| `playback.outputs` | – | system address, kind (system, zone, room), name, external ID | all output systems, zones and rooms | `output_system`, `output_zone`, `output_room` |
| `offline.marks` | – | marked at, target type, target ID | the marks of this account on this device | – |
| `sources.services` | – | configuration order, id | configured source services | `available` |
| `sources.orders` (editors, admins) | – | created, id (newest first) | download orders | – |
| `sources.order.items` (editors, admins) | `order_id` | position, id | the order's tracks | – |
| `search.artists`, `search.releases`, `search.tracks`, `search.works` | `q`, optional `release_id`, `artist_id` or `work_id` | rank bucket, list order, id | matches, capped at 10,000 | `capped` (1 above the cap) |
| `works.list` | `type`? | sort title, id | works of the type | `all`, `original`, `arrangement`, `medley`, `adaptation` |
| `works.work` | `work_id` | id (one entry) | 1, or 0 if unknown | – |
| `works.work.contents` | `work_id` | position, id | the work's originals (relations it is the source of) | – |
| `works.work.containers` | `work_id` | source sort title, id | works that contain, arrange or include it | – |
| `works.work.recordings` | `work_id` | artist sort name, id | linked recordings | – |
| `works.recording` | `recording_id` | sort title, id | the recording's works | – |
| `works.persons` | – | sort name, id | persons | – |
| `works.person` | `person_id` | id (one entry) | 1, or 0 if unknown | – |
| `works.person.works` | `person_id` | role, sort title, id | the person's credits | `composer`, `lyricist`, `arranger` |
| `publishers.list` (admins) | – | folded name, id | publishers | `active` |
| `publishers.editions` | `work_id` | publisher name, title, id | the editions of a work | – |
| `publishers.searches` (editors, admins) | `work_id` | folded publisher name, id | active publishers, empty without one | – |

The four library counters are `artists`, `releases`, `tracks` and `recordings`; all are maintained in the writing transaction. Track rows show the recording's active original with its effective quality and quality status (both null until analysed; the effective quality only after a high-confidence result); superseded files (kept after a better file replaced them; rows carry their `storage_mode`, and only managed ones can be deleted, ADR 0021) appear only in `library.superseded`. A change that alters what other rows show or sort by (e.g. an artist rename) writes one change entry per affected row, so each of them receives a delta. The filtered lists ignore changes of rows outside their filter; when a row leaves a filtered list, the library writes an extra entry of type `release.moved` or `track.moved`, which the list of the former parent answers with `remove`.

## Works

Works, persons and their links are shared (spec: works). Change entries: `work` (the work's fields, its credits, links and relations as they show in its rows), `person`, `work_credit`, `work_relation` and `recording_work`; credits and links are named by their own ID, so a removal reaches the lists as `remove`. A rename or merge of a person writes a `work` entry for every credited work. Rows: `WorkRow` (title, type, composers and lyricists, arrangers, instrumentation, grade, duration), `WorkDetailRow` (plus credits with person IDs and roles, ISWC, MusicBrainz ID and counts), `WorkContentRow` (relation type, position, the original's `WorkRow`, a playable `track` of one of its recordings or null, and the `acquire_query` for the source search), `WorkContainerRow`, `WorkRecordingRow` (the recording with one of its tracks), `RecordingWorkRow`, `PersonRow` and `PersonWorkRow`. Editing goes over REST (editors, admins): `POST /api/v1/works`, `PATCH`/`DELETE /api/v1/works/{id}`, `PUT /api/v1/works/{id}/credits`, `POST /api/v1/works/{id}/relations` (`cycle` refused), `DELETE /api/v1/works/relations/{id}`, `PUT /api/v1/works/{id}/relations/order`, `PUT`/`DELETE /api/v1/works/{id}/recordings/{recording_id}`, `PATCH /api/v1/persons/{id}` and `POST /api/v1/persons/{id}/merge`.

## Library maintenance

`library.maintenance` lists the maintenance runs (`MaintenanceRunRow`: trigger, status `running`/`done`/`held`/`reported`/`failed`, options, safety limit, and files and bytes per class – orphans, leftovers, missing originals – and per outcome – deleted, listed). Every step of a run writes one change entry for the run, so the row follows live. `library.maintenance.findings` lists one run's files (`MaintenanceFindingRow`: kind, size, outcome) by path; findings are written and updated in batches with one change entry per finding (`openspec/specs/library/spec.md`, Maintenance result). The schedule and options are read and changed over REST (`/api/v1/maintenance/schedule`).

## Review list

The stream `review.items` (editors and admins) lists the entries of the review list (`openspec/specs/review/spec.md`) of one status, optionally of one type, origin and confidence (params `status` – default `open` –, `type`, `origin`, `confidence`). Rows (`ReviewItemRow`) are ordered by confidence (high first), creation time and id and carry the producer's display values (`summary`: subject, current and proposed value), the typed `evidence` and `proposal` of the entry type (their schemas are published under `parts` in the message schema, e.g. `RecordingMatchEvidence`), the decision (user name, time, `note`), the answers of a type with two (`choices`) and whether the type can be applied right now (`applicable`). Counts come from maintained counters per type, origin, confidence and status: `total` is the filtered count, `counters` holds `status.<status>` (other filters applied) and `type.<type>` (other filters applied). Every insert and decision writes one change entry for the entry; a list answers an entry outside its filter with `remove`, so its counts follow every change. Decisions are made over REST (`POST /api/v1/review/decisions` with `ids` or a `rule`); selections and decisions that touch files run as the job `review_decision`.

## Tag editing

Edits are made over REST (`POST /api/v1/tagging/edits`: selected tracks or a list rule, fields per level – recording, release, track –, `preview` for the count; up to 50 tracks directly, more as the job `tagging_bulk`), and the tag editor reads the current values with `POST /api/v1/tagging/values` (`openspec/specs/tagging/spec.md`). The rows of the affected lists follow by the library's change entries (a recording edit reaches its tracks in every context, a release edit its album row and tracks, a move `track.moved`). The stream `tagging.changes` lists the change sets newest first (`ChangeSetRow`: kind `edit`/`undo`, user, summary of the fields, items and changed, whether it can still be undone); every change set and every change of the queue of file writes (counters `pending_writes`, `failed_writes`) writes one change entry. Undo: `POST /api/v1/tagging/changes/{id}/undo` (job `tagging_undo`, with the skipped fields in its result).

Tag conflicts (automatic values for protected fields) are review entries of type `tag_conflict` (`ReviewItemRow`, proposal `TagConflictProposal`: field and value); `review.items` leaves them out and `tagging.conflicts` lists only them, filtered by one group. The groups with their counts come over REST (`GET /api/v1/tagging/conflicts/groups?by=release|artist|field|source`, largest first); decisions and group decisions use `POST /api/v1/review/decisions` with a rule such as `{ "type": "tag_conflict", "release_id": … }`.

## Playback

Each user has one play queue per device (`openspec/specs/playback/spec.md`); both streams show the requesting user's queue on the requesting device only. `playback.state` is one row (`PlayQueueStateRow`): the queue's `generation`, the current entry with its track row (`current`), the next entry (`next_entry_id`), `position_ms`, `playing`, the number of entries and `shortened` (the last start was cut to 10,000 entries). `playback.queue` lists the entries (`PlayQueueEntryRow`: entry id, position, the `LibraryTrackRow` of the track) of one generation: replacing, renumbering or clearing the queue changes the generation instead of sending one delta per entry, and the client subscribes again with the new one. Insertions, moves and removals send deltas; track changes reach the entries through `track` events. Change entries are `play_queue` and `play_queue_entry` (scope `user`; entry IDs are integers, carried in the change entry as the UUID with that value).

While a device controls an output zone (`PUT /api/v1/playback/output`), both streams show the zone's queue instead, which everyone controlling the zone shares; its change entries are `shared`. The state row keeps its ID (the user device) and carries `output_zone_id`, so the client switches between playing itself and being a remote control without a new subscription. `playback.outputs` lists every output system, then its zones and rooms (`PlaybackOutputRow`, `kind`): a system's `state` and the `reason` it is unreachable, a zone's `online`, volume, mute and formats, a room's zone (`zone_id`, none when unassigned), volume and mute. Change entries are `output_system`, `output_zone` and `output_room` (scope `shared`); a system's change also updates its zones and rooms, since their `online` depends on it.

The queue is changed over REST: `POST /api/v1/playback/queue` (`mode` `replace` with a `start` track, `next` or `append`; tracks as `ids` or a list `rule` like the bulk edits, taken in the list's order), `POST /api/v1/playback/skip` (`by` 1 or -1; at the end playback stops on the last entry; with `from_entry_id`, the entry the skip starts from, nothing is changed or counted if another entry is current, so the skip may be sent again), `PUT /api/v1/playback/state` (the client's report of current entry, position and whether it plays; `counted` if an app has counted the play of the entry itself), `DELETE …/queue/entries/{id}`, `POST …/queue/entries/{id}/move` and `DELETE /api/v1/playback/queue`. `POST /api/v1/playback/urls` returns per entry a signed URL (one hour) of what this device receives, the delivered `format` and whether it is `transcoded` (spec: transcoding): the original (`GET /api/v1/media/originals/{id}`) or a transcode (`GET /api/v1/media/transcodes/{track_id}/{variant}`, `variant` `aac-128` … `aac-320` or `alac`). The decision uses the device's bitrate setting (`/api/v1/me/device-settings`) and the formats the device reported in `hello` (`formats`, e.g. `["aac", "flac", "mp3"]`; without a report AAC and MP3 are assumed). Requesting URLs starts the transcodes they need, so the next entry is prepared ahead. A complete transcode is served with range requests, as the copy with the track's context tags once the tagger has written it; a transcode in progress is streamed as fragmented MP4 while FFmpeg writes it (no ranges until it is complete). A URL is `null` when the track has no original or its transcode failed. Media endpoints need no auth header. How long these addresses are valid is set with `ANTHOLOGY_MEDIA_URL_CLIENT_TTL_SECONDS` (1 to 3600).

The Android app's player follows the queue of its device itself and uses one endpoint, `POST /api/v1/playback/progress`, with a ticket in the header `Anthology-Player-Ticket` instead of a sign-in (spec: playback, Access of the app's player). The interface gets the first one from `POST /api/v1/playback/player-ticket`; every answer carries a new one, valid for 24 hours. The request names the entry the player is at (`entry_id`, null to ask what is current), `by` (1 or -1 to skip, 0 to report), `position_ms`, `playing` and the `addresses` it needs (`current`, `next`). Nothing changes if that entry is no longer current. The answer holds `current` and `next` (id, title, artist, album, duration, image and address), the server's `position_ms`, `zone` (the device controls a zone: the player ends) and the new `ticket`.

Downloads (spec: library, Context-tagged downloads, Album download) work the same way for every signed-in user: `POST /api/v1/library/tracks/{track_id}/download` writes (or finds) the copy of the track's original with the tags of that context and returns `url` (signed, one hour), `expires_at`, `file_name` (`NN Title.ext`, `D-NN` on albums with several discs) and `tagged`; `tagged: false` with `notice: "tagger_unavailable"` means the file is the untagged original. `GET /api/v1/media/downloads/tracks/{track_id}` serves it as an attachment with range requests. `POST /api/v1/library/releases/{release_id}/download` returns the same fields for `GET /api/v1/media/downloads/releases/{release_id}`, a zip (`Album artist - Title.zip`, uncompressed, one folder) streamed while it is written, without range requests.

## Offline content

Installed apps store marked albums and playlists (spec: offline). The server says so in `GET /api/v1/health` (`features` contains `offline`). `offline.marks` lists the marks of the requesting account on the requesting device (`OfflineMarkRow`: `target_type` `release` or `playlist`, `target_id`, `title`, `artist` for albums or `owner` for playlists, `cover` for albums, `track_count`, `created_at`). Change entries `offline_mark` have scope `device` with owner and device; renamed or changed albums and playlists update their rows. Marks of deleted albums and playlists, and of playlists no longer shared with the user, are removed by the server.

Over REST: `PUT` and `DELETE /api/v1/offline/marks/{release|playlist}/{id}` mark and unmark (every role; `404 unknown_target` for unknown targets and playlists the user may not see, `403 not_an_app` for devices of the type `web`). `GET …/marks/{type}/{id}/tracks?after=&limit=&known=` returns the tracks of a mark in its order, at most 500 per page: `tracks` (each the library track row plus `file_key` and an estimated `size_bytes`, both null without an original), `next_after` (the `after` of the next page, null on the last one; `422 invalid_cursor` for another value), `revision` (the order; if it changes between two pages, read from the start) and `version` (a hash of the rows of this page; with `known=<version>` the answer has `tracks: null`). `POST /api/v1/offline/files` takes at most three `track_ids` and answers per track with `status` `ready` (`file_key`, signed `url`, `expires_at`), `preparing` (ask again after a pause) or `unavailable` with `reason` `unknown_track`, `no_original`, `missing_file` or `transcode_failed`. The quality is the offline bitrate of the user device (else its streaming bitrate) with the formats the device reported. A `file_key` (`{audio_file_id}-{original|alac|aac-<bitrate>}`) names the audio, not the exact bytes; `POST /api/v1/playback/urls` returns it too.

What happened without a connection is sent afterwards. `POST /api/v1/plays` (`now`: the client's time, `plays`: at most 500 of `id`, `track_id`, `recording_id`, `played_at` and, for the play during which the connection broke, `entry_id`): each `id` is added once per user, an entry the device's queue has counted is left out, a deleted track counts for its recording. `POST /api/v1/favorites/changes` (`now`, `changes`: at most 500 of `target_type`, `target_id`, `favorite`, `changed_at`): the later change wins; unknown targets are skipped. Times are corrected by the difference of `now` to the server's clock and are never in the future. `POST /api/v1/playback/queue/takeover` (`track_ids` in order, at most 10,000; `current`: index, null only for an empty queue; `position_ms`, `playing`, `counted`: whether the app has counted the current play) replaces the device's queue, lets go of a zone, and answers `generation` and `current_entry_id`; tracks that no longer exist are dropped, and if the current one is gone, the next one becomes current at position 0 (none left: no current entry).

## Personal data

Playlists, favorites and history are personal (spec: personal-data). `personal.playlists` lists the user's own playlists and every shared one (`PlaylistRow`: `mine`, `visibility`, the owner's name, `folder_id` only for the owner, counts, and the `generation`); `personal.playlist_folders` the user's folders. `personal.playlist.entries` (parameters `playlist_id` and `generation`) pages one playlist by `(position_key, id)`: fractional keys, so an insert sends one delta per new entry and never renumbers. When keys are rebalanced, the playlist's generation changes and the client subscribes again. Its meta has the count and `counters.duration_ms`. Each row has the track's row in its context, `added_by` and `added_by_name`. Change entries `playlist` and `playlist_entry` have scope `user` (owner) for private playlists and `shared` for shared ones; a change of visibility is recorded in both scopes, so users who lose access receive a removal. Edits answer with an `edit_id` for `POST /api/v1/playlists/edits/{id}/undo`. `personal.favorites` (key: target type, target ID) and `personal.history` (newest first; plays are counted by the server from queue positions) use scope `user`.

## Covers

Release and track rows carry `cover`: the image ID of the front cover in the row's context (a track uses its recording's own cover, else its release's), or null (spec: covers). Images are not sent over the WebSocket. A client asks once for an image grant (`POST /api/v1/covers/grant`): query parameters signed over the prefix `/api/v1/media/images` for its user device, valid for an hour, renewed before they expire. It then builds `/api/v1/media/images/{image_id}/{size}?{params}` for every image itself, with `size` 64, 256, 600 or `full` and optionally `format=jpeg` (default WebP). An image ID always names the same content, so the responses are `immutable`. Lists request images only for the rows of their window. Changing a cover changes the release or recording row (change entries `release`, `recording`); gallery changes are `release_image` entries (scope `shared`), and the gallery itself is `GET /api/v1/releases/{id}/images`.

## Sources

`sources.services` lists every configured source service (`SourceServiceRow`: name, source, short name, version, capabilities, login needed and state, `available` and the `problem` of an unavailable one: `unreachable`, `incompatible`, `login_failed`, `login_missing`) for every signed-in user; clients offer only the available ones and show the problems in the source status view, which users open explicitly. Every change of a service's state writes one change entry (`source_service`). Search and links go over REST (editors, admins): `POST /api/v1/sources/search` (results per service, each with its own error, e.g. `timeout`) and `POST /api/v1/sources/resolve` (`url`, or `service` and `ref`; tracks with their duplicate status `present`, `better` or `new`). Logins: `GET`/`PUT`/`DELETE /api/v1/sources/services/{id}/login` (admins; answers with the field names, the names of the stored fields and the state, never the values; an empty field in `PUT` keeps its stored value; `PUT` is for the login method `fields` only). `DELETE` also ends the session in the service and answers `session`: `ended`, `pending` (the service did not get the logout; it is repeated until it does, the source stays unavailable and `GET` reports `logout_pending`) or `may_exist` (the service offers no logout). Services with `login_method` `device` are logged in with `POST`/`GET`/`DELETE /api/v1/sources/services/{id}/login/device` (start or join, state, cancel; admins), which pass through to the service. These calls answer `409` with `incompatible` for a service with another interface version, and `409` with `busy` while another login or logout of the service is running. Orders: `POST /api/v1/sources/orders` (`service`, the resolved item's `ref`, the selected track `refs`, `quality`; the server resolves the item again and checks every track against the library) creates the job `source_download` with one item per track. `sources.orders` lists the orders newest first (`OrderRow`: title, service, status `downloading`/`importing`/`done`/`failed`, counts total, done, running, waiting, failed); `sources.order.items` the tracks of one order (`OrderItemRow`: state, `waiting_reason` of a waiting item (`rate_limited`, `login_missing`, or `null` while the service does not answer), progress, outcome `new`, `replaced`, `already_present`, `not_better_than_existing`, `needs_review`, `failed`). Every change of an order or item writes a change entry (`download_order`, `download_order_item`). Cancelling the job of an order (`POST /api/v1/jobs/{id}/cancel`) ends its open items as `failed`; without a downloaded track the order is `failed`, else it goes through `importing` to `done`; its `message` is `cancelled`, as is that of the items whose track was not finished. Clients show both as cancelled rather than failed. Track rows carry the `source`, `source_short` and `retrieved_at` of their original. The source service interface itself is described in `docs/architecture/source-service-api.md`.

## Publishers

`publishers.list` (admins) holds every publisher (`PublisherRow`: name, country, website, adapter type, `status` `active`, `inactive` or `unavailable` (its adapter type is not installed), rate limit, last query, state and failure code of the last test search). Every change of a publisher and the start and end of a test search write one change entry (`publisher`). The administration goes over REST (admins): `GET /api/v1/publishers/adapters` (the adapter types with the fields of their configuration), `POST /api/v1/publishers`, `GET`/`PATCH`/`DELETE /api/v1/publishers/{id}`, `GET`/`POST /api/v1/publishers/{id}/test` (the last test search with its hits and requests; start one with `title` and optionally `person`, or get the running one), `POST /api/v1/publishers/{id}/activate` (`terms_confirmed`) and `…/deactivate`. An invalid configuration answers `422` with `{"code": "invalid_config", "field", "reason"}`; activation answers `409` with `adapter_unavailable`, `test_required` or `terms_required`; a name in use `409` `duplicate_name`. A test search is the job `publisher_test`; its title and messages name the publisher and the outcome only.

`publishers.editions` (every signed-in user) lists the publications that are editions of a work (`WorkEditionRow`: publisher name, title, order number, ISMN, instrumentation, grade, duration, product link and `fetched_at`, when the page was read). Linking, unlinking, renaming a publisher and a changed publication write one change entry `work_edition` named by the publication; a list answers one that is no edition of its work with `remove`. `publishers.searches` (editors and admins) has one row per active publisher with the last search of the work there (`PublisherSearchRow`: `outcome` `found`, `nothing_found` or `failed`, the failure `code`, `matches`, `searched_at`) and the `job_id` of the running manual search. It follows `publisher_search` entries (named by the work), changes of publishers (an inactive one is removed) and of jobs. The routes (editors, admins): `POST /api/v1/works/{id}/publisher-search` answers `202` with the `job_id` of the search, the running one if there is one, `404`, or `409` `no_active_publisher`; `DELETE /api/v1/works/{id}/editions/{publication_id}` unlinks an edition and `PUT` undoes it (`404` if there never was a link). A manual search is the job `publisher_search` (one item per active publisher), the daily one `publisher_catalogue` (schedule `publisher_catalogue_daily`, one job per publisher); item messages are the outcome or failure code, or the reason why nothing was stored (`deleted`, `deactivated`, `changed`, `adapter_unavailable`, `work_deleted`, `skipped`). Work assignments are review entries of type `work_assignment` (`WorkAssignmentProposal`, `WorkAssignmentEvidence`) with origin `publisher`; the parameter `source` with a publisher's ID without hyphens selects those of one publisher, and the counts then are counted rather than read from the counters.

## Search

The search (`openspec/specs/search/spec.md`) is one stream per item type with the library's row types, so the client shows results with the library rows. `q` is the search text in the syntax of `docs/architecture/search-syntax.md`; the server parses it (`GET /api/v1/search/parse` returns the tokens with errors, which the client shows as chips and hints) and leaves out invalid tokens. The context restricts the results to one release (tracks only) or one artist (releases and tracks). Rows are ordered by rank bucket (0 whole words, 1 prefixes, 2 typo replacements), then the library list order, then id; the key is `[bucket, sort key, id]`. `total` counts at most 10,000 matches (counter `capped` is 1 when there are more) and the list ends there; every delta carries the capped count again. A change of an artist, release, track, recording or original re-evaluates the affected items: an item that matches is upserted, any other is removed (also items that were not listed, which clients ignore). Typing re-subscribes; search results are not kept in the local cache. A search is also a bulk-edit rule: `{ "list": "search", "q": …, "release_id": … }` selects all matching tracks without the cap.

## Library imports

The stream `library_import.imports` (admins, no parameters) lists the folder imports newest first (`created_at`, `id`; total = number of imports) with status (`scanning`, `reported`, `importing`, `done`, `cancelled`, `failed`), mode, whether the originals will be managed, whether replaced managed originals are deleted (`delete_replaced`), and the stored report: files and bytes per category, the storage the import adds and, after the import, the imported and failed files (`openspec/specs/library-import/spec.md`). Every status or report change writes one change entry, so the row is updated by a delta; job progress comes from the `jobs` streams.

## Change sequence and visibility

- One global, monotonically increasing change sequence covers shared data, personal data, jobs and devices.
- Each change log entry has a scope: `SHARED` (all users), `USER` (owner only), `DEVICE` (one device only).
- The server sends a delta only to connections that subscribed to the affected data and may see it.

## Several server processes

Change sequence numbers are assigned after commit by a single sequencer (outbox pattern, PostgreSQL advisory lock), so they appear in commit order. Every server process reads the numbered change log and delivers deltas to its own connections; clients may be connected to any process. Several processes require PostgreSQL.

## Resume and retention

- `hello` carries the client's last change sequence. If it is within the change log retention (default 7 days), the server sends the missed deltas.
- Otherwise each subscription receives `resync`, then `snapshot_meta` and the rows of the visible window.
