# Design

## Context

See proposal.md. After `desktop-app`, a release holds `.deb`, `.rpm`, an NSIS installer and a universal `.dmg` with `SHA256SUMS`; the app knows one server, keeps its sign-in in the credential store and compares versions.

From the documentation and source of Tauri's updater: a signature is required; the endpoint can be set at run time only in Rust; its answer is not signed; the download address must be absolute; TLS is enforced for the endpoint in production; macOS unpacks an `.app.tar.gz`, never a `.dmg`; Windows runs the NSIS installer and ends the app itself. A URL scheme is registered by the installed package, on macOS only from the configuration.

## Goals / Non-Goals

**Goals:** app and server of the same version; no address and no password to type; an update path in which a server cannot slip in foreign or older code; one page that the mobile apps can join.

**Non-Goals:** see proposal.md.

## Decisions

### Trust: the project's signature, not the server

Everything is signed with one minisign key (Ed25519), the format of Tauri's updater. The public key is part of the server's code and of the app's configuration.

- **Files:** each update file is signed with `tauri signer sign --app-version <version>`, which writes the version into the signed trusted comment. The app sets `requireSignedVersion`: otherwise a server could announce a high version and deliver an old signed package. `release.py check` refuses a configuration without it and a public key that differs between server and app.
- **List:** `packages.json` (version; per file: package ID, purpose `install` or `update`, name, size, SHA-256, and for updates the signature) is signed as well. The server accepts a file if the list's signature is valid, the list names the server's own version, and size and checksum match.
- **Reading minisign in Python** (`cryptography`, `hashlib`): signature file and public key are Base64 around minisign's text; only `ED` is accepted (Ed25519 over the BLAKE2b-512 of the file, not the older `Ed`); the key ID is compared; the global signature over signature and trusted comment is verified before the comment is read.
- *Alternatives:* checksums in the server image (it would have to be built after the packages), or the packages themselves (tens of megabytes for everyone).
- The app verifies updates itself. A server, or someone in between, can withhold an update or offer another signed version newer than the installed one, nothing else.
- The private key exists only as a secret of the environment `release`, restricted to version tags, and in the maintainer's backup. Without it installed apps can never be updated again.

### Package IDs

`linux-deb`, `linux-rpm`, `windows-nsis` (install and update), `macos-dmg` (install), `macos-update` (update, `.app.tar.gz`, new in the release). Whether a package can replace itself is a property of the package, not of the system. An Android package can join with an ID of its own; the list then covers it like any other file.

### Fetching packages

Server module `client_apps`: `models.py`, `packages.py` (list, verification, folders), `service.py`, `jobs.py` (job type `client_apps.fetch`), `api.py`.

- **Source:** the release `v<release version>` of the project's repository on GitHub over HTTPS; redirects only to GitHub's own hosts. The request reveals the requested version and nothing else. One function gives the release version: the tag in `build_version` without its `v` (candidates as `0.2.0-rc.1`), otherwise empty: images of `main` carry `edge` and have no packages. `/health` reports it for releases, because the package version has Python's spelling (`0.2.0rc1`), and says when a build is no release.
- Address and public key are constants of the code. Tests pass others to the app factory (as with `app.state.source_transport`), never by the environment. They use a few small fixtures signed by Tauri's CLI with a throwaway key, and a small signer in Python for the other cases.
- **State:** table `app_packages` (primary key package ID and version; job ID, last error, next attempt). A request inserts the row if it is missing and then locks it, so two of them share one job across processes on both databases. A paused job is replaced (`stop_job` and a new one), since only its creator may resume it. "Available" follows from the verified file and "being fetched" from the job, never from a stored state: the cache volume may be emptied and a job cancelled. The reason of a failure comes from this table, since a failed item leaves a job `done`. Rows of other versions go with their folders.
- The job is interactive, so that an import does not block it. It writes to a temporary file of its own, stops at the signed size (the list has a fixed limit), checks free space first, verifies, checks that it was not cancelled and renames. A job of another version ends without fetching.
- After a failure the next attempt waits (one minute, then longer). A release published a moment ago may still lack its files: "not available yet".
- **Folders:** fetched files lie in `<cache>/apps/<version>/`, the cache volume; folders of other versions and leftover temporary files are removed there after a successful fetch and at the start, temporary files only if their job has ended. Files by hand lie in `ANTHOLOGY_APPS_DIR`, a folder of its own that the operator mounts read-only (list, its signature, files); the server never writes or deletes there. `deploy/` and `docs/install.md` show both.
- The cache volume is shared with the tagger: a file is verified again before it is offered, and once more when its size or time of change differs.
- File names from the list must be plain names.
- `ANTHOLOGY_APPS_DOWNLOAD=false` switches fetching off; files by hand still count.
- Downloads use signed media addresses, valid for a short time. Every signed-in user may trigger a fetch: a version has five files, and the rules above bound the effect.

### The page "Apps"

A section of the settings for every signed-in user (feature `client-apps`):

- recognises the system with the existing `platform/device.ts` and puts its package first; the others are listed below, all of them equally for an unknown system. Linux asks for the package type;
- states per package: available, being fetched (progress from the stream `job.items`), failed with the reason, not available;
- "Connect app", the operator's certificate if there is one, and the link to the project's releases;
- Android shows that its app is not available yet; iPhone and iPad show that there is no app for them and that Anthology runs in their browser (see roadmap: Android is the only mobile app).

In the app (`choosesServer`) the section shows only the app's own update state. The page also works over plain HTTP: copying the address needs a fallback, because browsers offer the clipboard only over HTTPS, and the manual mentions the browser's warning about the download.

### Connecting

1. On a computer the web client offers "Connect app" and asks `POST /auth/codes` with its session. Phones and tablets do not show it, since there is no app for them.
2. It opens `anthology://connect?server=<its own origin>&code=<code>`. The code never stands in an address that a server or proxy logs.
3. The app reads the link strictly: exactly one `server` and one `code`, limited length, only `http` or `https`, no credentials, path or query in the address.
4. It asks for confirmation **before it contacts anything**, since any website can open such a link. The dialog shows the full origin with scheme and port, international names in punycode, the warning for an unencrypted connection, and the server it would leave. "Cancel" is the default.
5. It checks the server as in `desktop-app`. A redirect to another origin asks again with the new address; the code is not sent before.
6. It redeems the code with its device data, without the device ID of the old server and refusing redirects, and keeps the answer in memory. If this fails, the previous connection and sign-in stay.
7. Only then follow the steps of "Changing the server" in `desktop-app`; the new sign-in is stored together with the new address, before the interface is loaded afresh. Without a credential store the Rust process keeps it in memory across the reload.
8. After the reload the app says "Signed in as …": a foreign link can name the user's own server with the code of another account, which nobody can see before the contact.

- An app that already belongs to this server and is signed in says so and drops the code.
- If no app opens the link (a browser cannot tell), the page shows the address to type and the way to the packages.
- The link goes through the single-instance plugin, so a running app takes it. Link and arguments are never logged.

### Sign-in codes

- Table `sign_in_codes`: `user_id` (primary key, so a new code replaces the old one and nothing has to be cleaned up), SHA-256 of a random 256-bit code, creating device, `expires_at` (five minutes). Creating locks the device's row and checks that it is not signed out, because the session check is cached.
- Redeeming is one `DELETE … WHERE hash and not expired RETURNING` in the transaction of the sign-in, on both databases safe against two at once. It signs in through the same function as a password ("One account per device" holds).
- `_revoke` deletes the codes a device created: its row is reused at the next sign-in, so asking for `revoked_at` alone would revive a code.
- Unknown, used, expired codes and deactivated accounts get one and the same answer. Creating and redeeming go into the audit log, without the code.
- The module `users` knows nothing of apps: a code signs in "one further device".

### Updates

- **One notice** from the comparison of versions that `desktop-app` already makes (`/health` when the connection opens or the server refuses the protocol, and once a day). If the app is older, also by a patch version, it offers the update. If the app is newer, the notice of `desktop-app` stays. Versions compare as semantic versions, candidates before their release. For a server that runs no release, the notice links to the releases instead.
- **"Update"** is the user's request: the app asks the server for the package, which fetches it if necessary, and shows the progress or the reason of a failure. It learns both by asking `GET /apps` repeatedly, not from a stream: an app too old for the sync protocol needs the update most. The endpoints for state, fetching, updating and signing in therefore stay stable for older apps.
- Then Rust calls the updater with `GET /apps/update/{package}`, its own version and the stored origin as parameters, since the server does not know its public address behind a proxy. The access token is renewed before. The server answers 204 (nothing newer), 409 (not there) or the update with an address below this origin; Rust refuses a download address with another origin. The plugin reports every other status alike, so nothing depends on it: the app asks `/apps` again and tries once more.
- Download and verification run while music plays. Then the app says that music on this computer stops, takes the common way out of `desktop-app` (stop, position, token) and installs. A failed check costs nothing.
- Windows and macOS over HTTPS only. Linux, or a server over plain HTTP: the notice offers the package for download and the manual's steps. The updater's switch for unencrypted transport stays off.
- **macOS asks about the keychain after each update.** The builds are signed ad-hoc, so the new version is another program to the system, which asks for the user's password before it hands over the stored sign-in (proven in CI: the new version starts and waits). The maintainer accepts this instead of a paid certificate. The app says so before the update, "Always allow" answers it until the next one, and the interface already says what it waits for. If the user refuses, the app asks for a new sign-in. *Alternatives:* handing the sign-in over in memory (more code around a secret), an Apple membership (yearly fee).
- An app started from the `.dmg` or the download folder cannot replace itself: it asks the user to move it to the applications first.
- "Later" hides the notice until the next start.
- The new native commands (link, update) join the closed list of `desktop-app`; the interface gets no permission for the updater itself.

### The operator's certificate

`ANTHOLOGY_TLS_CA_FILE` names a PEM file with the certificate of the operator's authority. The server refuses to start if the file contains a private key of any form, more than one certificate, or one that is no authority; an expired one is offered with a warning. The page offers it by a signed address with its SHA-256 fingerprint and says plainly: compare the fingerprint with the operator over another way, because a connection the browser warns about cannot vouch for its own certificate. The manual explains the installation per system. The app itself trusts only the system (`desktop-app`, Security). Where the computer already trusts the server, as with Let's Encrypt, none of this is needed; the manual recommends that way.

### Release

- One script holds the steps of signing: `release.py` writes the list and `SHA256SUMS`, the pinned Tauri CLI signs files and list.
- **On tags** a small job `sign` in `images.yml` with the environment `release` downloads the unsigned files of `desktop.yml`, runs the script and checks every signature, version and checksum against the public key in the repository. It runs no build and installs the CLI from the lock file without scripts: the key never meets code of dependencies' build steps. `publish` and `release` need its success on tags; on `main`, where it does not run, `publish` accepts that it is skipped, so `edge` images are still published. A missing key stops a tagged build.
- **The proof** in `desktop.yml` never sees that key, neither in pull requests nor on tags. It makes a key first, builds an older and a newer version with the matching public key (`--config`), signs with the same script and replaces the one by the other.
- The proof needs an app that acts without a person, also on macOS, which has no WebDriver. A Cargo feature `proof` stores a test value in the credential store, runs the update from the server of `tools/desktop-check`, reads the value after the restart and reports a received link. Release builds are made without it, and `release.py check` refuses a workflow that sets it for them. On macOS nobody answers the question of the Keychain there: the proof requires that the new version starts and that the value is still in the Keychain; reading it after the answer is checked by hand.

### Progressive loading

The page subscribes to the job for progress; nothing else changes.

## Risks / Trade-offs

- [The signing key is lost] → installed apps have to be replaced by hand; backup described, key created before the first release.
- [The signing key leaks] → a thief also needs the user's server or GitHub to deliver anything; a new key needs a new installation.
- [Ad-hoc signature on macOS] → its identity changes with every build. Proven: the replaced app starts, and the Keychain asks before it hands over the sign-in. Accepted, see "Updates".
- [URL scheme not registered on some Linux desktops] → address by hand stays possible.
- [A look-alike server name in a foreign link] → cannot be detected; full address shown, "Cancel" as default.
- [The code stands in the arguments of the app's process] → other users of the computer may read it for a moment; single use and five minutes limit this.
- [GitHub not reachable] → reason shown, folder by hand.

## Migration Plan

One migration per table. Operators have nothing to do. Rollback: apps stay as they are; the page disappears. The change is archived after `desktop-app`, whose requirements it modifies.

## Pull requests

Pull request 1 starts after the third one of `desktop-app`, whose credential store, packages and single instance it needs.

1. **Proof and signing:** update archive, signing, list, and the native side of update and link, proven on the real systems.
2. **Server and web client:** module, page, certificate.
3. **App:** codes, dialogs, notice and progress.
