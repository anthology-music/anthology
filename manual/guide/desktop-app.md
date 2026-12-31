# The desktop app

Anthology also comes as an app for Linux, Windows and macOS. It has the same interface as in the browser and connects to your own server. Music plays on when you close its window, a tray icon lets you control it, and you can [listen offline](./offline). For phones and tablets there is the [Android app](./android-app).

::: info
No release offers the app yet: its packages come with the next release. Until then there is nothing to download.
:::

## Get the app

### From your server

The easiest way is your own server: open Anthology in the browser on the computer you want the app on and go to **Settings › Apps**.

<Screenshot name="apps" alt="The section Apps in the settings with the package for this computer first" />

- The package for your computer is at the top, in exactly the version of your server. On Linux, first choose your distribution. If your system is not recognised, all packages are listed side by side. The package **Android** is in the list too; it is for [phones and tablets](./android-app). There is no app for iPhone and iPad: use Anthology in the browser there.
- The server gets a package only when someone asks for it: choose **Get from the server**, wait for the progress to finish, then choose **Download**.
- The server checks every file against the list signed by the Anthology project before it offers it, so you do not have to compare checksums yourself.
- If the server speaks plain HTTP, your browser may warn about the download or hold it back. Choose to keep the file only if this is your own server in your own network.
- If something fails, the page says why. You can then take the package from the release page.

Then [install it](#install-on-linux) as described below; the file names are the same.

### From the release page

Each [release](https://github.com/anthology-music/anthology/releases) offers these files, `<version>` being the version of the release:

| System | File |
|---|---|
| Linux (64-bit Intel or AMD): Debian, Ubuntu | `anthology-desktop-<version>-linux-x86_64.deb` |
| Linux (64-bit Intel or AMD): Fedora, openSUSE | `anthology-desktop-<version>-linux-x86_64.rpm` |
| Windows (64-bit Intel or AMD) | `anthology-desktop-<version>-windows-x86_64-setup.exe` |
| macOS (Intel and Apple processors) | `anthology-desktop-<version>-macos-universal.dmg` |

The file `SHA256SUMS` lists the checksum of every file. The packages are not signed with a paid certificate, so your system cannot tell you who made them. Besides your own server, download them only from the release page, and compare the checksum before you install.

- **Linux:** in the folder with the package and `SHA256SUMS`, run `sha256sum --check --ignore-missing SHA256SUMS`. The line of your file must end with `OK`.
- **macOS:** in the Terminal, in that folder, run `shasum -a 256 --check --ignore-missing SHA256SUMS`. The line of your file must end with `OK`.
- **Windows:** in PowerShell, run `Get-FileHash .\anthology-desktop-<version>-windows-x86_64-setup.exe` and compare the value with the line of that file in `SHA256SUMS`. Capital letters do not matter.

To update an installed app, see [Update the app](#update).

## Install on Linux

The package manager also installs what the app needs from your distribution. In the folder with the package:

- **Debian, Ubuntu:** `sudo apt install ./anthology-desktop-<version>-linux-x86_64.deb`
- **Fedora:** `sudo dnf install ./anthology-desktop-<version>-linux-x86_64.rpm`. If dnf refuses the package because it is not signed, add `--nogpgcheck`; dnf then checks no signatures in this installation.
- **openSUSE:** `sudo zypper install --allow-unsigned-rpm ./anthology-desktop-<version>-linux-x86_64.rpm`

Music in AAC format needs a decoder from GStreamer. The normal installation above brings it along. Only if you have switched off recommended packages, install it yourself: `gstreamer1.0-libav` on Debian and Ubuntu, `gstreamer-plugins-libav` on openSUSE, `gstreamer1-plugins-bad-free` on Fedora.

## Install on Windows

1. Start the setup file. It installs the app for your user only and needs no administrator.
2. Windows shows **Windows protected your PC**, because it does not know the publisher. If you have checked the checksum, choose **More info** and then **Run anyway**.

If your browser already holds the download back, choose to keep the file there.

With **Smart App Control** turned on (Windows 11), Windows blocks the app and offers no exception for a single app. You can use Anthology in the browser instead, or turn Smart App Control off in **Windows Security › App & browser control**, which removes this protection for all programs. On a computer managed by an organization, ask its administrators.

## Install on macOS

1. Open the `.dmg` and drag **Anthology** into **Applications**.
2. Open Anthology. macOS refuses, because Apple has not checked the app. Close the message.
3. Open **System Settings › Privacy & Security** and scroll down to **Security**. Next to the message about Anthology, click **Open Anyway**. The button is there for about an hour after you tried to open the app.
4. Confirm with your password, and open the app.

You do this once per version you install by hand, not after an [update through the app](#update).

## Connect to your server

### From the browser {#connect-link}

The quickest way: in the browser, signed in, go to **Settings › Apps** and choose **Connect app**. Your browser may ask whether it may open Anthology; allow it. The app then shows the full address of the server and asks whether it should connect. Check the address and confirm. You are signed in without typing address or password, and the app says as whom.

- Any website can try to open such a link. Cancel if you did not just choose **Connect app** yourself or if the address is not the one of your server. Until you confirm, the app contacts nothing.
- If the app belongs to another server, the question names both. After you confirm, you are signed out of the previous one, and everything the app has stored from it is removed. If connecting does not work, the app stays as it was.
- The link works once and for five minutes. If it has expired, choose **Connect app** again.
- If nothing happens, the app is not installed yet or your desktop does not open such links: enter the address by hand, as below.

### By hand

At the first start the app asks for the **Server address**. Enter a host name or address, for example `music.example.org` or `192.168.1.10:8400`, and choose **Connect**. Without `http://` or `https://`, the app tries the encrypted connection (HTTPS) first.

If the server only speaks HTTP, the app says that the connection is not encrypted: others in your network can read along, your password included. In your own network you can choose **Connect without encryption**. **Settings** keeps showing that the connection is not encrypted.

**Change server** on the sign-in page or under **Settings › Connected to** takes you to another server. You are signed out of the previous one, and everything the app has stored from it is removed.

The sign-in is kept in the credential store of your system (keyring, Credential Manager or Keychain). If there is none, the app says so, and you sign in again after quitting it.

## A certificate of your own authority

The app accepts the certificates your system trusts, and offers no way to ignore a certificate error. If your server has a certificate of an authority of your own, add that authority's certificate (a `.crt` or `.pem` file, never its private key) to your system. Then start the app again.

If the person who runs your server offers the certificate, you find it under **Settings › Apps** with its fingerprint (SHA-256). **Compare the fingerprint with that person over another way**, for example on the phone, before you add the certificate: a connection your browser warns about cannot vouch for its own certificate. **Copy fingerprint** helps you to compare or send it.

**Windows**

1. Open the certificate file and choose **Install Certificate…**.
2. Choose **Current User**, then **Place all certificates in the following store**, and select **Trusted Root Certification Authorities**.
3. Finish and confirm the warning.

**macOS**

1. Open the certificate file; **Keychain Access** adds it to your login keychain.
2. Double-click the certificate there, open **Trust** and set **When using this certificate** to **Always Trust**.
3. Close the window and confirm with your password.

**Linux** (the file has to end in `.crt` for Debian and Ubuntu)

| Distribution | Commands |
|---|---|
| Debian, Ubuntu | `sudo cp my-ca.crt /usr/local/share/ca-certificates/` and `sudo update-ca-certificates` |
| Fedora | `sudo cp my-ca.crt /etc/pki/ca-trust/source/anchors/` and `sudo update-ca-trust` |
| openSUSE | `sudo cp my-ca.crt /etc/pki/trust/anchors/` and `sudo update-ca-certificates` |

Only add an authority you trust: it can vouch for any website on this computer.

## Window and tray

- **Close the window while music plays on this computer:** the window disappears and the music plays on, with the following entries of the queue. The app keeps running, also when the queue ends or you pause.
- **Close the window while nothing plays here,** also while only a [speaker](./speakers) plays: the app quits. The speaker plays on.
- **The tray icon** offers **Show window**, **Play** or **Pause**, **Next track** and **Quit**. On macOS it is in the menu bar, on Windows in the notification area, possibly behind the arrow.
- **Quit** stops playback, stores where you were and ends the app.

Some Linux desktops show no tray icons, GNOME for example without an extension. Start the app again to get its window back: only one app runs at a time.

## Links and downloads

Links to other websites open in your browser. A [download](./downloads) asks where to save the file and says whether it succeeded.

## Update the app {#update}

When your server is newer than the app, a notice at the bottom of the window says so, and so does **Settings › Apps**. Nothing is installed without your choice. **Later** hides the notice until you start the app again. The app never installs an older version.

### Windows and macOS

1. Choose **Update**. Your server gets the new version if it does not have it yet, and the app downloads and checks it. Your music plays on.
2. The app then says that the music on this computer stops, installs the new version and starts again. You stay signed in.

On **macOS**, the system asks for the password of your Mac after each update, before the new version may use your stored sign-in. Choose **Always Allow**; that answers it until the next update. If you refuse, the app asks you to sign in again.

On macOS the app has to be in **Applications** to update itself. If you start it from the `.dmg` or the download folder, it asks you to move it there first.

If something fails, the app says why and stays usable. Choose **Try again**, or take the package from the release page.

### Linux, or a connection without encryption

On Linux, and if your server speaks plain HTTP, the app installs nothing itself. Choose the package in the notice, save it, and install it over the old version:

- **Linux:** with the commands under [Install on Linux](#install-on-linux), then start Anthology again.
- **Windows:** quit Anthology from the tray icon, then start the setup file.
- **macOS:** quit Anthology, open the `.dmg` and drag it into **Applications**, replacing the old one.

## App and server versions

If the app is older than the server, it offers the [update](#update). If it is newer and the two do not belong together, a notice names both versions: update the server. If your server runs a version that was never released, the notice links to the releases instead. **Settings › About Anthology** also lists the licenses of the app's components.
