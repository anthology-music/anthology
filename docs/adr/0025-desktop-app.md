# ADR 0025: The desktop app brings its own interface

- Status: Accepted
- Date: 2026-12-25
- Amends: [ADR 0007](0007-vue-quasar-client.md)

## Context

The desktop app (ADR 0002, change `desktop-app`) has to show the client of ADR 0007. It can load
it from the user's server or bring it along. Offline content, planned next, needs an app that
starts without a connection.

## Decision

- **The interface is part of the app.** It is the client of ADR 0007 in a build of its own
  (`ANTHOLOGY_TARGET=desktop`: hash routing, `dist/desktop`) and runs on the app's origin:
  `tauri://localhost` on Linux and macOS, `http://tauri.localhost` on Windows. Only this amends
  ADR 0007: desktop and web client are the same code, not the same build.
- **The server accepts the apps' origins.** CORS for exactly these two origins, fixed in the code,
  without credentials; the server keeps using no cookies. The mobile apps add their origins later.
- **One place knows the platform:** `client/src/platform/`. The web client contains no code of the
  desktop app.
- **The native layer is thin and closed:** content of the app only, a Content Security Policy that
  runs no other scripts, and capabilities that name each command.
- **HTTPS with the system's trust, plain HTTP possible** in the home network. The app has no switch
  to ignore certificate errors.
- **MPL-2.0 crates may be used unchanged.** Some dependencies of Tauri are under the MPL-2.0, a
  weak copyleft per file: using them leaves the app's own code MIT, and the list of third-party
  licenses names them with their source, as for `certifi` on the server. A modified MPL file would
  have to be published under the MPL; we do not modify any. GPL and LGPL stay excluded
  (ADR 0004); a crate offered with a choice (`MIT OR LGPL-2.1`) is used under the permissive one.

## Alternatives considered

- **Load the interface from the server:** app and server would always match and no CORS were
  needed, but nothing would start without a connection, and pages of any entered address would
  reach native functions.
- **Send every request through Rust:** no CORS, but media, images, REST and WebSocket would need a
  second transport with its own streaming and TLS trust.

## Consequences

- App and server can have different versions; the app says which side is older.
- Behavior depends on the system's web engine, so CI starts the built app on all three systems
  (`tools/desktop-check`).
- Older servers, which send no CORS headers, cannot be used with the app.
