## Why

A device that was signed out from another one stays on its page: lists stop, requests fail, and the sign-in page comes only when the user opens another page. The state of the session is right, but the user does not see it.

## What Changes

- The client shows the sign-in page as soon as it learns that its sign-in has ended, and returns to the page after signing in.
- The server is unchanged: it already closes the connection of a signed-out device at once.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `users`: "Authentication and devices" gets a scenario for a device that is in use when it is signed out.

## Impact

Client only: `features/users/session.ts` (an event for a sign-in that ended without this client signing out), `router/guards.ts`, `App.vue`. In the web client another tab that signs out has the same effect. The manual says what happens.
