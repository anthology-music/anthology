# Proposal

## Why

The source service interface v1 only knows logins made of fields (user name and password). Tidal, the first source planned for `anthology-source-streamrip`, has no such login in streamrip: the user opens a link, confirms the device in the browser, and the tool receives tokens (OAuth device flow). Without this flow in the interface, the first real source service cannot be connected.

## What Changes

- A service declares its login method in `GET /v1/info`: `fields` (as today, the default) or `device`.
- Interface v1 gets additional endpoints for device logins: start, state and cancel. Every service with a login may offer a logout. The additions are backwards compatible; the interface version stays 1.
- Admins start a device login in the source settings, open the shown link (with the code, if the service gives one) and see the result without reloading. An expired or refused login says so and can be started again.
- Admins can log a service out. Removing a stored login now also ends the session in the service; until now only the stored fields were deleted.
- A logout that the service does not receive is remembered and repeated once the service answers; the source stays logged out until then.
- Download orders whose source is logged out wait visibly with the reason "login missing", free their job slot for other orders and continue by themselves after the login. Until now they retried every two seconds without showing why.
- A cancelled order ends visibly, asks the service to stop, imports the tracks that are already downloaded and deletes incomplete files. Until now the files stayed unused in the download folder and the order kept showing as downloading.
- Tokens of a device login stay in the service, in its own state volume. The core never receives them.
- The fake source service supports the device login for tests.

Not part of this change: the implementation in `anthology-source-streamrip` (its own repository), and logins per user (a source login stays shared by the installation).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `sources`: new requirements for the device login and the logout; "Credential protection" distinguishes fields stored by the core from sessions kept by the service; "Source service login" is limited to logins made of fields; "Source status" names the reason "login missing"; "Download orders" covers waiting for a login.
- `jobs`: new requirement for jobs that wait for something outside the system without occupying a slot.

## Impact

- **Domains:** `sources` and `jobs`.
- **Contract:** `docs/architecture/source-service-api.md`; a clarification in ADR 0017 on where sessions are kept.
- **Server:** `server/anthology/sources/` (client, service, API, orders, stream rows), `server/anthology/jobs/` (handler result, runner), regenerated `packages/api-types`.
- **Client:** source settings, order items, texts in German and English; manual page `administration/sources` in both languages.
- **Tools:** `tools/fake-source-service/`.
- **Data model:** new columns on `source_services` (login method, pending logout) and `download_order_items` (reason for waiting) and `download_orders` (outstanding clean-up); one migration is needed.
- **Dependencies:** none.
- **Non-functional requirements:** none; the state of a running login is only requested while an admin has it open.
