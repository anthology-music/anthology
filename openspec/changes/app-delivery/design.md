# Design

## Context

See proposal.md. After `desktop-app`, a release holds `.deb`, `.rpm`, an NSIS installer and a universal `.dmg` with `SHA256SUMS`; the app knows one server, keeps its sign-in in the credential store and compares versions.

From Tauri's documentation: the updater needs a signature, which cannot be disabled; the endpoint can be set at run time, but only in Rust; TLS is enforced in production; for Linux only AppImage is described as an update format. A URL scheme is registered by the installed package; on macOS only from the configuration.

## Goals / Non-Goals

**Goals:** app and server of the same version; no address and no password to type; an update path in which a server cannot slip in foreign code; one page that the mobile apps can join.

**Non-Goals:** see proposal.md.

## Decisions

### Trust: the project's signature, not the server

The packages are signed with a minisign key (Ed25519), the format of Tauri's updater. The public key is part of the server's code and of the app's configuration.

- The release workflow writes `packages.json` (version, per file: system, architecture, kind, name, size, SHA-256, signature) and signs this list too. A file is accepted if the list's signature is valid, the list names the server's own version, and size and checksum match.
- *Alternative: put checksums into the server image.* The image would have to be built after the packages, and files put in by hand would need the same image.
- *Alternative: put the packages into the image.* Tens of megabytes more for every operator, most of whom use one system.
- The app verifies the update itself. A server, or someone between app and server, can therefore withhold an update, but not deliver anything the project did not sign.
- The private key exists only as a secret of the repository, in an environment restricted to version tags, and in the maintainer's backup. Pull requests and tests sign with a key made at run time. Without the key, installed apps can never be updated again; `docs/releasing.md` says how to create and keep it.

### Fetching packages

Server module `client_apps`: `packages.py` (list, verification, folder), `jobs.py` (job type `client_apps.fetch`), `api.py`.

- Source: the release `v<version>` of the project's repository on GitHub, a constant, over HTTPS; redirects only to GitHub's own hosts. The request names Anthology and its version as the user agent, and nothing of the installation.
- Triggered only by a user who asks for a package. The job shows progress, writes to a temporary file, verifies and renames. Two requests for the same file share one job.
- Kept in `<data_dir>/apps/<version>/`; folders of other versions are removed after the next successful fetch.
- By hand: an operator puts `packages.json`, its signature and the files into the same folder. They go through the same verification.
- `ANTHOLOGY_APPS_DOWNLOAD=false` switches fetching off; files put in by hand still count.
- Builds without a released version ("edge", from source): the page says that there are no packages for this build and links to the releases.
- Downloads use the existing signed media addresses, valid for a short time.

### The page "Apps"

A section of the settings for every signed-in user (feature `client-apps`):

- recognises the system from the browser and puts its package first; the others are listed below. For Linux it asks for the package type, because a browser does not know the distribution;
- states per package: available, being fetched (with progress), failed with the reason, not available;
- "Connect app", the operator's certificate if there is one, and the link to the project's releases;
- Android and iOS show that an app is not available yet. The mobile change fills this in.

In the app the same section shows only the app's own update state.

### Connecting

1. The web client asks `POST /auth/codes` with its session. The server stores only a hash of a random 256-bit code: valid for five minutes, once, for this user. A new code replaces the user's earlier ones.
2. The web client opens `anthology://connect?server=<its own origin>&code=<code>`. The code stands only in this link, never in an address the server or a proxy logs.
3. The app shows server and asks for confirmation **before it contacts anything**: any website can open such a link and could otherwise connect the app to a foreign server or account. An app that is connected already says what it would leave; the order of `desktop-app`, "Changing the server", applies.
4. The app checks the server as in `desktop-app` and redeems the code with its device data at `POST /auth/codes/redeem`. The answer is that of a sign-in; the device appears in "My devices".

- An app that already belongs to this server and is signed in says so and drops the code.
- Redeeming fails with one and the same answer for unknown, used and expired codes. Deactivated accounts are refused. Creating and redeeming go into the audit log, without the code.
- If no app opens the link (a browser cannot tell), the page shows the address to type and the way to the packages.
- The link goes through the single-instance plugin, so a running app takes it.

### Updates

- The app asks its server when it connects and once a day. `GET /apps/update/{system}/{arch}` with the access token answers 204, or version, notes, address and signature. Only the server's own version is ever offered, and only to an older app. An app that is newer keeps the notice of `desktop-app`; there are no downgrades.
- Windows and macOS over HTTPS: a notice "Version … is available" with "Update and restart" and "Later". If music plays on this computer, the app says that it will stop. The endpoint is set in Rust from the stored server; the position is reported and token writes finish before the restart ("Window and tray" in `desktop-app`).
- Linux, or a server over plain HTTP: the notice offers the package for download and the manual's steps. The updater's switch for unencrypted transport stays off.
- "Later" hides the notice until the next start.
- While the server still fetches the package, the notice says so.

### The operator's certificate

`ANTHOLOGY_TLS_CA_FILE` names a PEM file with the certificate of the operator's authority. The server refuses to start if the file contains a private key, more than one certificate, or one that is no authority. The page offers it with its SHA-256 fingerprint and says plainly: compare the fingerprint with the operator over another way, because a connection the browser warns about cannot vouch for its own certificate. The manual explains the installation per system. The app itself trusts only the system (`desktop-app`, Security).

Where the computer already trusts the server, as with Let's Encrypt, none of this is needed; the manual recommends that way.

### Release

`desktop.yml` signs on tags; `release.py` writes and signs the list. A missing key stops a tagged build. `release.py check` refuses a release whose public key differs between server and app.

### Progressive loading

The page subscribes to the job for progress; nothing else changes.

## Risks / Trade-offs

- [The signing key is lost] → installed apps have to be replaced by hand; backup described, key created before the first release.
- [The signing key leaks] → a thief also needs the user's server or GitHub to deliver anything; a new key needs a new installation. The secret is limited to tags.
- [Unsigned for Windows and macOS] → first installation still warns; updates replace the app without a new download by the browser. Whether macOS accepts the replaced, ad-hoc signed app is proven in CI before the rest is built.
- [URL scheme not registered on some Linux desktops] → address by hand stays possible.
- [A website opens the link] → confirmation before any contact.
- [GitHub not reachable] → reason shown, folder by hand.

## Migration Plan

One migration for `sign_in_codes`. Operators have nothing to do. Rollback: apps stay as they are; the page disappears.

## Pull requests

1. **Server and web client:** signing, list, fetching, page, certificate.
2. **App:** link, codes, updates, proof on the three systems.
