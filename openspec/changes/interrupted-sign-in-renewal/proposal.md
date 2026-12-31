# Interrupted renewal of the sign-in

## Why

Every client exchanges its refresh token for a new one before the access token expires. If the answer gets lost (the network goes at that moment, or the app ends before it has stored the new token), the client still has the old one. The server takes its next use for a theft and signs the device out, although nothing was stolen. This is rare, but a phone that changes networks meets it most, and no client can prevent it (found with the Android app, change `android-app`).

## What Changes

- The server accepts the replaced refresh token once more as long as nothing issued with its replacement was ever used. The client then gets a new pair; the unused replacement becomes invalid.
- As soon as the replacement is used, as a refresh token or through the access token issued with it, the replaced one counts as stolen, as today.
- Agreed with the maintainer on 2026-12-31, with its price: a stolen token that is used in exactly that short time is noticed only when the real device comes back, which is then signed out together with the thief.

Not part of this change: other lifetimes of tokens, a notice to the user about a suspected theft, several tabs of one browser that renew at the same moment (they gain from this, but it promises nothing for them).

## Capabilities

### Modified Capabilities

- `users`: requirement "Refresh token rotation"

## Impact

- Server: `users` (refresh, session check), `core/security` (access token names its renewal), one migration (two columns of `user_devices`). The answers of the API do not change.
- Clients: no change; all of them already keep the old token when no answer comes, and try again.
- Tests: `server/tests/test_users_auth.py`.
