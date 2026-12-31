# Die Desktop-App

Anthology gibt es auch als App für Linux, Windows und macOS. Sie hat dieselbe Oberfläche wie im Browser und verbindet sich mit deinem eigenen Server. Die Musik läuft weiter, wenn du ihr Fenster schließt, und über ein Symbol im Infobereich (Tray) steuerst du sie. Außerdem kannst du [offline hören](./offline). Für Smartphones und Tablets gibt es die [Android-App](./android-app).

::: info
Noch bietet keine Version die App an: Ihre Pakete kommen mit der nächsten Version. Bis dahin gibt es nichts herunterzuladen.
:::

## Die App bekommen

### Von deinem Server

Am einfachsten geht es über deinen eigenen Server: Öffne Anthology im Browser auf dem Computer, auf dem du die App haben möchtest, und gehe zu **Einstellungen › Apps**.

<Screenshot name="apps" alt="Der Bereich Apps in den Einstellungen mit dem Paket für diesen Computer an erster Stelle" />

- Das Paket für deinen Computer steht oben, in genau der Version deines Servers. Unter Linux wählst du zuerst deine Distribution. Wird dein System nicht erkannt, stehen alle Pakete gleichrangig da. Auch das Paket **Android** steht in der Liste; es ist für [Smartphones und Tablets](./android-app). Für iPhone und iPad gibt es keine App: Nutze Anthology dort im Browser.
- Der Server holt ein Paket erst, wenn jemand danach fragt: Wähle **Vom Server holen**, warte, bis der Fortschritt fertig ist, und wähle dann **Herunterladen**.
- Der Server prüft jede Datei gegen die vom Anthology-Projekt signierte Liste, bevor er sie anbietet. Prüfsummen musst du also nicht selbst vergleichen.
- Spricht der Server nur HTTP, warnt dein Browser vielleicht vor dem Download oder hält ihn zurück. Behalte die Datei nur, wenn es dein eigener Server in deinem eigenen Netz ist.
- Klappt etwas nicht, sagt die Seite, warum. Dann kannst du das Paket von der Versionsseite nehmen.

[Installiere](#unter-linux-installieren) es dann wie unten beschrieben; die Dateinamen sind dieselben.

### Von der Versionsseite

Jede [Version](https://github.com/anthology-music/anthology/releases) bietet diese Dateien an, `<version>` steht für die Versionsnummer:

| System | Datei |
|---|---|
| Linux (64-Bit, Intel oder AMD): Debian, Ubuntu | `anthology-desktop-<version>-linux-x86_64.deb` |
| Linux (64-Bit, Intel oder AMD): Fedora, openSUSE | `anthology-desktop-<version>-linux-x86_64.rpm` |
| Windows (64-Bit, Intel oder AMD) | `anthology-desktop-<version>-windows-x86_64-setup.exe` |
| macOS (Intel- und Apple-Prozessoren) | `anthology-desktop-<version>-macos-universal.dmg` |

Die Datei `SHA256SUMS` nennt die Prüfsumme jeder Datei. Die Pakete sind nicht mit einem kostenpflichtigen Zertifikat signiert, dein System kann dir also nicht sagen, von wem sie stammen. Lade sie außer von deinem eigenen Server nur von der Versionsseite herunter und vergleiche vor dem Installieren die Prüfsumme.

- **Linux:** Führe im Ordner mit dem Paket und `SHA256SUMS` `sha256sum --check --ignore-missing SHA256SUMS` aus. Die Zeile deiner Datei muss auf `OK` enden.
- **macOS:** Führe im Terminal in diesem Ordner `shasum -a 256 --check --ignore-missing SHA256SUMS` aus. Die Zeile deiner Datei muss auf `OK` enden.
- **Windows:** Führe in PowerShell `Get-FileHash .\anthology-desktop-<version>-windows-x86_64-setup.exe` aus und vergleiche den Wert mit der Zeile dieser Datei in `SHA256SUMS`. Groß- und Kleinschreibung spielt keine Rolle.

Wie du eine installierte App aktualisierst, steht unter [Die App aktualisieren](#update).

## Unter Linux installieren

Die Paketverwaltung installiert auch, was die App aus deiner Distribution braucht. Im Ordner mit dem Paket:

- **Debian, Ubuntu:** `sudo apt install ./anthology-desktop-<version>-linux-x86_64.deb`
- **Fedora:** `sudo dnf install ./anthology-desktop-<version>-linux-x86_64.rpm`. Lehnt dnf das Paket ab, weil es nicht signiert ist, ergänze `--nogpgcheck`; dnf prüft bei dieser Installation dann keine Signaturen.
- **openSUSE:** `sudo zypper install --allow-unsigned-rpm ./anthology-desktop-<version>-linux-x86_64.rpm`

Musik im Format AAC braucht einen Decoder von GStreamer. Die normale Installation oben bringt ihn mit. Nur wenn du empfohlene Pakete abgeschaltet hast, installiere ihn selbst: `gstreamer1.0-libav` unter Debian und Ubuntu, `gstreamer-plugins-libav` unter openSUSE, `gstreamer1-plugins-bad-free` unter Fedora.

## Unter Windows installieren

1. Starte die Setup-Datei. Sie installiert die App nur für deinen Benutzer und braucht keine Administratorrechte.
2. Windows zeigt **Der Computer wurde durch Windows geschützt**, weil es den Herausgeber nicht kennt. Hast du die Prüfsumme verglichen, wähle **Weitere Informationen** und dann **Trotzdem ausführen**.

Hält schon dein Browser den Download zurück, wähle dort, die Datei zu behalten.

Ist die **Intelligente App-Steuerung** eingeschaltet (Windows 11), blockiert Windows die App und bietet keine Ausnahme für einzelne Apps. Du kannst Anthology stattdessen im Browser nutzen oder die Intelligente App-Steuerung unter **Windows-Sicherheit › App- und Browsersteuerung** ausschalten; damit entfällt dieser Schutz für alle Programme. Auf einem von einer Organisation verwalteten Computer frage deren Administratoren.

## Unter macOS installieren

1. Öffne die `.dmg`-Datei und ziehe **Anthology** in **Programme**.
2. Öffne Anthology. macOS lehnt das ab, weil Apple die App nicht geprüft hat. Schließe die Meldung.
3. Öffne **Systemeinstellungen › Datenschutz & Sicherheit** und scrolle zum Bereich **Sicherheit**. Klicke neben der Meldung zu Anthology auf **Dennoch öffnen**. Die Schaltfläche ist etwa eine Stunde lang da, nachdem du die App zu öffnen versucht hast.
4. Bestätige mit deinem Passwort und öffne die App.

Das ist einmal je Version nötig, die du von Hand installierst, nicht nach einem [Update durch die App](#update).

## Mit deinem Server verbinden

### Aus dem Browser {#connect-link}

Am schnellsten geht es so: Gehe im Browser, angemeldet, zu **Einstellungen › Apps** und wähle **App verbinden**. Dein Browser fragt vielleicht, ob er Anthology öffnen darf; erlaube es. Die App zeigt dann die vollständige Adresse des Servers und fragt, ob sie sich verbinden soll. Prüfe die Adresse und bestätige. Du bist angemeldet, ohne Adresse oder Passwort einzugeben, und die App sagt dir, als wer.

- Jede Website kann versuchen, einen solchen Link zu öffnen. Brich ab, wenn du nicht gerade selbst **App verbinden** gewählt hast oder die Adresse nicht die deines Servers ist. Bis du bestätigst, nimmt die App mit nichts Kontakt auf.
- Gehört die App zu einem anderen Server, nennt die Frage beide. Nach deiner Bestätigung wirst du beim bisherigen abgemeldet, und alles, was die App von ihm gespeichert hat, wird gelöscht. Klappt das Verbinden nicht, bleibt die App, wie sie war.
- Der Link gilt einmal und fünf Minuten lang. Ist er abgelaufen, wähle erneut **App verbinden**.
- Passiert nichts, ist die App noch nicht installiert, oder deine Oberfläche öffnet solche Links nicht: Gib die Adresse wie unten von Hand ein.

### Von Hand

Beim ersten Start fragt die App nach der **Adresse des Servers**. Gib Rechnernamen oder IP-Adresse ein, zum Beispiel `music.example.org` oder `192.168.1.10:8400`, und wähle **Verbinden**. Ohne `http://` oder `https://` versucht die App zuerst die verschlüsselte Verbindung (HTTPS).

Spricht der Server nur HTTP, sagt die App, dass die Verbindung nicht verschlüsselt ist: Andere im selben Netz können mitlesen, auch dein Passwort. Im eigenen Netz kannst du **Ohne Verschlüsselung verbinden** wählen. Die **Einstellungen** zeigen weiterhin, dass die Verbindung nicht verschlüsselt ist.

**Server wechseln** auf der Anmeldeseite oder unter **Einstellungen › Verbunden mit** verbindet dich mit einem anderen Server. Beim bisherigen wirst du abgemeldet, und alles, was die App von ihm gespeichert hat, wird gelöscht.

Die Anmeldung liegt im Anmeldedatenspeicher deines Systems (Schlüsselbund bzw. Anmeldeinformationsverwaltung). Gibt es keinen, sagt die App das, und du meldest dich nach dem Beenden neu an.

## Ein Zertifikat deiner eigenen Zertifizierungsstelle

Die App akzeptiert die Zertifikate, denen dein System vertraut, und bietet keine Möglichkeit, einen Zertifikatsfehler zu übergehen. Hat dein Server ein Zertifikat einer eigenen Zertifizierungsstelle, füge das Zertifikat dieser Stelle (eine `.crt`- oder `.pem`-Datei, niemals ihren privaten Schlüssel) deinem System hinzu. Starte danach die App neu.

Stellt die Person, die deinen Server betreibt, das Zertifikat bereit, findest du es unter **Einstellungen › Apps** mit seinem Fingerabdruck (SHA-256). **Vergleiche den Fingerabdruck auf einem anderen Weg mit dieser Person**, zum Beispiel am Telefon, bevor du das Zertifikat hinzufügst: Eine Verbindung, vor der dein Browser warnt, kann ihr eigenes Zertifikat nicht bestätigen. **Fingerabdruck kopieren** hilft dir beim Vergleichen oder Weitergeben.

**Windows**

1. Öffne die Zertifikatsdatei und wähle **Zertifikat installieren…**.
2. Wähle **Aktueller Benutzer**, dann **Alle Zertifikate in folgendem Speicher speichern** und dort **Vertrauenswürdige Stammzertifizierungsstellen**.
3. Schließe den Assistenten ab und bestätige die Warnung.

**macOS**

1. Öffne die Zertifikatsdatei; die **Schlüsselbundverwaltung** fügt sie deinem Anmeldeschlüsselbund hinzu.
2. Doppelklicke dort auf das Zertifikat, öffne **Vertrauen** und stelle **Bei Verwendung dieses Zertifikats** auf **Immer vertrauen**.
3. Schließe das Fenster und bestätige mit deinem Passwort.

**Linux** (für Debian und Ubuntu muss die Datei auf `.crt` enden)

| Distribution | Befehle |
|---|---|
| Debian, Ubuntu | `sudo cp my-ca.crt /usr/local/share/ca-certificates/` und `sudo update-ca-certificates` |
| Fedora | `sudo cp my-ca.crt /etc/pki/ca-trust/source/anchors/` und `sudo update-ca-trust` |
| openSUSE | `sudo cp my-ca.crt /etc/pki/trust/anchors/` und `sudo update-ca-certificates` |

Füge nur eine Stelle hinzu, der du vertraust: Sie kann auf diesem Computer für jede Website bürgen.

## Fenster und Tray

- **Du schließt das Fenster, während Musik auf diesem Computer läuft:** Das Fenster verschwindet, die Musik läuft weiter, auch mit den folgenden Einträgen der Warteschlange. Die App läuft weiter, auch wenn die Warteschlange endet oder du pausierst.
- **Du schließt das Fenster, während hier nichts läuft,** auch wenn nur ein [Lautsprecher](./speakers) spielt: Die App wird beendet. Der Lautsprecher spielt weiter.
- **Das Tray-Symbol** bietet **Fenster anzeigen**, **Abspielen** bzw. **Pause**, **Nächster Titel** und **Beenden**. Unter macOS sitzt es in der Menüleiste, unter Windows im Infobereich, eventuell hinter dem Pfeil.
- **Beenden** stoppt die Wiedergabe, merkt sich die Stelle und beendet die App.

Manche Linux-Oberflächen zeigen keine Tray-Symbole, GNOME zum Beispiel ohne Erweiterung nicht. Starte die App erneut, um ihr Fenster zurückzubekommen: Es läuft immer nur eine.

## Links und Downloads

Links zu anderen Websites öffnen sich in deinem Browser. Ein [Download](./downloads) fragt, wohin die Datei gespeichert werden soll, und sagt, ob das geklappt hat.

## Die App aktualisieren {#update}

Ist dein Server neuer als die App, sagt das ein Hinweis unten im Fenster, ebenso **Einstellungen › Apps**. Ohne deine Wahl wird nichts installiert. **Später** blendet den Hinweis bis zum nächsten Start der App aus. Eine ältere Version installiert die App nie.

### Windows und macOS

1. Wähle **Aktualisieren**. Dein Server holt die neue Version, falls er sie noch nicht hat, und die App lädt sie herunter und prüft sie. Deine Musik läuft weiter.
2. Dann sagt die App, dass die Musik auf diesem Computer aufhört, installiert die neue Version und startet neu. Du bleibst angemeldet.

Unter **macOS** fragt das System nach jedem Update nach dem Passwort deines Macs, bevor die neue Version deine gespeicherte Anmeldung nutzen darf. Wähle **Immer erlauben**; damit ist die Frage bis zum nächsten Update beantwortet. Lehnst du ab, bittet dich die App, dich neu anzumelden.

Unter macOS muss die App in **Programme** liegen, um sich selbst zu aktualisieren. Startest du sie aus der `.dmg`-Datei oder aus dem Download-Ordner, bittet sie dich, sie zuerst dorthin zu verschieben.

Klappt etwas nicht, sagt die App, warum, und bleibt benutzbar. Wähle **Erneut versuchen** oder nimm das Paket von der Versionsseite.

### Linux oder eine Verbindung ohne Verschlüsselung

Unter Linux und wenn dein Server nur HTTP spricht, installiert die App nichts selbst. Wähle im Hinweis das Paket, speichere es und installiere es über die alte Version:

- **Linux:** mit den Befehlen unter [Unter Linux installieren](#unter-linux-installieren), danach Anthology neu starten.
- **Windows:** Beende Anthology über das Tray-Symbol und starte dann die Setup-Datei.
- **macOS:** Beende Anthology, öffne die `.dmg`-Datei und ziehe die App in **Programme**, wobei du die alte ersetzt.

## Versionen von App und Server

Ist die App älter als der Server, bietet sie das [Update](#update) an. Ist sie neuer und passen beide nicht zusammen, nennt ein Hinweis beide Versionen: Aktualisiere den Server. Läuft auf deinem Server eine Version, die nie veröffentlicht wurde, verweist der Hinweis stattdessen auf die Versionsseite. **Einstellungen › Über Anthology** zeigt auch die Lizenzen der Komponenten der App.
