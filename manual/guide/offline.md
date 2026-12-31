# Listening offline

With the [desktop app](./desktop-app) you can take albums and playlists with you and play them without a connection to your server. The [Android app](./android-app) does not offer this yet.

::: info
The web client in the browser offers no offline use: a browser may delete stored files at any time. It also needs a server that knows offline content; with an older one the app does not offer it.
:::

## Make something available offline

Open an album or a playlist and choose **Make available offline**. The app downloads all tracks while you keep using it, and shows the progress next to the button. **Available offline** means that everything is there. **Remove offline copy** removes the mark again; files that another mark needs stay.

A mark is valid for this computer only. It follows later changes: tracks added to a playlist are downloaded, removed ones are deleted, corrected titles appear without a new download, and a better original replaces your copy. If someone else makes their playlist private, your mark ends and its files are deleted. Marking and removing a mark need the connection to the server.

If you quit the app or the connection breaks, the download goes on where it stopped.

## The page Offline

As soon as something is marked, **Offline** appears in the navigation. It lists your albums and playlists with their state:

| State | What it means |
|---|---|
| Waiting for download, Downloading | the app has not fetched everything yet |
| Available offline | all tracks are stored |
| … missing: not enough room | your limit or the disk has no room for the rest |
| … copy is not current | the old copy plays; the new one did not fit or could not be delivered |
| … track cannot be delivered | the server cannot provide it; the others are stored |

**Sync now** checks for changes at once. Otherwise the app does it when it connects, when you change a mark, and from time to time.

## Without a connection

When the server cannot be reached, a notice says so, and the app shows your offline content. You stay signed in. You can:

- play an album or playlist from any track, **Play next**, **Add to queue**, skip and seek,
- search your offline content by the beginnings of words; "Mueller" also finds "Müller",
- mark favorites.

Tracks that are not stored are shown as **Not stored for offline use** and are skipped. The queue of this computer is kept, also when you quit the app.

When the server is back, the notice disappears. The music plays on, and the queue you used replaces the queue of this computer on the server. If you controlled a [speaker](./speakers) before, it plays on; your computer keeps playing by itself. Your plays and favorites are added with the time at which they happened. If you changed the same favorite later on another device, that later change wins.

**Sign out** without a connection asks first: signing in again needs the server.

## Space and quality

**Settings › Offline content**:

- **Offline quality:** the bitrate of the copies, by default the same as for streaming. After a change the copies are renewed; each old one plays until its new one is complete.
- **Limit in GB:** how much offline content may use. Without a limit only the disk counts, and at least 5 GB of it always stay free. Lowering the limit deletes nothing; nothing more is downloaded.
- **Remove everything** ends your marks on this computer and deletes the files nobody else needs.
- **Remove content of other accounts** frees the space that other accounts of this computer use. They download their marks again when they sign in here.

## Several accounts, changing the server

Each account sees only its own offline content; a file that two accounts need is stored once. If you [change the server](./desktop-app#connect-to-your-server), all offline content of the previous server is removed, and plays and changes to favorites that were not sent yet are lost. The app says how much before you confirm.
