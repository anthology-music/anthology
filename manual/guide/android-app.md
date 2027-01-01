# The Android app

Anthology also comes as an app for Android phones and tablets. It has the same interface as in the browser, connects to your own server and keeps playing when the screen is off.

::: info
No release offers the app yet: it comes with the next release. Until then there is nothing to download.
:::

## What you need

- Android 8.0 or newer.
- A current **Android System WebView** (version 115 or newer). If yours is older, the app says so and names what to update: update it in your app store (on some devices it is “Chrome”), then open Anthology again.

The app works without Google's services.

## Get the app {#get}

### From your server

1. Open Anthology in the browser on your phone or tablet, sign in and go to **Settings › Apps**. The package for your device is at the top, under **For this device**, in exactly the version of your server.
2. If the server does not have the package yet, choose **Get from the server** and wait for the progress to finish.
3. Choose **Download**.
4. Open the downloaded file, for example from the browser's download notice or your files app.
5. The first time, Android does not let your browser install apps. Follow the message to the settings, allow your browser to install unknown apps, go back and confirm the installation.

<Screenshot name="apps-android" alt="The section Apps in the settings on a phone, with the Android package first" />

Your browser may warn that this kind of file can harm your device, and Android may warn that the app comes from an unknown developer or offer to scan it. Go on only if the file comes from your own server or from the project's release page. If your server speaks plain HTTP, your browser may also hold the download back.

Some tablets show websites as on a computer. Then the page does not put the app first: take **Android** from the list of packages.

From 2027 on, Google wants the developers of apps to be registered, also for apps installed outside Google Play, on Android devices that Google has certified. Installing may then take more steps than described here.

### From the release page

Each [release](https://github.com/anthology-music/anthology/releases) offers the file `anthology-android-<version>.apk`, `<version>` being the version of the release. The file `SHA256SUMS` next to it lists its checksum. Take the version of your server.

## Connect to your server

### From the browser {#connect-link}

If the app is installed, this is the quickest way: in the browser on the same phone, signed in, go to **Settings › Apps** and choose **Connect app**. The app opens, shows the full address of the server and asks **Connect the app?** Check the address and choose **Connect**. You are signed in without typing address or password.

- The link goes to the Anthology app and to no other app.
- Cancel if you did not just choose **Connect app** yourself, or if the address is not the one of your server. Until you confirm, the app contacts nothing.
- The link works once and for five minutes. If it has expired, choose **Connect app** again.
- If nothing happens, or you land in the Play Store, the app is not installed yet (it is not in the Play Store): [get it](#get) first, or enter the address by hand.

### By hand

At the first start, enter the **Server address**, for example `music.example.org` or `192.168.1.10:8400`, and choose **Connect**. Without `http://` or `https://`, the app tries the encrypted connection (HTTPS) first. If the server only speaks HTTP, the app says so: others in your network can read along, your password included. In your own network you can choose **Connect without encryption**. Then sign in.

**Change server** on the sign-in page or under **Settings › Connected to** takes you to another server. You are signed out of the previous one, and everything the app has stored from it is removed.

The sign-in is stored encrypted on the device. It is not part of the backups of your phone, so you sign in again on a new one. If Android cannot store it, the app says that the sign-in ends when you close the app.

## The permission for the local network

Newer Android versions (17 and later) ask before an app may reach devices in your home network. If your server is there, the app first explains why it needs this; choose **Allow access** and agree in the system's question. For a server on the internet the app does not ask. It may also ask later, for example when you come home and the server's name leads to an address in your network.

If you refuse, or take the permission away later, the app cannot reach the server and says so. Choose **Open settings** and allow it there.

## A certificate of your own authority

If your server has a certificate of an authority of your own, the app and the browser trust it only after you have added that authority's certificate (never its private key) to the device.

1. In the browser, go to **Settings › Apps** and check the **Fingerprint (SHA-256)**: **compare it with the person who runs your server over another way**, for example on the phone. A connection your browser warns about cannot vouch for its own certificate.
2. Choose **Download certificate**.
3. In the settings of Android, search for “certificate”, choose to install a **CA certificate** and select the downloaded file. The names differ between manufacturers. Android warns that whoever holds the authority can read your data; go on only if you trust the person who runs the server.
4. Start the app again.

## Listening

- Music plays on when the screen is off and while you use other apps, through the whole queue. The next tracks load by themselves.
- The notification, the lock screen and the buttons of your headphones show and control what plays: title, artist and cover, pause, next and previous.
- A call pauses the music; it goes on after the call. If you unplug or disconnect your headphones, the music pauses and does not go on over the loudspeaker.
- You set the volume with the buttons of your device; the player has no volume control of its own.
- **Removing the app from the recent apps stops the music.** When you open the app again, the queue is shown paused: press play to go on.
- Albums and playlists that you [made available offline](./offline) play without a connection.
- If the network is gone and the next tracks are not stored, the music plays on as far as it has been loaded. For up to ten minutes the app waits and goes on by itself when the network is back; after that it stays paused. Tracks played meanwhile appear in the history with the time at which the network came back.
- A track that cannot be played is skipped. While your server is still converting a track, you cannot jump within it.
- If your phone could not reach the server for 24 hours, open the app once before you stream with the screen off. Stored tracks play without that; your queue and plays reach the server when you open the app.
- While your phone controls a [speaker](./speakers), it plays nothing itself, and the speaker plays on when you leave the app.

### Battery settings

Some manufacturers end apps in the background to save energy, even while they play music. If the music stops on its own after a while, open the settings of your device, find Anthology's battery or background settings and allow it to run without restrictions. The names differ from device to device.

## Offline

Mark albums and playlists to listen to them without a connection: [Listening offline](./offline) explains the downloads, **Only over Wi-Fi**, what happens when the connection is lost, and the space they use.

## Downloads and links

A [download](./downloads) asks where to save the file and says whether it succeeded. Links to other websites open in your browser. **Back** closes an open menu or dialog, then goes back a page, and at the first page leaves the app; music goes on.

## Update the app {#update}

When your server is newer than the app, a notice in the app says so, and so does **Settings › Apps**. Nothing is installed without your choice. **Later** hides the notice until you start the app again.

1. Choose **Update**. Your server gets the new version if it does not have it yet, and the app downloads and checks it.
2. The first time, you have to allow the app itself to install apps (Android's permission for unknown apps). The app explains this under **Allow installing**: choose **Open setting**, allow it there, go back to the app and choose **Update** again.
3. Android asks whether to install the update. The music stops only when the installation starts. If you decline, nothing changes.
4. Open the app again if Android does not do it by itself. You are still signed in.

The app installs only a package of the announced version that carries the project's Android signature, and never an older version. This also holds over plain HTTP.

## What the app does not do yet

- It is not on Google Play.
- It reads no CDs.
- It works with no car display (Android Auto), and you cannot control a speaker from the lock screen.
