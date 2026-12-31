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
   `anthology` in `Cargo.lock`). Regenerate nothing else in `Cargo.lock`. In
   `client/src-capacitor/` run `npm version X.Y.Z --no-git-tag-version`, which sets
   `package.json` and `package-lock.json`. A suffix can only be `-rc.1` to `-rc.98`, and the
   minor and patch numbers go up to 98: Android needs a number for every version. Check:
   `python3 tools/release/release.py check vX.Y.Z`; it also needs the public key and the
   certificate's fingerprint of [Once per repository](#once-per-repository) and refuses a
   weakened updater.
3. **Third-party licenses:** `cd server && uv run python ../tools/licenses/generate.py --check`
   (CI runs it too) and review the hand-written sections 3 to 6 of `THIRD_PARTY_LICENSES.md`.
   The packages of the apps collect their license texts when they are built; the log of
   that step names the components of the desktop app that ship none (`no license file: …`).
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

1. checks that the tag equals the versions of server, client, workspace, desktop app and
   Android project, that server and desktop app carry the same release key, that the app's
   updater is not weakened, that no release job builds for the proof, that Android can number
   the version and that the fingerprint of the Android certificate is there (`version`), and
   stops otherwise;
2. builds the server and tagger images for amd64 and arm64 and smoke-tests them with Compose and
   Quadlet, and at the same time builds the packages of the desktop app for Linux, Windows and
   macOS and starts each installed one (`desktop`, `.github/workflows/desktop.yml`; macOS last, so
   a release may wait for a free macOS runner), and builds the Android app, proves it in an
   emulator and builds its release `.apk`, unsigned (`android`, `.github/workflows/android.yml`);
   then signs them (`sign`, ADR 0026). That job builds nothing. It aligns and signs the `.apk`
   with the Android key (`zipalign` and `apksigner` of the runner's Android SDK,
   `tools/release/apk.py sign`) and inspects the result (`apk.py inspect`: the certificate of
   the project's key and no other signer, APK signature v2 and v3, package name, version name
   and code, not debuggable, no trace of a proof build). It then takes the Tauri CLI of the lock
   file, signs the update files and the list of all packages (`tools/release/sign.py`) and
   checks every signature, version and checksum against the public key in the repository;
3. only if all of that passed, publishes the images as `X.Y.Z`, `X.Y` and `latest`;
4. creates the GitHub release (`release`): the notes are the changelog section, with the
   pre-release notice for pre-releases. The assets (`tools/release/release.py package`) are
   `anthology-X.Y.Z-compose.tar.gz` and `anthology-X.Y.Z-quadlet.tar.gz` (images pinned to the
   release); the desktop app as `anthology-desktop-X.Y.Z-linux-x86_64.deb` and `.rpm`,
   `anthology-desktop-X.Y.Z-windows-x86_64-setup.exe`,
   `anthology-desktop-X.Y.Z-macos-universal.dmg` and, for updates on macOS,
   `anthology-desktop-X.Y.Z-macos-universal.app.tar.gz`; the Android app, signed, as
   `anthology-android-X.Y.Z.apk`; the list of these packages
   `packages.json` with its signature `packages.json.sig`; and `SHA256SUMS` of all of them.
   The packages carry no certificate of Microsoft or Apple (macOS: ad-hoc), so Windows and
   macOS warn when they are opened; the signatures of the project are for the server and for
   updates of the app. The `.apk` carries the signature of the project's Android key, without
   which Android installs nothing; the list covers it like every other package.

If a job fails, nothing is published; fix the cause and run the failed jobs again (artifacts are
kept for 14 days), or release the next version. A missing or wrong key or password fails the
job `sign`, as does an `.apk` that another key than the project's would sign (a missing public
key or certificate fingerprint already `version`). The unsigned `.apk` is an artifact of the
run and never part of a release.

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
- The release key and the Android key, see below. Without them no tag can be released.

### The release key

Every update of the desktop app and the list of all packages are signed with one key of the
project (ADR 0026). Installed apps accept only what this key signed, so it is created once, kept
for the life of the project and never replaced without need.

1. **Create it on your own computer**, not in CI or a shared machine, in a checkout after
   `pnpm install`:

   ```sh
   pnpm --filter client exec tauri signer generate -w "$HOME/anthology-release.key"
   ```

   Enter a long password when asked. This writes the private key to `anthology-release.key`
   and the public key to `anthology-release.key.pub`. Neither the private key nor the password
   belongs in the repository, a chat or an issue.
2. **Keep a second copy** of the private key and the password in a separate place, for example
   a password manager and an offline medium stored elsewhere. Do this before the first release.
3. **Environment:** on GitHub, Settings › Environments › New environment `release`. Under
   "Deployment branches and tags" choose "Selected branches and tags" and add one rule of the
   type **Tag** with the pattern `v*`, and no branch rule: only version tags get the secrets.
   Everyone who may push such a tag can have something signed, so limit that too (Settings ›
   Rules › tag ruleset for `v*`).
4. **Secrets:** in that environment (not as secrets of the repository) add
   `TAURI_SIGNING_PRIVATE_KEY`, the content of `anthology-release.key`, and
   `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`, the password:

   ```sh
   gh secret set TAURI_SIGNING_PRIVATE_KEY --env release < "$HOME/anthology-release.key"
   gh secret set TAURI_SIGNING_PRIVATE_KEY_PASSWORD --env release   # asks for the value
   ```

5. **Public key:** copy the content of `anthology-release.key.pub` (one line of Base64) into
   `RELEASE_KEY` in `server/anthology/client_apps/release_key.py` and into
   `plugins.updater.pubkey` in `client/src-tauri/tauri.conf.json`, and merge that with a pull
   request. A test checks that both are the same.
6. Delete `anthology-release.key` from the computer once both copies are checked.

**If the key or its password is lost,** nothing can be signed that installed apps would accept:
create a new key, enter it as above and release; every user has to install the new package by
hand once. Installed apps cannot be told.

**If the key leaks,** replace it the same way at once, delete the two secrets first and say so in
the release notes. A thief would still have to reach users through their server or through
GitHub; apps installed with the old key trust it until they are replaced by hand.

### The Android key

Android installs an app only if it is signed, and replaces an installed app only with one that
the same key signed. Anthology's `.apk` is signed with one key of the project (change
`android-app`), beside the release key, which signs the list of packages. It is created once and
kept for the life of the project.

The package name of the app, `io.github.anthology_music.anthology`, is provisional until the
first release with the app. After that neither it nor the key can change for installed apps.

1. **Create it on your own computer**, not in CI or a shared machine, with `keytool` of a Java
   development kit (version 17 or newer):

   ```sh
   keytool -genkeypair -keystore "$HOME/anthology-android.p12" -storetype PKCS12 \
     -alias anthology -keyalg RSA -keysize 4096 -sigalg SHA384withRSA -validity 10950 \
     -dname "CN=Anthology"
   ```

   Enter a long password of ASCII characters when asked; a PKCS12 keystore has one password for
   the store and the key. The certificate is valid for 30 years (Android recommends 25 or more)
   and names nothing but the project: its content is readable in every `.apk`. The file holds
   this one key. Neither it nor the password belongs in the repository, a chat or an issue.
2. **Keep a second copy** of the file and the password in a separate place, as for the release
   key: for example a password manager and an offline medium stored elsewhere. Do this before
   the first release.
3. **Secrets:** in the environment `release` (the one of the release key, limited to the tags
   `v*`) add `ANDROID_SIGNING_KEYSTORE`, the file in Base64, and `ANDROID_SIGNING_PASSWORD`:

   ```sh
   base64 < "$HOME/anthology-android.p12" | gh secret set ANDROID_SIGNING_KEYSTORE --env release
   gh secret set ANDROID_SIGNING_PASSWORD --env release   # asks for the value
   ```

4. **Fingerprint:** show the SHA-256 fingerprint of the certificate and copy it (the pairs with
   colons after `SHA256:`) into `ANDROID_CERTIFICATE` in `tools/release/android_key.py`; merge
   that with a pull request:

   ```sh
   keytool -list -v -keystore "$HOME/anthology-android.p12" -alias anthology | grep SHA256:
   ```

   The fingerprint is public. A release stops if the key in the secrets has another one.
5. Delete `anthology-android.p12` from the computer once both copies are checked.

**If the key or its password is lost,** installed apps can never be updated. Create a new key,
enter it as above and release; every user has to remove the app, which removes its settings
and sign-in from the device, and install the new one.

**If the key leaks,** delete the two secrets at once. A thief can sign an app that installed
apps accept as an update; it still has to reach the user, through their server (only with a
list signed by the release key), another website or a file. Create a new key, enter it as above,
release, and say in the release notes that users have to remove the app and install the new one.
(Android 9 and newer know a way to pass an app on to another key, APK Signature Scheme v3 with a
lineage; this release process does not do that.)

### Registering the app with Google

From 2027 on, Android devices certified by Google install and update only apps whose package
name and signing key a verified developer has registered, also outside Google Play; some
countries started on 30 September 2026
([Android developer verification](https://developer.android.com/developer-verification)).
Without it an installation needs ADB or the "advanced flow" of the user. It is not a condition
for the first release. Whether and how the project registers is still open.

To register, in the [Android Developer Console](https://developer.android.com/developer-verification/guides/android-developer-console):

1. Create an account. A **limited distribution** account is free, needs no government ID and
   covers at most 50 devices; a **full distribution** account costs 25 USD once and needs the
   verification of an identity. Both are tied to a person or organization, not to the
   repository.
2. Under **Packages** enter the package name `io.github.anthology_music.anthology` and the
   SHA-256 fingerprint of the certificate from above.
3. Prove that the key is yours if the console asks for it (it does for a package name that is
   already installed somewhere): it gives a snippet to put into the assets of an `.apk` that you
   sign with the key and upload. Do this on your own computer.

Check Google's pages when you register: conditions and limits may have changed since this was
written (December 2026).
