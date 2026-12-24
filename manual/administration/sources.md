# Source services

Source services are optional, separate containers that offer music from other sources – for example streaming services or online shops. They live in their own repositories (organisation `anthology-sources`) under their own licenses; Anthology talks to them through a documented interface (see [Source service API](/source-api/)).

## Adding a source service

1. Add the service's container to the pod, with the imports volume mounted at `/data/imports`.
2. List its URL in `ANTHOLOGY_SOURCE_SERVICES` (comma-separated, e.g. `http://localhost:8420`).
3. Restart the server. It checks every service each minute; **Streaming › Source status** shows whether it is available and why not.

If a service needs a login, admins enter it in **Settings › Sources**. The values are stored encrypted and never shown again.

Some services ask you to confirm the login on the provider's own page instead:

1. Choose **Log in** in **Settings › Sources**.
2. Open the link, enter the code if one is shown, and confirm.
3. The settings show **Logged in** shortly after, and the source is available to everyone. If the link has expired, choose **Log in again**.

The service keeps this login itself, in its own volume; without that volume you have to confirm again after every restart.

While a login is pending, **Cancel** withdraws the link. If the service still reports no login shortly after you confirmed, choose **Log in again**.

**Log out** deletes the stored values and ends the session in the service. Until the service has confirmed the logout, the settings say so, the logout is repeated, the source stays unavailable, and a new login is only possible once the old session has ended. This happens if the service does not answer, or if it cannot delete its stored session; in the latter case, check that the state volume of the service is writable. Some services offer no logout: then the settings say that their session may still exist.

While a source is logged out, its unfinished orders wait and continue by themselves after the next login.

## Using sources

Editors and admins search a source or paste a link on the **Streaming** page. Anthology shows for each track whether you already have it, and in which quality. An order downloads the tracks in the background and imports them; the import confirms itself, and its outcome is shown per track.

<Screenshot name="source-search" alt="An album found at a source service, with its tracks" />

::: tip Your responsibility
Downloading from commercial services is subject to their terms. Anthology leaves the use of source services to you.
:::
