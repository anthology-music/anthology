# Die Android-App

Anthology gibt es auch als App für Android-Smartphones und -Tablets. Sie hat dieselbe Oberfläche wie im Browser, verbindet sich mit deinem eigenen Server und spielt auch bei ausgeschaltetem Bildschirm weiter.

::: info
Noch bietet keine Version die App an: Sie kommt mit der nächsten Version. Bis dahin gibt es nichts herunterzuladen.
:::

## Was du brauchst

- Android 8.0 oder neuer.
- Eine aktuelle **Android System WebView** (Version 115 oder neuer). Ist deine älter, sagt die App das und nennt, was du aktualisieren musst: Aktualisiere sie in deinem App-Store (auf manchen Geräten heißt sie „Chrome“) und öffne Anthology dann erneut.

Die App läuft auch ohne die Dienste von Google.

## Die App bekommen {#get}

### Von deinem Server

1. Öffne Anthology im Browser auf deinem Smartphone oder Tablet, melde dich an und gehe zu **Einstellungen › Apps**. Das Paket für dein Gerät steht oben unter **Für dieses Gerät**, in genau der Version deines Servers.
2. Hat der Server das Paket noch nicht, wähle **Vom Server holen** und warte, bis der Fortschritt fertig ist.
3. Wähle **Herunterladen**.
4. Öffne die heruntergeladene Datei, zum Beispiel über den Download-Hinweis des Browsers oder deine Dateien-App.
5. Beim ersten Mal lässt Android nicht zu, dass dein Browser Apps installiert. Folge der Meldung in die Einstellungen, erlaube deinem Browser, unbekannte Apps zu installieren, gehe zurück und bestätige die Installation.

<Screenshot name="apps-android" alt="Der Bereich Apps in den Einstellungen auf einem Smartphone, mit dem Android-Paket an erster Stelle" />

Dein Browser warnt vielleicht, dass eine solche Datei deinem Gerät schaden kann, und Android, dass die App von einem unbekannten Entwickler stammt, oder bietet an, sie zu prüfen. Mache nur weiter, wenn die Datei von deinem eigenen Server oder von der Versionsseite des Projekts stammt. Spricht dein Server nur HTTP, hält dein Browser den Download vielleicht auch zurück.

Manche Tablets zeigen Websites wie auf einem Computer an. Dann steht die App nicht oben: Nimm **Android** aus der Liste der Pakete.

Ab 2027 will Google, dass die Entwickler von Apps registriert sind, auch für Apps, die außerhalb von Google Play installiert werden, auf von Google zertifizierten Android-Geräten. Die Installation kann dann mehr Schritte brauchen, als hier beschrieben.

### Von der Versionsseite

Jede [Version](https://github.com/anthology-music/anthology/releases) bietet die Datei `anthology-android-<version>.apk` an, `<version>` steht für die Versionsnummer. Die Datei `SHA256SUMS` daneben nennt ihre Prüfsumme. Nimm die Version deines Servers.

## Mit deinem Server verbinden

### Aus dem Browser {#connect-link}

Ist die App installiert, geht es so am schnellsten: Gehe im Browser auf demselben Smartphone, angemeldet, zu **Einstellungen › Apps** und wähle **App verbinden**. Die App öffnet sich, zeigt die vollständige Adresse des Servers und fragt **App verbinden?** Prüfe die Adresse und wähle **Verbinden**. Du bist angemeldet, ohne Adresse oder Passwort einzugeben.

- Der Link geht an die Anthology-App und an keine andere.
- Brich ab, wenn du nicht gerade selbst **App verbinden** gewählt hast oder die Adresse nicht die deines Servers ist. Bis du bestätigst, nimmt die App mit nichts Kontakt auf.
- Der Link gilt einmal und fünf Minuten lang. Ist er abgelaufen, wähle erneut **App verbinden**.
- Passiert nichts oder landest du im Play Store, ist die App noch nicht installiert (im Play Store gibt es sie nicht): [Hole sie](#get) zuerst oder gib die Adresse von Hand ein.

### Von Hand

Beim ersten Start gib die **Adresse des Servers** ein, zum Beispiel `music.example.org` oder `192.168.1.10:8400`, und wähle **Verbinden**. Ohne `http://` oder `https://` versucht die App zuerst die verschlüsselte Verbindung (HTTPS). Spricht der Server nur HTTP, sagt die App das: Andere im selben Netz können mitlesen, auch dein Passwort. Im eigenen Netz kannst du **Ohne Verschlüsselung verbinden** wählen. Dann melde dich an.

**Server wechseln** auf der Anmeldeseite oder unter **Einstellungen › Verbunden mit** verbindet dich mit einem anderen Server. Beim bisherigen wirst du abgemeldet, und alles, was die App von ihm gespeichert hat, wird gelöscht.

Die Anmeldung liegt verschlüsselt auf dem Gerät. Sie ist nicht Teil der Sicherungen deines Smartphones, auf einem neuen meldest du dich also neu an. Kann Android sie nicht speichern, sagt die App, dass die Anmeldung endet, wenn du die App beendest.

## Die Erlaubnis für das lokale Netz

Neuere Android-Versionen (ab 17) fragen, bevor eine App Geräte in deinem Heimnetz erreichen darf. Steht dein Server dort, erklärt die App zuerst, warum sie das braucht: Wähle **Zugriff erlauben** und stimme der Frage des Systems zu. Bei einem Server im Internet fragt die App nicht. Sie fragt vielleicht auch erst später, zum Beispiel wenn du nach Hause kommst und der Name des Servers zu einer Adresse in deinem Netz führt.

Lehnst du ab oder entziehst du die Erlaubnis später, erreicht die App den Server nicht und sagt das. Wähle **Einstellungen öffnen** und erlaube es dort.

## Ein Zertifikat deiner eigenen Zertifizierungsstelle

Hat dein Server ein Zertifikat einer eigenen Zertifizierungsstelle, vertrauen App und Browser ihm erst, wenn du das Zertifikat dieser Stelle (niemals ihren privaten Schlüssel) deinem Gerät hinzugefügt hast.

1. Gehe im Browser zu **Einstellungen › Apps** und prüfe den **Fingerabdruck (SHA-256)**: **Vergleiche ihn auf einem anderen Weg mit der Person, die deinen Server betreibt**, zum Beispiel am Telefon. Eine Verbindung, vor der dein Browser warnt, kann ihr eigenes Zertifikat nicht bestätigen.
2. Wähle **Zertifikat herunterladen**.
3. Suche in den Einstellungen von Android nach „Zertifikat“, wähle, ein **CA-Zertifikat** zu installieren, und die heruntergeladene Datei. Die Bezeichnungen unterscheiden sich je nach Hersteller. Android warnt, dass, wer die Zertifizierungsstelle besitzt, deine Daten mitlesen kann; mache nur weiter, wenn du der Person vertraust, die den Server betreibt.
4. Starte die App neu.

## Hören

- Die Musik läuft weiter, wenn der Bildschirm aus ist und während du andere Apps benutzt, durch die ganze Warteschlange. Die nächsten Titel werden von selbst geladen.
- Die Benachrichtigung, der Sperrbildschirm und die Tasten deines Kopfhörers zeigen und steuern, was läuft: Titel, Künstler und Cover, Pause, weiter und zurück.
- Ein Anruf unterbricht die Musik; nach dem Anruf läuft sie weiter. Ziehst du den Kopfhörer ab oder trennst ihn, pausiert die Musik und läuft nicht über den Lautsprecher weiter.
- Die Lautstärke stellst du mit den Tasten deines Geräts ein; der Player hat keinen eigenen Regler.
- **Wischst du die App aus den zuletzt verwendeten Apps, endet die Musik.** Öffnest du die App wieder, steht die Warteschlange pausiert da: Drücke auf Abspielen, um weiterzuhören.
- Alben und Playlists, die du [offline verfügbar gemacht](./offline) hast, spielen ohne Verbindung.
- Ist das Netz weg und sind die nächsten Titel nicht gespeichert, läuft die Musik so weit, wie sie geladen ist. Bis zu zehn Minuten wartet die App und macht von selbst weiter, sobald das Netz zurück ist; danach bleibt sie pausiert. Titel, die in dieser Zeit liefen, stehen im Verlauf mit der Zeit, zu der das Netz wieder da war.
- Ein Titel, der sich nicht abspielen lässt, wird übersprungen. Solange dein Server einen Titel noch umwandelt, kannst du darin nicht springen.
- Hat dein Smartphone den Server 24 Stunden lang nicht erreicht, öffne die App einmal, bevor du bei ausgeschaltetem Bildschirm streamst. Gespeicherte Titel spielen auch ohne das; Warteschlange und Wiedergaben erreichen den Server, sobald du die App öffnest.
- Steuert dein Smartphone einen [Lautsprecher](./speakers), spielt es selbst nichts, und der Lautsprecher spielt weiter, wenn du die App verlässt.

### Akku-Einstellungen

Manche Hersteller beenden Apps im Hintergrund, um Strom zu sparen, auch während sie Musik abspielen. Hört die Musik nach einer Weile von selbst auf, öffne die Einstellungen deines Geräts, suche die Akku- bzw. Hintergrund-Einstellungen von Anthology und erlaube der App, uneingeschränkt zu laufen. Die Bezeichnungen unterscheiden sich von Gerät zu Gerät.

## Offline

Markiere Alben und Playlists, um sie ohne Verbindung zu hören: [Offline hören](./offline) erklärt die Downloads, **Nur über WLAN**, was bei einem Verbindungsabbruch passiert, und den belegten Platz.

## Downloads und Links

Ein [Download](./downloads) fragt, wohin die Datei gespeichert werden soll, und sagt, ob das geklappt hat. Links zu anderen Websites öffnen sich in deinem Browser. **Zurück** schließt ein offenes Menü oder einen Dialog, geht dann eine Seite zurück und verlässt auf der ersten Seite die App; die Musik läuft weiter.

## Die App aktualisieren {#update}

Ist dein Server neuer als die App, sagt das ein Hinweis in der App, ebenso **Einstellungen › Apps**. Ohne deine Wahl wird nichts installiert. **Später** blendet den Hinweis bis zum nächsten Start der App aus.

1. Wähle **Aktualisieren**. Dein Server holt die neue Version, falls er sie noch nicht hat, und die App lädt sie herunter und prüft sie.
2. Beim ersten Mal musst du der App selbst erlauben, Apps zu installieren (die Android-Erlaubnis für unbekannte Apps). Die App erklärt das unter **Installation erlauben**: Wähle **Einstellung öffnen**, erlaube es dort, kehre zur App zurück und wähle noch einmal **Aktualisieren**.
3. Android fragt, ob das Update installiert werden soll. Die Musik hört erst auf, wenn die Installation beginnt. Lehnst du ab, ändert sich nichts.
4. Öffne die App wieder, falls Android das nicht selbst macht. Du bist weiterhin angemeldet.

Die App installiert nur ein Paket der angekündigten Version, das die Android-Signatur des Projekts trägt, und nie eine ältere Version. Das gilt auch über reines HTTP.

## Was die App noch nicht kann

- Sie ist nicht im Google Play Store.
- Sie liest keine CDs ein.
- Sie läuft nicht auf dem Autodisplay (Android Auto), und du kannst keinen Lautsprecher vom Sperrbildschirm aus steuern.
