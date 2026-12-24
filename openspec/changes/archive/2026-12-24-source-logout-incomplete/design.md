## Context

`SourceServices._logout_marked` (`server/anthology/sources/service.py`) clears `logout_pending` after an error if `GET /v1/health` reports `logged_in: false` and no device login is pending. This rule is meant for a service whose session is gone by itself (e.g. revoked by the provider) while its logout fails for another reason; without it a source could stay locked for ever. `health` describes the session in the service's memory, so it cannot show that a stored session is left.

## Goals / Non-Goals

**Goals:** a stored session that is left over is never reported as ended; the logout is repeated until it is deleted.

**Non-Goals:** other errors of a logout; showing the service's error text in the settings.

## Decisions

- **An explicit error code instead of a change to `health`.** Only the service knows that its storage failed, and it knows it at the logout. A `health` field would need an answer from services that do not have it.
- **The code decides, not the status.** `logout_incomplete` is checked before the rules for `404`/`405` and `logged_in: false`, so neither can end the logout. `health` is not asked in this case.
- **The rest follows from the existing marker.** `_logout_marked` raises the error, as for every session that cannot be ended: `forget_login` answers `pending`, the check keeps the source unavailable (`login_missing`), a new login is refused (`502` with `detail: logout_incomplete`, which the client already shows as "the old session could not be ended yet"), and the next check repeats the logout. No new state, column or API field.
- **After a restart** the service may load the left-over session and report `logged_in: true`. The marker is checked before `health`, so the source stays unavailable and the logout is repeated.
- **One text for an outstanding logout.** The settings do not distinguish an unreachable service from one that cannot delete its session; the text must be true for both.

## Risks / Trade-offs

- [The source stays locked until someone repairs the service's storage] → intended: a new login could not be stored either, and the manual says what to check.
- [A service answers `logout_incomplete` for ever by mistake] → same effect as a logout that always fails while a session exists; visible in the settings and the log.
