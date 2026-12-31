# Design

## Context

`users.service.refresh` compares the presented secret with `user_devices.refresh_token_hash`. A match rotates it; anything else signs the device out. Access tokens are stateless (JWT with `sub`, `ud`, `role`); each request checks the device through `SessionCache`, which holds the row's outcome for a few seconds per process and is dropped by the change feed.

## Decisions

### 1. The replaced hash stays until its replacement is used

`user_devices` gets `previous_refresh_token_hash` (null: none is accepted) and `renewal` (integer, 0 for existing rows). `refresh` first takes the row with a write that changes nothing (`UPDATE … SET renewal = renewal WHERE id = …`), as `create_sign_in_code` does, because SQLite ignores `FOR UPDATE`; only then does it read and compare:

| Presented secret | Result |
|---|---|
| the current one | `previous` = the current hash, a new current one, `renewal` + 1 |
| the previous one, if any | a new current one, `previous` stays, `renewal` + 1 |
| any other | the device is signed out, as today |

A device whose answers get lost several times keeps coming with the same token, so `previous` stays in the second row. `_sign_in_on_device` (sign-in and one-time code) and `_revoke` set `previous` to null. `renewal` is never reset, also not by a new sign-in, so that an old access token never matches a later renewal; an access token from a sign-in carries the row's current `renewal`.

There is no time limit: a phone may be without a network for hours after the lost answer, which is the case this is for. In use, the first use of the replacement ends the time normally within the same second; if the device goes to sleep right after the renewal, when it wakes.

### 2. The access token names its renewal, and its first use confirms it

"Used" must include the access token, or the replaced refresh token would stay good until the next renewal, almost the whole life of an access token. The access token gets the claim `rn` with the row's `renewal`.

`SessionCache.authenticate(claims)` returns the `SessionInfo` or None. It checks device and user and confirms the renewal. Requests (`api/deps.py`) and the live connection (`hello` in `sync/api.py`, `auth` in `sync/connection.py`) call it instead of `get`. The cache keeps `renewal`, and whether a replaced token is still accepted, beside the `SessionInfo`, visible to nobody else. Signed media addresses and the player ticket keep using `get` and confirm nothing: they may be older than the renewal.

- **One write per renewal.** If `rn` equals the renewal in the cache and a replaced token is still accepted, the first call marks the entry as confirmed and starts `UPDATE … SET previous_refresh_token_hash = NULL WHERE id = … AND renewal = rn AND previous_refresh_token_hash IS NOT NULL` in a session of its own; others at the same time start none. The statement is harmless if it runs twice or late.
- **It does not hold up requests.** The call waits for the write for half a second at most; the write goes on without it. If it fails (a locked database), it is logged without the token and the mark is taken back, so that a later call tries again.
- **Several processes.** If `rn` is greater than the renewal in the cache, the entry is out of date and is read again. `refresh` drops the entry of its own process after the commit; dropped before, the old state could be cached again.
- An access token without `rn` (from before the update) confirms nothing, nor does one of the renewal before.

### 3. The client stores before it uses

`AuthSession.apply` makes the new access token usable (value, expiry, user, listeners) only after the refresh token is stored. If storing takes longer than three seconds (a prompt of the credential store), it goes on without waiting. A sign-out meanwhile still wins. Otherwise the live connection could confirm the new pair before it is stored, and an app that ends then would come back with a token that counts as stolen. The native part of the Android app stores before it answers already.

### 4. What a thief gains

Today a stolen, replaced token signs the device out at once. Now, if it is used between a renewal and the first use of its result, the thief gets a sign-in. Its first use confirms, and the token the device has is then neither current nor previous: at its next renewal both are signed out. The access token issued with the unused replacement works until it expires and confirms nothing, so the device notices after the life of an access token in use at the latest. This is the price the maintainer agreed to. Outside that time nothing changes; a device that never comes back never notices, as today.

## Alternatives

- **A fixed grace period** (for example 60 s after the replacement): does not help a phone that is offline for longer, and is open to a thief even when the new token is already in use.
- **The client confirms the receipt** with a request of its own: a further call for all clients, and older apps would never confirm.

## Risks

- **A late duplicate.** If a renewal reaches the server only after its repetition was answered, it replaces the pair the device already holds, and the device is signed out at its next renewal. No worse than today, not solved.
- **A crash of the computer.** A browser may write its storage to disk later than it says. A new sign-in can then still be needed.
- `record_change` for every renewal would tell all processes at once, but would also tell every client about its device's row: not done, see decision 2.

## Migration

`0037`: both columns, `renewal` with server default 0. Downgrade drops them; a device in the middle of an interrupted renewal then has to sign in again.
