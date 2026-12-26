# Proposal

## Why

With the change `desktop-app`, users have to find the right package on GitHub, install it, type the address of their server and sign in again. Later they have to notice themselves that a new version exists. The server knows all of this: its version, its address and who is signed in. The maintainer wants the apps to be offered, connected and updated through the user's own server, for the mobile apps too where the systems allow it.

## What Changes

- **Getting the app:** signed-in users find a section "Apps" in the settings of the web client. It recognises the system and offers the package of exactly the server's version.
- **Where packages come from:** the server fetches them from the project's GitHub release when someone first asks for them, verifies their signature and keeps them. Operators without internet access put the files into a folder; operators can switch the fetching off.
- **Connecting:** a button "Connect app" opens the installed app and hands over the server's address and a one-time code. After a confirmation in the app the user is signed in, without typing address or password.
- **Updates:** after an update of the server the app offers to update itself from this server. It never does so without asking. On Linux, and for servers without HTTPS, it offers the new package for download instead. On macOS the system asks for the user's password once after each update, before the new version may use the stored sign-in.
- **Own certificates:** operators with an authority of their own can offer its certificate for download, with its fingerprint to compare. Installing it stays a step of the user in the operating system.
- **Signed packages:** every update and the list of all packages are signed with a key of the project. The maintainer creates it once and stores it as a secret; no paid certificate is involved.
- GitHub releases stay a second way to get the packages.

Not part of this change: the mobile apps themselves (their change adds the Android package to the same page; there will be no app for iPhone and iPad), paid certificates of Microsoft and Apple, updates without asking, packages for builds of `main`.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `client-apps`: offering, verifying, connecting and updating the apps is added; "Versions of app and server" and "Packages of the desktop app" change.
- `users`: "One-time sign-in codes" is added; "Authentication and devices" changes.

## Impact

- **Depends on:** `desktop-app` (packages, platform layer, change of the server). The first release with the desktop app should contain this change: an app without updates has to be replaced by hand once.
- **Domains:** client-apps (now with the server module `client_apps`), users, jobs (fetching runs as a job).
- **Data model:** tables `app_packages` and `sign_in_codes`; migrations needed.
- **API:** `GET /apps`, `POST /apps/{package}/fetch`, a signed download address, `GET /apps/update/{package}`, `GET /apps/authority`, `POST /auth/codes`, `POST /auth/codes/redeem`.
- **Release:** a separate job signs the packages and a list of them; an update archive for macOS is added.
- **Dependencies:** `tauri-plugin-updater`, `tauri-plugin-deep-link` (MIT/Apache-2.0). The server checks signatures with `cryptography`, which it already has.
- **Privacy:** the server contacts GitHub only when a user asks for a package, and reveals nothing but the requested version.
- **Non-functional requirements (2 s, 500,000 tracks):** none.
