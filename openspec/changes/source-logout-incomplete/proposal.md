## Why

A source service that cannot delete its stored session (its state volume is read-only or broken) still holds tokens after a logout and would be logged in again after its next restart. The interface v1 does not say how it reports this, and the core takes such a logout for ended as soon as the service reports `logged_in: false`: it tells the admin "ended" and never asks again (issue #56).

## What Changes

- **Interface v1 (addition):** `POST /v1/logout` answers `204` only if nothing of the session is stored any more. A service that cannot delete the stored session ends the session in its memory and answers `500` with the new error code `logout_incomplete`. A repeated logout tries the deletion again, also when the service is logged out.
- **Core:** after `logout_incomplete` the logout stays outstanding and is repeated by every check, whatever `logged_in` says. The rules for all other errors stay as they are.
- **Settings:** the message about an outstanding logout no longer claims that the service has not answered; it says that the logout is not confirmed yet and is repeated.
- **Fake source service:** a test endpoint lets the deletion of the session fail.

Not part of this change: the use of the new code in `anthology-source-streamrip` (a separate repository; it answers `upstream_failed` until then).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `sources`: "Source service logout" also covers a service that cannot delete its stored session.

## Impact

- `docs/architecture/source-service-api.md`, `server/anthology/sources/service.py`, `tools/fake-source-service/`, client texts (German, English), the manual page on sources in both languages, `CHANGELOG.md`.
- No migration, no change to the shape of the server API (one description in `packages/api-types` changes) or the sync messages. Existing services keep working: they never send the new code.
