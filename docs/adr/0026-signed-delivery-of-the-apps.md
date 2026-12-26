# ADR 0026: The apps come through the server, signed by the project

- Status: Accepted
- Date: 2026-12-26
- Amends: [ADR 0025](0025-desktop-app.md)

## Context

With the desktop app (ADR 0025) users look for the right package on the release page and notice
by themselves that a new version exists. The server knows its version, and users trust it with
their library (change `app-delivery`). It must still not be able to put foreign or older code on
their computers, and the project has no paid certificates of Microsoft or Apple.

## Decision

- **The server offers and passes on the apps** in its own version: it fetches the packages from
  the project's GitHub release when a user asks, or takes them from a folder of the operator.
  GitHub releases stay a second way.
- **Trust lies in the project's signature, not in the server.** One minisign key (Ed25519), the
  format of Tauri's updater, signs each update file and a list of all packages
  (`packages.json`: version, and per file its ID, purpose, name, size, SHA-256 and, for updates,
  the signature). The public key is part of the server's code and of the app's configuration.
- **The signed version counts.** Every signature names the version in its trusted comment, and
  the app requires it (`requireSignedVersion`): otherwise a server could announce a new version
  and deliver an old signed package. The app installs only newer versions and never without
  asking.
- **The private key exists only as a secret of the GitHub environment `release`,** open to
  version tags alone, and in the maintainer's backup. It is used by one job that runs no build,
  restores no cache and installs the Tauri CLI of the lock file without install scripts, so the
  key meets no code of dependencies' build steps. Nothing is published without the job's
  success.
- **The signed packages are checked before the release:** the same script verifies every
  signature, version and checksum against the public key in the repository.

## Alternatives considered

- **Checksums in the server image:** the image would have to be built after the packages.
- **The packages in the server image:** tens of megabytes for every installation.
- **Trust the server, without signatures:** whoever controls a server, or the way to it, could
  run code on every computer that uses it.

## Consequences

- A server, or someone in between, can only withhold an update or offer another signed version
  newer than the installed one.
- A lost key means that installed apps can never be updated again: a new key needs a new
  installation by hand. A leaked key is only useful together with a way to users (their server
  or GitHub), and is replaced the same way.
- Without the maintainer's key no version can be released; builds of `main` and pull requests do
  not need it.
- On macOS the system asks for the user's password after each update before the new version may
  use the stored sign-in: without a certificate of Apple every build is another program to it.
- Windows and macOS still warn about packages without a paid certificate when a user installs
  them by hand.
