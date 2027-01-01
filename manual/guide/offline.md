# Listening offline

With the [desktop app](./desktop-app) and the [Android app](./android-app) you can take albums and playlists with you and play them without a connection to your server.

::: info
The web client in the browser offers no offline use: a browser may delete stored files at any time. The apps also need a server that knows offline content; with an older one they do not offer it.
:::

## Make something available offline

Open an album or a playlist and choose **Make available offline**. The app downloads all tracks while you keep using it, and shows the progress next to the button. **Available offline** means that everything is there. **Remove offline copy** removes the mark again; files that another mark needs stay.

A mark is valid for this device only. It follows later changes: tracks added to a playlist are downloaded, removed ones are deleted, corrected titles appear without a new download, and a better original replaces your copy. If someone else makes their playlist private, your mark ends and its files are deleted. Marking and removing a mark need the connection to the server.

If you quit the app or the connection breaks, the download goes on where it stopped.

## Downloading on a phone or tablet {#downloads-android}

The Android app downloads in the background, also when the screen is off or you use another app. A notification shows how many files are done. At your first mark Android asks whether Anthology may show notifications; if you refuse, the download runs all the same.

### Only over Wi-Fi {#only-over-wi-fi}

At first the app downloads only over connections that Android does not count as metered. Meanwhile it says **Waiting for Wi-Fi**. To download over mobile data too, switch **Only over Wi-Fi** off under **Settings › Offline content** and choose **Save**.

Metered are mobile data, the hotspot of another phone, a Wi-Fi that you have marked as metered in Android (Android 8 does not tell apps about this) and, depending on the VPN app, a connection through a VPN.

**A Wi-Fi without internet,** for example at home while your line is down, or a network that only holds your server: as long as mobile data works too, Android sends the app over mobile data, and the download waits. Either switch mobile data off, or choose in Android to stay connected to that Wi-Fi.

### Stopping a download

**Stop** in the notification ends the download. What is complete stays available, and your marks stay. Nothing more is downloaded, also not for new marks, until the app is started anew. To go on earlier, choose **Sync now**.

A download that has waited for Wi-Fi for more than 24 hours goes on once you open the app.

## The page Offline

As soon as something is marked, **Offline** appears in the navigation. It lists your albums and playlists with their state:

| State | What it means |
|---|---|
| Waiting for download, Downloading | the app has not fetched everything yet |
| Available offline | all tracks are stored |
| Waiting for Wi-Fi | Android app: the [download waits](#only-over-wi-fi) for a connection that is not metered |
| Stopped, Download stopped | Android app: you chose **Stop** in the notification |
| … missing: not enough room | your limit or the disk has no room for the rest |
| … copy is not current | the old copy plays; the new one did not fit or could not be delivered |
| … track cannot be delivered | the server cannot provide it; the others are stored |

**Sync now** checks for changes at once. Otherwise the app does it when it connects, when you change a mark, and from time to time.

## Without a connection

When the server cannot be reached, a notice says so, and the app shows your offline content. You stay signed in. You can:

- play an album or playlist from any track, **Play next**, **Add to queue**, skip and seek,
- search your offline content by the beginnings of words; "Mueller" also finds "Müller",
- mark favorites.

Tracks that are not stored are shown as **Not stored for offline use** and are skipped. The queue of this device is kept, also when you quit the app: at the next start it shows the track at its position, paused.

### When the connection is lost while music plays

The music plays on, with a short gap at most, and the stored tracks of the queue follow one after the other. On a phone or tablet this also works with the screen off. There the app waits 15 seconds for a track that is not stored before it moves on, so that a short gap in the network skips nothing; **Next** moves on at once.

The queue stays whole: skipped tracks keep their places, and when the connection is back, **Previous** or choosing them plays them. If no stored track follows, the music stops; on a phone or tablet it goes on by itself if the connection returns within ten minutes.

### When the server is back

When the server is back, the notice disappears. The music plays on, and the queue you used replaces the queue of this device on the server. If you controlled a [speaker](./speakers) before, it plays on; your device keeps playing by itself. Your plays and favorites are added with the time at which they happened. If a phone or tablet had no contact with the server for more than 24 hours, the queue and the plays reach the server when you open the app. If you changed the same favorite later on another device, that later change wins.

**Sign out** without a connection asks first: signing in again needs the server.

## Space and quality

**Settings › Offline content**:

- **Offline quality:** the bitrate of the copies, by default the same as for streaming. After a change the copies are renewed; each old one plays until its new one is complete.
- **Limit in GB:** how much offline content may use. Without a limit only the free space counts: at least 5 GB of a computer's disk, and 1 GB on a phone or tablet, always stay free. Lowering the limit deletes nothing; nothing more is downloaded.
- **Prefer stored music** (on at first): a track you have stored plays from its copy, also with a connection and also if the copy has a lower quality than you stream. Switched off, the app plays its copy only if it is the very file the server would send; without a connection it plays it in any case.
- **Only over Wi-Fi** (Android app, on at first): see [Only over Wi-Fi](#only-over-wi-fi).
- **Remove everything** ends your marks on this device and deletes the files nobody else needs.
- **Remove content of other accounts** frees the space that other accounts of this device use. They download their marks again when they sign in here.

## Several accounts, changing the server

Each account sees only its own offline content; a file that two accounts need is stored once. If you [change the server](./desktop-app#connect-to-your-server), all offline content of the previous server is removed, and plays and changes to favorites that were not sent yet are lost. The app says how much before you confirm.
