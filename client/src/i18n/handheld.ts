/** Texts that say "computer" for the other devices, as a phone or tablet says them. */
export default {
  de: {
    server: {
      changeWarning:
        'Beim Wechsel wirst du beim bisherigen Server abgemeldet, und alles, was von ihm auf diesem Gerät gespeichert ist, wird gelöscht.',
      outcomes: {
        certificate:
          'Das Zertifikat des Servers wird von diesem Gerät nicht als vertrauenswürdig eingestuft. Deshalb wird keine Verbindung aufgebaut.',
      },
    },
    connect: {
      leaving:
        'Die App ist zurzeit mit {url} verbunden. Beim Verbinden wirst du dort abgemeldet, und alles, was von diesem Server auf diesem Gerät gespeichert ist, wird gelöscht.',
    },
    update: {
      steps: {
        installing:
          'Die Musik auf diesem Gerät hört jetzt auf. Anthology installiert die neue Version und startet neu.',
      },
    },
    apps: {
      authority: {
        text: 'Wer diesen Server betreibt, hat eine eigene Zertifizierungsstelle. Fügst du ihr Zertifikat deinem Gerät hinzu, vertrauen Browser und App dem Server. Wie das geht, steht im Handbuch unter „Die Desktop-App“.',
      },
    },
    offline: {
      description: 'Alben und Playlists, die dieses Gerät zum Hören ohne Verbindung behält.',
      empty: 'Auf diesem Gerät ist nichts für die Offline-Nutzung markiert.',
      problem: {
        disk_full: 'Downloads angehalten: Auf dem Gerät bliebe weniger als 1 GB frei.',
      },
      settings: {
        limitHint: 'Leer: keine eigene Obergrenze. Mindestens 1 GB Speicher bleibt immer frei.',
        used: 'Offline-Inhalte auf diesem Gerät belegen {size}.',
        removeAllConfirm:
          'Deine Markierungen auf diesem Gerät enden, und die geladenen Dateien, die kein anderes Konto braucht, werden gelöscht.',
        removeOthersConfirm:
          'Die Offline-Inhalte aller anderen Konten auf diesem Gerät werden gelöscht. Sie werden wieder geladen, wenn sich die Konten hier anmelden.',
      },
      leaving: { content: 'Die Offline-Inhalte dieses Geräts ({size}) werden entfernt.' },
    },
  },
  en: {
    server: {
      changeWarning:
        'Changing signs you out at the previous server and deletes everything of it that is stored on this device.',
      outcomes: {
        certificate:
          'This device does not trust the certificate of the server. Therefore no connection is made.',
      },
    },
    connect: {
      leaving:
        'The app is connected to {url}. When you connect, you are signed out there, and everything stored from that server on this device is deleted.',
    },
    update: {
      steps: {
        installing:
          'Music on this device stops now. Anthology installs the new version and starts again.',
      },
    },
    apps: {
      authority: {
        text: 'Whoever runs this server has a certificate authority of their own. If you add its certificate to your device, browser and app trust the server. The manual explains how under "The desktop app".',
      },
    },
    offline: {
      description:
        'Albums and playlists that this device keeps for listening without a connection.',
      empty: 'Nothing is marked for offline use on this device.',
      problem: {
        disk_full: 'Downloads stopped: less than 1 GB of the device would stay free.',
      },
      settings: {
        limitHint: 'Empty: no limit of your own. At least 1 GB of storage always stays free.',
        used: 'Offline content on this device uses {size}.',
        removeAllConfirm:
          'Your marks on this device end, and the downloaded files that no other account needs are deleted.',
        removeOthersConfirm:
          'The offline content of all other accounts on this device is deleted. It is downloaded again when they sign in here.',
      },
      leaving: { content: 'The offline content of this device ({size}) is removed.' },
    },
  },
};
