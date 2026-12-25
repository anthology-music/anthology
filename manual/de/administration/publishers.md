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

## Wenn eine Testsuche fehlschlägt

| Meldung | Was du tun kannst |
|---|---|
| `robots.txt` verbietet die Adresse | Der Verlag will nicht, dass diese Seite gelesen wird; mit dieser Suche lässt er sich nicht nutzen. |
| Der Host hat eine interne Adresse | Für einen Katalog in deinem eigenen Netz trägst du seinen Host in `ANTHOLOGY_PUBLISHERS_PRIVATE_HOSTS` ein, siehe [Konfiguration](./configuration). |
| Die Adresse gehört nicht zur Website | Such-URL und Produktlinks müssen auf demselben Host liegen wie die Website. |
| Nichts gefunden | Versuche einen anderen Titel oder prüfe die Selektoren. |

Ein Server, der das Internet nur über einen Proxy erreicht, kann keine Verlage abfragen.
