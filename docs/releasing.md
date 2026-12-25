# Releasing

How a version of Anthology is released (change `first-release`). Versions follow
[Semantic Versioning](https://semver.org/); below 1.0.0, and with a suffix (`1.2.0-rc.1`), a
version is a pre-release. Until the review of the license separation (ADR 0004) is done, every
release is a pre-release.

## Checklist

1. **Changelog:** move the entries of `## [Unreleased]` in `CHANGELOG.md` into a section
   `## [X.Y.Z] - YYYY-MM-DD` and add its link at the end.
2. **Version:** set `X.Y.Z` in `server/pyproject.toml`, `client/package.json`,
   `packages/api-types/package.json`, the root `package.json` and
   `client/src-tauri/Cargo.toml`; run `uv lock` in `server/`, `pnpm install`, and
   `cargo update --workspace` in `client/src-tauri/` (or edit the version of the package
   `anthology` in `Cargo.lock`). Regenerate nothing else in `Cargo.lock`. Check: `python3 tools/release/release.py check vX.Y.Z`.
3. **Third-party licenses:** `cd server && uv run python ../tools/licenses/generate.py --check`
   (CI runs it too) and review the hand-written sections 3 to 6 of `THIRD_PARTY_LICENSES.md`.
   The packages of the desktop app collect their license texts when they are built; the log of
   that step names the components that ship none (`no license file: …`).
4. **Manual:** the user manual describes the release in English and German (it is published with
   the tag; see `manual/`).
5. **Lines of code:** `uv run tools/line-count/line_count.py` updates the table in `README.md`.
6. **Pull request:** merge the changes above into `main` with green CI.
7. **Acceptance before the tag:** run the entries "before the tag" of the
   [acceptance checklist](acceptance/checklist.md) with the image of the release commit or of a
   release candidate. A failed entry blocks the release.
8. **Tag:** on the merged `main`: `git tag vX.Y.Z && git push origin vX.Y.Z`.

## What the tag does

The workflow `images` (`.github/workflows/images.yml`):

1. checks that the tag equals the versions of server, client, workspace and desktop app
   (`version`), and stops otherwise;
2. builds the server and tagger images for amd64 and arm64 and smoke-tests them with Compose and
   Quadlet, and at the same time builds the packages of the desktop app for Linux, Windows and
   macOS and starts each installed one (`desktop`, `.github/workflows/desktop.yml`);
3. only if all of that passed, publishes the images as `X.Y.Z`, `X.Y` and `latest`;
4. creates the GitHub release (`release`): the notes are the changelog section, with the
   pre-release notice for pre-releases. The assets (`tools/release/release.py package`) are
   `anthology-X.Y.Z-compose.tar.gz` and `anthology-X.Y.Z-quadlet.tar.gz` (images pinned to the
   release), the desktop app as `anthology-desktop-X.Y.Z-linux-x86_64.deb` and `.rpm`,
   `anthology-desktop-X.Y.Z-windows-x86_64-setup.exe` and
   `anthology-desktop-X.Y.Z-macos-universal.dmg`, and `SHA256SUMS` of all of them. The packages
   are not signed (macOS: ad-hoc), so Windows and macOS warn when they are opened.

If a job fails, nothing is published; fix the cause and run the failed jobs again (artifacts are
kept for 14 days), or release the next version.

## After the release

- Check the release page, the images (`docker pull ghcr.io/anthology-music/anthology-server:X.Y.Z`)
  and an installation from the Compose package (`deploy/smoke-test.sh http://localhost:8400`),
  also on an SELinux host (Fedora): the CI smoke tests run on Ubuntu without SELinux.
- Settings › About Anthology of the installation shows `X.Y.Z` and the commit.
- Run the entries "after the release" of the [acceptance checklist](acceptance/checklist.md) and
  commit the result of all entries as `docs/acceptance/X.Y.Z.md` in a pull request
  ([template](acceptance/result-template.md)).

## Once per repository

- The packages `anthology-server` and `anthology-tagger` on ghcr.io are public (organisation ›
  Packages › package settings › visibility) and linked to this repository.
- GitHub Pages serves the branch `gh-pages` (Settings › Pages), for the user manual.
