# Design

## Context

`users.service.refresh` compares the presented secret with `user_devices.refresh_token_hash`. A match rotates it; anything else signs the device out. Access tokens are stateless (JWT with `sub`, `ud`, `role`); each request checks the device through `SessionCache`, which holds the row's outcome for a few seconds per process and is dropped by the change feed.

## Decisions

### 1. The replaced hash stays until its replacement is used

`user_devices` gets `previous_refresh_token_hash` (null: none is accepted) and `renewal` (integer, 0 for existing rows). `refresh`, under the row lock it already takes:

| Presented secret | Result |
|---|---|
| the current one | `previous` = the current hash, a new current one, `renewal` + 1 |
| the previous one, if any | a new current one, `previous` stays, `renewal` + 1 |
| any other | the device is signed out, as today; `previous` = null |

A device whose answers get lost several times keeps coming with the same token, so `previous` stays in the second row. A sign-in and a sign-in code set `previous` to null: they replace the token without a renewal.

There is no time limit: a phone may be without a network for hours after the lost answer, which is the case this is for. The first use of the replacement ends the time, normally within the same second.

### 2. The access token names its renewal

"Used" must include the access token, or the replaced refresh token would stay good until the next renewal, almost the whole life of an access token. The access token gets the claim `rn` with the row's `renewal`. `SessionInfo` gets `unconfirmed`: the row's `renewal` while `previous` is set, else null. Where a request or the live connection has been authenticated, and `rn` equals `unconfirmed`, `previous` is set to null in one `UPDATE … WHERE id = … AND renewal = rn`, and the entry in the cache is replaced. That is one write per renewal, not per request.

- One function in `users.service` does it, called by the dependency for requests (`api/deps.py`) and by the live connection when it takes a token (`sync`): both already ask `SessionCache` there. No other module knows of it.
- `refresh` drops the entry of its device in the cache, so that the first request afterwards sees `unconfirmed`. Another process may hold an older entry for up to its lifetime; then a later request confirms. This never signs anyone out, it only keeps the replaced token good a little longer.
- An access token without `rn` (issued before the update) confirms nothing.
- The write must not fail the request: if the database is locked, it is left to the next request.

Signed media addresses and the player ticket are not proof of the sign-in's owner having the new token (they can be older) and confirm nothing.

### 3. What a thief gains

Today a stolen, replaced token signs the device out at once. Now, if it is used between a renewal and the first request with the new token, the thief gets a session. The device then comes with a token that is neither current nor previous: both are signed out. This is the price the maintainer agreed to. Outside that time nothing changes.

## Alternatives

- **A fixed grace period** (for example 60 s after the replacement): does not help a phone that is offline for longer, and is open to a thief even when the new token is already in use.
- **The client confirms the receipt** with a request of its own: a further call for all clients, and older apps would never confirm.

## Risks

- A request that is under way with an access token of the renewal before does not confirm: its `rn` is older. The next one does.
- `record_change` for every renewal would tell all processes at once, but would also tell every client about its device's row: not done, see decision 2.

## Migration

`0037`: both columns, `renewal` with server default 0. Downgrade drops them; a device in the middle of an interrupted renewal then has to sign in again.
