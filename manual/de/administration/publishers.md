# Verlage

Arrangements und Medleys für Blasmusik stehen oft nur in den Katalogen ihrer Verlage. Erfasse einen Verlag, damit Anthology Angaben wie Arrangeur, Besetzung, Schwierigkeitsgrad, Dauer und Bestellnummer von seiner Website lesen kann. Verlage verwalten nur Administratoren, unter **Einstellungen › Verlage**.

Aktive Verlage werden nach den Werken deiner Bibliothek durchsucht: einmal am Tag nach Arrangements, Medleys, Bearbeitungen und Werken mit Arrangeur (höchstens 200 Werke je Verlag und Tag, jedes nach 90 Tagen erneut), und nach einem Werk, wenn jemand aus Redaktion oder Administration auf [seiner Seite](../guide/works#verlage-durchsuchen) **Verlage durchsuchen** startet.

## Deine Verantwortung

Du bist als Betreiber dafür verantwortlich, die Nutzungsbedingungen jedes Verlags einzuhalten. Lies sie, bevor du einen Verlag aktivierst, und aktiviere ihn nur, wenn sie automatische Metadaten-Abfragen erlauben.

Anthology hält die `robots.txt` jeder Website und deine Anzahl Anfragen pro Minute ein, liest nur Webseiten und JSON, speichert Seiten 30 Tage lang und pausiert, wenn eine Website sagt, dass sie überlastet ist. Es gibt sich als Anthology zu erkennen.

## Einen Verlag hinzufügen

Wähle **Verlag hinzufügen** und gib den Namen an, auf Wunsch das Land, die Website, die **Anfragen pro Minute** (6 ist ein rücksichtsvoller Wert) und den **Adapter**:

| Adapter | Für | Du richtest ein |
|---|---|---|
| **Strukturierte Daten** | Websites, die ihre Produkte mit schema.org-Daten beschreiben | die **Such-URL** |
| **HTML-Selektoren** | alle anderen Websites | die **Such-URL** und CSS-Selektoren für die Treffer und ihre Felder |

In der **Such-URL** steht `{query}` für den Suchbegriff. Öffne die Suche auf der Website des Verlags, suche etwas, kopiere die Adresse und ersetze dein Wort durch `{query}`.

<Screenshot name="publisher" alt="Ein Verlag mit seiner Konfiguration" />

Bei **HTML-Selektoren** wählt **Ein Treffer** jeden Eintrag der Trefferliste aus; die anderen Selektoren gelten innerhalb davon. **Titel** ist Pflicht. Ein Selektor liest den Text eines Elements; mit `@Attribut` liest er stattdessen ein Attribut. **Produktlink** liest von selbst die Adresse eines Links. Die Selektoren **Produktseite: …** ergänzen, was die Trefferliste nicht zeigt.

## Testen und aktivieren

1. Gib unter **Testsuche** den Titel eines Werks ein, das der Verlag verkauft, auf Wunsch auch eine Person, und wähle **Testsuche starten**. Sie liest höchstens drei Produktseiten und hält die Anfragen pro Minute ein, kann also eine Weile dauern. Spätestens nach zehn Minuten endet sie.
2. Prüfe die Treffer und ihre Felder. **Anfragen** zeigt die abgefragten Adressen und ob die `robots.txt` sie erlaubt hat.
3. Bestätige, dass die Nutzungsbedingungen automatische Metadaten-Abfragen erlauben, und wähle **Aktivieren**.

<Screenshot name="publisher-test" alt="Die Treffer einer Testsuche" />

Zum Aktivieren braucht es eine erfolgreiche Testsuche mit der gespeicherten Konfiguration. Änderst du die Website, den Adapter oder seine Konfiguration, wird der Verlag deaktiviert, bis du ihn erneut getestet hast; eine Website auf einem anderen Host braucht auch die Bestätigung erneut. **Deaktivieren** schaltet einen Verlag ab, ohne etwas zu verlieren.

Benennst du einen Verlag um, heißt er auch an seinen Ausgaben so. **Löschen** behält die Ausgaben der Werke mit dem Namen des Verlags und schließt seine offenen Vorschläge in der Prüfliste; erfasst du den Verlag erneut, übernimmt er die Ausgaben bei der nächsten Suche.

Ist der Adapter eines Verlags nicht mehr installiert, erscheint der Verlag als **Nicht verfügbar**.

## Verlagsprofile

Wer einen Verlag einmal eingerichtet hat, kann das Ergebnis als **Profil** weitergeben: eine kleine JSON-Datei mit Name, Land, Website, Adapter, dessen Konfiguration und den Anfragen pro Minute. Mit einem Profil brauchst du keine CSS-Selektoren zu kennen.

Wähle **Profil importieren** und dann eine **Profildatei**, oder gib die **Adresse des Profils** ein und wähle **Profil lesen**. Das Profil füllt das Formular eines neuen Verlags aus. Prüfe die Werte, vor allem die Website, denn dorthin sendet Anthology seine Anfragen; ändere, was du willst, und wähle **Speichern**. Ein Profil aktiviert nichts: Teste den Verlag und bestätige seine Nutzungsbedingungen wie oben beschrieben. Anthology sagt dir, wenn ein anderer Verlag dasselbe Profil oder denselben Namen schon verwendet.

<Screenshot name="publisher-import" alt="Das Formular eines neuen Verlags, aus einem Profil ausgefüllt" />

Eine Adresse muss `https` sein. Interne Hosts werden nur gelesen, wenn du sie in `ANTHOLOGY_PUBLISHERS_PRIVATE_HOSTS` freigibst, siehe [Konfiguration](./configuration); nur für sie wird auch `http` angenommen. Eine Adresse kann ein Zugriffstoken enthalten: Administratoren sehen sie beim Verlag, und sie wird nicht protokolliert.

### Neuere Versionen

Ein Verlag merkt sich sein Profil und dessen Version. Anthology sucht nie von selbst nach neueren Versionen. Wähle unter **Profil** **Nach neuerer Version suchen** (wenn das Profil von einer Adresse kam) oder **Neuere Datei öffnen**. Dann siehst du jeden Wert, den die neuere Version ändert, mit dem aktuellen und dem neuen, und wählst, welche du übernimmst. Ein Wert, den du auch selbst geändert hast, ist als **Konflikt** markiert und bleibt, wenn du nicht den neuen wählst.

<Screenshot name="publisher-update" alt="Die Änderungen einer neueren Version eines Profils" />

**Übernehmen** ändert alle gewählten Werte oder keinen. Eine Änderung der Website, des Adapters oder seiner Konfiguration deaktiviert den Verlag, bis eine neue Testsuche erfolgreich ist. Ein Wert, den du nicht übernimmst, gilt von da an als deine eigene Änderung. **Profil entfernen** lässt den Verlag, wie er ist; danach kann nicht mehr nach einer neueren Version gesucht werden.

### Das Profilformat

Ein Profil ist ein JSON-Dokument von höchstens 64 KB:

```json
{
  "format": 1,
  "id": "example-music",
  "version": 3,
  "name": "Example Music",
  "country": "CH",
  "website": "https://example.com/",
  "adapter_type": "html_selectors",
  "adapter_config": {
    "search_url": "https://example.com/search?q={query}",
    "item": ".product",
    "title": "h2",
    "arranger": ".arranger",
    "order_number": ".order-number",
    "link": "h2 a"
  },
  "rate_limit_per_min": 6
}
```

| Schlüssel | Inhalt |
|---|---|
| `format` | immer `1` |
| `id` | die Kennung: Kleinbuchstaben, Ziffern und `-`, höchstens 64 Zeichen |
| `version` | eine positive ganze Zahl; erhöhe sie bei jeder Änderung |
| `name`, `country`, `website` | wie im Formular; `country` ist freiwillig |
| `adapter_type` | `structured_data`, `html_selectors` oder der Adapter eines Plugins |
| `adapter_config` | die Einstellungen des Adapters: `search_url`, bei HTML-Selektoren `item`, `title`, `composer`, `arranger`, `original`, `instrumentation`, `grade`, `duration`, `order_number`, `ismn`, `iswc`, `link` und `detail_…` für die Produktseite; bei strukturierten Daten wahlweise `result_link` |
| `rate_limit_per_min` | 1 bis 60, ohne Angabe 6 |

Andere Schlüssel werden abgelehnt.

## Plugins

Ein Verlag, dessen Website eine eigene Logik braucht, kann als **Plugin** kommen, ein Paket mit eigenem Adapter. Ein Plugin läuft im Server mit allen seinen Rechten, deshalb installiert es nur der Betreiber, auf dem Server und nicht in Anthology: siehe [Publisher plugins in der Installationsanleitung](https://github.com/anthology-music/anthology/blob/main/docs/install.md#publisher-plugins) (englisch). Gibt es Plugins, listet **Einstellungen › Verlage** sie mit Version, Lizenz und Status auf und sagt, warum eines nicht geladen werden konnte. Ein Verlag, dessen Plugin entfernt wurde, erscheint als **Nicht verfügbar**.

## Wenn eine Testsuche fehlschlägt

| Meldung | Was du tun kannst |
|---|---|
| `robots.txt` verbietet die Adresse | Der Verlag will nicht, dass diese Seite gelesen wird; mit dieser Suche lässt er sich nicht nutzen. |
| Der Host hat eine interne Adresse | Für einen Katalog in deinem eigenen Netz trägst du seinen Host in `ANTHOLOGY_PUBLISHERS_PRIVATE_HOSTS` ein, siehe [Konfiguration](./configuration). |
| Die Adresse gehört nicht zur Website | Such-URL und Produktlinks müssen auf demselben Host liegen wie die Website. |
| Nichts gefunden | Versuche einen anderen Titel oder prüfe die Selektoren. |

Ein Server, der das Internet nur über einen Proxy erreicht, kann keine Verlage abfragen.
