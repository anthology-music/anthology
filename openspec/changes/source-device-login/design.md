# Design

## Context

See `proposal.md` for the motivation. What shapes the approach:

- `SourceServices._observe` sends the stored fields whenever a service reports `logged_in: false`. A device login cannot be repeated that way: it needs a person.
- streamrip's Tidal client requests a device code, gets a complete verification link (without a scheme and without a separate user code), polls about every four seconds, and then holds an access and a refresh token. The access token lasts about a week and is renewed with the refresh token.
- Several server processes may run on PostgreSQL, so a pending login must not live in the memory of one core process.
- `forget_login` deletes the stored fields but leaves the service's session running.

## Goals / Non-Goals

**Goals:** a generic flow without code for individual services; compatible with services and cores that only know fields.

**Non-Goals:** redirect-based OAuth (needs a public callback address); several accounts or login methods per service; authentication between the core and services (the pod network stays the trust boundary, as today).

## Decisions

### 1. Extend v1 instead of starting v2

`info.login` gets `method` (`fields` or `device`, missing means `fields`). A device login sends `"fields": []`. Unknown fields are ignored by contract, so an older core shows such a service as "login missing" instead of failing. An unknown method is treated as a login that this core cannot perform: "login missing", without a form.

### 2. Endpoints of the service

| Endpoint | Answer |
|---|---|
| `POST /v1/login/device` | starts a login, or returns the pending one |
| `GET /v1/login/device` | the latest login |
| `DELETE /v1/login/device` | cancels a pending login (`204`, also when none is pending) |
| `POST /v1/logout` | ends the session (`204`, also when logged out) |

`POST` and `GET` answer with the same object:

```json
{"state": "pending", "verification_url": "https://link.example/ABCDE", "user_code": null,
 "expires_at": "2026-01-01T12:05:00+00:00", "interval": 4, "message": null}
```

`state` is `none`, `pending`, `done`, `expired`, `denied` or `failed`; link, code, expiry and interval are `null` unless it is `pending`. `interval` is how often the caller may ask, in seconds. A service without a device login answers `404` with `not_found`; `POST /v1/login` on a device service answers `422` with `invalid_request`. An existing session stays valid until a new login is `done`.

Logout is mandatory for device logins and optional for field logins. A `404` or `405` counts as "not supported": the core reports that the session may still exist and does not repeat the logout.

If the provider cannot be asked, `POST` answers `200` with `failed` and a `message`, not an error. `logged_in` becomes `false` only when the session is lost, not when the provider is temporarily unreachable during a renewal. `GET` never triggers a request to the provider, since several admins may ask at once. The contract also names the limits the core applies: `interval` 1 to 60 s, `user_code` 64, `message` 500 and `verification_url` 2048 characters.

*Alternative:* put the link into the answer of `POST /v1/login`. Rejected: it mixes two flows in one answer and leaves cancelling and state without a place.

### 3. The service polls the provider and holds the pending login

The service knows the device code and the provider's limits. The core passes requests through and stores nothing about a pending login, so any core process can answer. A service that restarts during a login reports `none`; the admin starts again.

*Alternative:* a job in the core. Rejected: a job adds state for a flow of a few minutes that a person watches anyway.

### 4. Tokens stay in the service

The service writes its session to its own state volume, readable only by its user, and renews it itself. The rule "services never return credentials" stays without exception, and token formats stay out of the core. ADR 0017 says that credentials stay in the core; it is clarified: login *fields* are stored by the core, *sessions* by the service.

*Alternative:* the service returns an opaque session that the core stores encrypted and sends back after a restart. This gives one encrypted place and services without a volume, but tokens would travel over an interface without authentication, and every renewal would have to be reported back. Rejected.

### 5. Core API (admins)

- `POST`, `GET` and `DELETE /api/v1/sources/services/{service_id}/login/device` pass through to the service. Only the documented fields are copied. A `verification_url` that is not `https` with a host turns the answer into `failed`, since it becomes a link in the client.
- The routes hold the role check, the 404/409/422 answers and the error mapping only; the link check, the reading of the answers and the rule below live in `sources/service.py` (or a module beside it). An incompatible service is refused with `409`. `PUT …/login` and the form are for the method `fields` only (or `null` with fields, for rows not checked since the migration).
- When `GET` sees `done`, the core checks the service at once, so the change reaches every client through `sources.services`. If nobody asks any more, the regular check finds the session (every 10 seconds while a service is unavailable).
- `DELETE /api/v1/sources/services/{service_id}/login` deletes the stored fields, calls `/v1/logout` and checks the service. It answers `200` with `{"session": "ended" | "pending" | "may_exist"}` instead of `204` (decision 8).
- `LoginOut` and the stream row get `login_method`; `login_required` becomes true for device logins, which have no fields.

`_observe` never calls `/v1/login` for a device service; `logged_in: false` gives the existing reason `login_missing`.

### 6. Data model

`source_services.login_method` (string, nullable; `null` means no login), filled by the next check; `source_services.logout_pending` (boolean, not null, server default false) and `session_lease_until` (nullable); `download_orders.cleanup_pending` (boolean, not null, server default false); `download_order_items.waiting_reason` (`rate_limited` or `login_missing`, nullable). The migration takes the next free revision when it is implemented: `publishers-core` plans `0026` as well, so whichever is merged second is renumbered.

### 7. Client

The settings show "Log in" for device services, then the link (new tab, `rel="noopener noreferrer"`), the code with a copy button if present, and the remaining time. The client asks for the state at `interval`, with a minimum of two seconds, only while the login is pending and the settings are open. It clears the message of an earlier logout when a login starts, offers the start again if the service is still logged out shortly after `done`, treats a login as expired when its time is over and the service does not answer, and shows failed cancels and logouts. Order items show "waiting (login missing)" from `waiting_reason`. Progressive loading is not affected: rows get fields, no list changes.

### 8. A logout is never lost or undone

**Marker.** `forget_login` deletes the fields and, in the same transaction, sets `logout_pending`, `available = false`, `logged_in = null` and `problem = login_missing` with a change entry. Then it logs the service out. While the marker is set, the source is unavailable (`login_missing`, or `unreachable`), whatever `health` says, and every check repeats the logout first.

**Lease.** Calls that change the session (logout, field login entered or repeated, start of a device login) must not overlap, also across processes. They take `source_services.session_lease_until` with one conditional `UPDATE` (free or expired; 20 s; the HTTP calls below it have a total timeout of 15 s), read marker and stored fields again, act, and release the lease only if it still holds their value. No row lock spans a request.

- With the marker set, only a logout may act, or a new login that logs out first. If that logout fails, the login is refused with the service's error and nothing is stored.
- `forget_login` sets the marker without the lease, then waits a few seconds for it; without it the answer is `pending` and the next check does the logout.
- A login that does not get the lease within a few seconds answers `409` with `busy`. `_observe` skips its login or logout when the lease is taken.
- Transactions that touch both tables lock `source_services` before `source_credentials`.

**Result of a logout.** Any 2xx is a success. `404` and `405`, recognised by the HTTP status, mean "not supported": the marker is cleared and the answer is `may_exist`, or `ended` if `health` reports `logged_in: false`. On any other error the marker stays, unless `health` reports `logged_in: false` and the pending device login could be cancelled (or there is none). The contract requires that a logout deletes the local session and answers `204` even if the provider cannot be asked, so a correct service never gets stuck. An incompatible service gets no v1 call: marker and `incompatible` stay.

**Overlapping checks.** `check` compares the row before and after observing. If it changed meanwhile, the observation is discarded and repeated, a few times at most; then it is left to the next check.

`LoginOut` carries `logout_pending`, so the settings show the outstanding logout after a reload.

### 9. Orders wait for the login

**Contract.** While logged out, `POST /v1/download` answers `401` with `login_required`. A running task whose session ends becomes `waiting` with the new field `waiting_reason: "login_required"` (`"rate_limited"` for a rate limit; a waiting task without the field counts as rate-limited) and continues after the next login; a logout does not cancel tasks. `DELETE /v1/tasks/{id}` cancels a task (`204`); it is optional, the core ignores `404` and `405`.

**Items.** All unfinished items of the order get `waiting` with `waiting_reason: login_missing` in one update. When the order continues, those items go back to `queued` without a reason in one update. Writes happen only on a change, so retries cause no entries for order items.

**When to wait.** Before each request the handler asks `SourceServices` whether the source is logged out (marker set, or problem `login_missing`), so no download uses a session the admin has ended. In that case, on `login_required`, and when the service cannot be asked (`unreachable` or any error except `not_found`), the item asks to wait. In the last case the reason stays `login_missing` if it was set, otherwise it is `null`. Only a rate limit reported by the service keeps the slot, as today: it is short.

**Freeing the slot** (`jobs`, generic, knows nothing of logins). The handler returns an `ItemResult` with `wait_seconds` (30) and a message. After the whole batch has ended, finished items are counted as usual and the job is put back once, with the shortest wait. One transaction with a conditional `UPDATE` (`lease_owner` is this process and `status` is `running`) sets the job to `queued`, `lease_owner` to null and `lease_expires_at` to now plus the wait, and the waiting items to `queued` with their message; the counters per status change only if the update hit a row, `done_items`, `failed_items` and `progress` never. If it hit none (paused, cancelled, taken over), the runner releases as today. `_claim` already skips jobs with an unexpired lease, so no column is needed. Resuming clears `lease_expires_at` only when `lease_owner` is null; otherwise a job could run in two processes.

**End of an order.** `finish_downloads` runs only when the last item has ended (downloaded, skipped or failed), never after a wait, a pause, a cancel or a lost lease. Today it also runs after a pause during the last item and loses that track; this is fixed on the way.

**Cancel.** `jobs/service.py` gets a hook `on_cancelled(job_type, listener)`, called in the transaction of `cancel_job` and `stop_job`. `orders` uses it to end the open items (`failed`, message `cancelled`, no reason). Without a downloaded track the order ends as `failed` with the message `cancelled`. After the commit the task in the service is cancelled, best effort.

No finished track is lost; only incomplete files are deleted (both decided by the maintainer). While an order runs, every item whose track the task reports as `done` becomes `downloaded`, not only the followed one. The order's folder may contain a file the service is still writing, so it is never imported as a whole: finished files are moved into a folder of their own beside it (`<order id>-cancelled`, a rename in the same mount), which becomes the order's folder, and the usual import takes over from there. The order goes through `importing` to `done` and keeps the message `cancelled`. Items whose tracks were not finished stay `failed` with that message.

`download_orders.cleanup_pending` (boolean, not null, server default false) is set in the transaction of the cancel. The clean-up runs after the commit and again with every check of the service until it is done:

1. It reads the task, cancels it, and reads it again if the service still knows it. The files of all `done` entries are recorded on their items, also on those the cancel has ended.
2. The task is stopped if the service confirms the cancel (`204`), no longer knows the task, reports it as ended, or is no longer configured. While it is running (a service that cannot cancel), nothing else happens: the import waits for the task to end.
3. The import starts for the `downloaded` items and the recorded ones, which become `downloaded`. It also catches up if a crash prevented it.
4. Once the task is stopped and every recorded file is in an import, the order's original folder is deleted and the marker cleared.

If the service is unreachable, the tracks known so far are imported at once, and the folder stays until the service answers. Tracks found then go into a further import from a further folder (`-cancelled-2`), which waits until the running one has ended, so that neither touches the other's items. A file is recognised as a track only by the name the service reported for it: if the service has lost the task, complete files whose names the core never learned cannot be matched and are deleted with the folder.

The clean-up only deletes `<first import root>/anthology-downloads/<order id>`, built from the order's own ID, and never follows symbolic links. A failure is logged and affects neither the other orders nor the check, login or logout it ran with.

The client shows orders and items with the message `cancelled` as cancelled, not as failed; an order that ended as `done` with it as "cancelled, downloaded tracks imported". The stored statuses do not change.

Contract: a service writes each track under a temporary name (`.<name>.part`), renames it once it is complete, and deletes it when the item fails or the task is cancelled. A cancelled task answers `204` only when nothing is written any more, and stays readable with the tracks it finished. `sources` never writes job rows itself.

*Alternatives:* fail the order (the maintainer decided against it); poll inside the handler as today (two waiting orders would block every other order).

## Risks / Trade-offs

- [A removed service loses its outstanding logout with its row] → the admin removed the service; its volume goes with it.
- [Each retry of a waiting order writes about four change entries (some 11,500 a day, kept for 7 days), and the job shows as running for a moment] → acceptable for a few orders.
- [An order waits for ever if nobody logs in] → it is visible with its reason and can be cancelled.
- [Tokens lie unencrypted in the service's volume] → own volume, file mode 0600, documented in the contract; logout removes them.
- [Losing the state volume loses the login] → the admin confirms once more; the contract requires a volume for device logins.
- [The provider changes or blocks the flow] → only the service is affected; the core shows `failed` with the service's message.
- [Services write secrets into `message`] → the contract forbids it; the core shows the message to admins during the login.

## Migration Plan

Additive columns, no backfill. A rollback drops them; running services keep their sessions.
