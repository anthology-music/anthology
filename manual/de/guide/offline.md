# Offline hören

Mit der [Desktop-App](./desktop-app) nimmst du Alben und Playlists mit und hörst sie ohne Verbindung zu deinem Server. Die [Android-App](./android-app) bietet das noch nicht.

::: info
Die Web-Oberfläche im Browser bietet keine Offline-Nutzung: Ein Browser darf gespeicherte Dateien jederzeit löschen. Außerdem braucht es einen Server, der Offline-Inhalte kennt; bei einem älteren bietet die App sie nicht an.
:::

## Etwas offline verfügbar machen

Öffne ein Album oder eine Playlist und wähle **Offline verfügbar machen**. Die App lädt alle Titel, während du sie weiter benutzt, und zeigt den Fortschritt neben der Schaltfläche. **Offline verfügbar** heißt, dass alles da ist. **Offline-Kopie entfernen** hebt die Markierung wieder auf; Dateien, die eine andere Markierung braucht, bleiben.

Eine Markierung gilt nur für diesen Computer. Sie folgt späteren Änderungen: Titel, die zu einer Playlist kommen, werden geladen, entfernte gelöscht, korrigierte Titel erscheinen ohne neuen Download, und ein besseres Original ersetzt deine Kopie. Macht jemand anderes seine Playlist privat, endet deine Markierung, und ihre Dateien werden gelöscht. Markieren und eine Markierung aufheben geht nur mit Verbindung zum Server.

Beendest du die App oder bricht die Verbindung ab, geht der Download dort weiter, wo er war.

## Die Seite Offline

Sobald etwas markiert ist, erscheint **Offline** in der Navigation. Sie führt deine Alben und Playlists mit ihrem Stand auf:

| Stand | Was er bedeutet |
|---|---|
| Wartet auf den Download, Wird geladen | die App hat noch nicht alles geholt |
| Offline verfügbar | alle Titel sind gespeichert |
| … fehlen: nicht genug Platz | deine Obergrenze oder die Festplatte lässt den Rest nicht zu |
| … Kopie ist nicht aktuell | die alte Kopie spielt; die neue passte nicht oder konnte nicht geliefert werden |
| … Titel kann nicht geliefert werden | der Server kann ihn nicht liefern; die anderen sind gespeichert |

**Jetzt synchronisieren** sucht sofort nach Änderungen. Sonst tut die App das beim Verbinden, wenn du eine Markierung änderst, und von Zeit zu Zeit.

## Ohne Verbindung

Ist der Server nicht erreichbar, sagt ein Hinweis das, und die App zeigt deine Offline-Inhalte. Du bleibst angemeldet. Du kannst:

- ein Album oder eine Playlist ab jedem Titel abspielen, **Als Nächstes spielen**, **Zur Warteschlange hinzufügen**, überspringen und spulen,
- deine Offline-Inhalte nach Wortanfängen durchsuchen; „Mueller“ findet auch „Müller“,
- Favoriten setzen.

Nicht gespeicherte Titel erscheinen als **Nicht offline gespeichert** und werden übersprungen. Die Warteschlange dieses Computers bleibt erhalten, auch wenn du die App beendest.

Ist der Server wieder da, verschwindet der Hinweis. Die Musik läuft weiter, und die Warteschlange, die du benutzt hast, ersetzt die dieses Computers auf dem Server. Hast du vorher einen [Lautsprecher](./speakers) gesteuert, spielt er weiter; dein Computer spielt für sich. Deine Wiedergaben und Favoriten werden mit dem Zeitpunkt nachgetragen, zu dem sie passiert sind. Hast du denselben Favoriten später auf einem anderen Gerät geändert, gilt die spätere Änderung.

**Abmelden** ohne Verbindung fragt zuerst nach: Für eine neue Anmeldung braucht es den Server.

## Platz und Qualität

**Einstellungen › Offline-Inhalte**:

- **Offline-Qualität:** die Bitrate der Kopien, voreingestellt wie beim Streaming. Nach einer Änderung werden die Kopien erneuert; jede alte spielt, bis ihre neue vollständig ist.
- **Obergrenze in GB:** wie viel die Offline-Inhalte belegen dürfen. Ohne Obergrenze zählt nur die Festplatte, und mindestens 5 GB davon bleiben immer frei. Eine kleinere Obergrenze löscht nichts; es wird nichts mehr geladen.
- **Alles entfernen** beendet deine Markierungen auf diesem Computer und löscht die Dateien, die sonst niemand braucht.
- **Inhalte anderer Konten entfernen** gibt den Platz frei, den andere Konten dieses Computers belegen. Sie laden ihre Markierungen wieder, wenn sie sich hier anmelden.

## Mehrere Konten, Server wechseln

Jedes Konto sieht nur seine eigenen Offline-Inhalte; eine Datei, die zwei Konten brauchen, wird einmal gespeichert. [Wechselst du den Server](./desktop-app#mit-deinem-server-verbinden), werden alle Offline-Inhalte des bisherigen entfernt, und noch nicht übertragene Wiedergaben und Änderungen an Favoriten gehen verloren. Die App sagt vor der Bestätigung, wie viel das ist.
