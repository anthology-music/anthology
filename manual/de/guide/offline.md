# Offline hören

Mit der [Desktop-App](./desktop-app) und der [Android-App](./android-app) nimmst du Alben und Playlists mit und hörst sie ohne Verbindung zu deinem Server.

::: info
Die Web-Oberfläche im Browser bietet keine Offline-Nutzung: Ein Browser darf gespeicherte Dateien jederzeit löschen. Außerdem brauchen die Apps einen Server, der Offline-Inhalte kennt; bei einem älteren bieten sie sie nicht an.
:::

## Etwas offline verfügbar machen

Öffne ein Album oder eine Playlist und wähle **Offline verfügbar machen**. Die App lädt alle Titel, während du sie weiter benutzt, und zeigt den Fortschritt neben der Schaltfläche. **Offline verfügbar** heißt, dass alles da ist. **Offline-Kopie entfernen** hebt die Markierung wieder auf; Dateien, die eine andere Markierung braucht, bleiben.

Eine Markierung gilt nur für dieses Gerät. Sie folgt späteren Änderungen: Titel, die zu einer Playlist kommen, werden geladen, entfernte gelöscht, korrigierte Titel erscheinen ohne neuen Download, und ein besseres Original ersetzt deine Kopie. Macht jemand anderes seine Playlist privat, endet deine Markierung, und ihre Dateien werden gelöscht. Markieren und eine Markierung aufheben geht nur mit Verbindung zum Server.

Beendest du die App oder bricht die Verbindung ab, geht der Download dort weiter, wo er war.

## Herunterladen auf Smartphone und Tablet {#downloads-android}

Die Android-App lädt im Hintergrund, auch wenn der Bildschirm aus ist oder du eine andere App benutzt. Eine Benachrichtigung zeigt, wie viele Dateien fertig sind. Bei deiner ersten Markierung fragt Android, ob Anthology Benachrichtigungen zeigen darf; lehnst du ab, läuft der Download trotzdem.

### Nur über WLAN {#only-over-wi-fi}

Anfangs lädt die App nur über Verbindungen, die Android nicht als getaktet zählt. Solange sie wartet, steht dort **Wartet auf WLAN**. Soll auch über das Mobilfunknetz geladen werden, schalte unter **Einstellungen › Offline-Inhalte** **Nur über WLAN** aus und wähle **Speichern**.

Getaktet sind das Mobilfunknetz, der Hotspot eines anderen Smartphones, ein WLAN, das du in Android als getaktet gekennzeichnet hast (Android 8 teilt das Apps nicht mit), und je nach VPN-App auch eine Verbindung über ein VPN.

**Ein WLAN ohne Internet,** etwa zu Hause bei gestörtem Anschluss oder ein Netz, in dem nur dein Server steht: Solange daneben das Mobilfunknetz funktioniert, schickt Android die App über Mobilfunk, und der Download wartet. Schalte entweder die mobilen Daten aus oder wähle in Android, mit diesem WLAN verbunden zu bleiben.

### Einen Download anhalten

**Stopp** in der Benachrichtigung beendet den Download. Was fertig ist, bleibt verfügbar, und deine Markierungen bleiben. Es wird nichts mehr geladen, auch nicht für neue Markierungen, bis die App neu gestartet wird. Soll es früher weitergehen, wähle **Jetzt synchronisieren**.

Ein Download, der länger als 24 Stunden auf WLAN gewartet hat, geht weiter, sobald du die App öffnest.

## Die Seite Offline

Sobald etwas markiert ist, erscheint **Offline** in der Navigation. Sie führt deine Alben und Playlists mit ihrem Stand auf:

| Stand | Was er bedeutet |
|---|---|
| Wartet auf den Download, Wird geladen | die App hat noch nicht alles geholt |
| Offline verfügbar | alle Titel sind gespeichert |
| Wartet auf WLAN | Android-App: Der [Download wartet](#only-over-wi-fi) auf eine Verbindung, die nicht getaktet ist |
| Angehalten, Download angehalten | Android-App: Du hast in der Benachrichtigung **Stopp** gewählt |
| … fehlen: nicht genug Platz | deine Obergrenze oder die Festplatte lässt den Rest nicht zu |
| … Kopie ist nicht aktuell | die alte Kopie spielt; die neue passte nicht oder konnte nicht geliefert werden |
| … Titel kann nicht geliefert werden | der Server kann ihn nicht liefern; die anderen sind gespeichert |

**Jetzt synchronisieren** sucht sofort nach Änderungen. Sonst tut die App das beim Verbinden, wenn du eine Markierung änderst, und von Zeit zu Zeit.

## Ohne Verbindung

Ist der Server nicht erreichbar, sagt ein Hinweis das, und die App zeigt deine Offline-Inhalte. Du bleibst angemeldet. Du kannst:

- ein Album oder eine Playlist ab jedem Titel abspielen, **Als Nächstes spielen**, **Zur Warteschlange hinzufügen**, überspringen und spulen,
- deine Offline-Inhalte nach Wortanfängen durchsuchen; „Mueller“ findet auch „Müller“,
- Favoriten setzen.

Nicht gespeicherte Titel erscheinen als **Nicht offline gespeichert** und werden übersprungen. Die Warteschlange dieses Geräts bleibt erhalten, auch wenn du die App beendest: Beim nächsten Start zeigt sie den Titel an seiner Stelle, pausiert.

### Wenn die Verbindung beim Hören abbricht

Die Musik läuft weiter, höchstens mit einer kurzen Lücke, und die gespeicherten Titel der Warteschlange folgen nacheinander. Auf Smartphone und Tablet geht das auch bei ausgeschaltetem Bildschirm. Dort wartet die App bei einem nicht gespeicherten Titel 15 Sekunden, bevor sie weitergeht, damit eine kurze Netzlücke nichts überspringt; **Weiter** geht sofort weiter.

Die Warteschlange bleibt vollständig: Übersprungene Titel behalten ihren Platz, und ist die Verbindung zurück, spielst du sie mit **Zurück** oder indem du sie auswählst. Folgt kein gespeicherter Titel, hört die Musik auf; auf Smartphone und Tablet macht sie von selbst weiter, wenn die Verbindung innerhalb von zehn Minuten zurückkommt.

### Wenn der Server wieder da ist

Ist der Server wieder da, verschwindet der Hinweis. Die Musik läuft weiter, und die Warteschlange, die du benutzt hast, ersetzt die dieses Geräts auf dem Server. Hast du vorher einen [Lautsprecher](./speakers) gesteuert, spielt er weiter; dein Gerät spielt für sich. Deine Wiedergaben und Favoriten werden mit dem Zeitpunkt nachgetragen, zu dem sie passiert sind. Hatte ein Smartphone oder Tablet länger als 24 Stunden keinen Kontakt zum Server, erreichen die Warteschlange und die Wiedergaben den Server, sobald du die App öffnest. Hast du denselben Favoriten später auf einem anderen Gerät geändert, gilt die spätere Änderung.

**Abmelden** ohne Verbindung fragt zuerst nach: Für eine neue Anmeldung braucht es den Server.

## Platz und Qualität

**Einstellungen › Offline-Inhalte**:

- **Offline-Qualität:** die Bitrate der Kopien, voreingestellt wie beim Streaming. Nach einer Änderung werden die Kopien erneuert; jede alte spielt, bis ihre neue vollständig ist.
- **Obergrenze in GB:** wie viel die Offline-Inhalte belegen dürfen. Ohne Obergrenze zählt nur der freie Platz: Auf der Festplatte eines Computers bleiben immer mindestens 5 GB frei, auf Smartphone und Tablet 1 GB. Eine kleinere Obergrenze löscht nichts; es wird nichts mehr geladen.
- **Gespeicherte Musik bevorzugen** (anfangs an): Ein gespeicherter Titel spielt aus seiner Kopie, auch mit Verbindung und auch wenn die Kopie eine geringere Qualität hat als dein Streaming. Ausgeschaltet spielt die App ihre Kopie nur, wenn sie genau die Datei ist, die der Server schicken würde; ohne Verbindung spielt sie sie in jedem Fall.
- **Nur über WLAN** (Android-App, anfangs an): siehe [Nur über WLAN](#only-over-wi-fi).
- **Alles entfernen** beendet deine Markierungen auf diesem Gerät und löscht die Dateien, die sonst niemand braucht.
- **Inhalte anderer Konten entfernen** gibt den Platz frei, den andere Konten dieses Geräts belegen. Sie laden ihre Markierungen wieder, wenn sie sich hier anmelden.

## Mehrere Konten, Server wechseln

Jedes Konto sieht nur seine eigenen Offline-Inhalte; eine Datei, die zwei Konten brauchen, wird einmal gespeichert. [Wechselst du den Server](./desktop-app#mit-deinem-server-verbinden), werden alle Offline-Inhalte des bisherigen entfernt, und noch nicht übertragene Wiedergaben und Änderungen an Favoriten gehen verloren. Die App sagt vor der Bestätigung, wie viel das ist.
