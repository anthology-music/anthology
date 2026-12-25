# Verlage

Arrangements und Medleys für Blasmusik stehen oft nur in den Katalogen ihrer Verlage. Erfasse einen Verlag, damit Anthology Angaben wie Arrangeur, Besetzung, Schwierigkeitsgrad, Dauer und Bestellnummer von seiner Website oder aus einer [Liste, die du importierst](#verlage-mit-katalogdatei), lesen kann. Verlage verwalten nur Administratoren, unter **Einstellungen › Verlage**.

Aktive Verlage werden nach den Werken deiner Bibliothek durchsucht: einmal am Tag nach Arrangements, Medleys, Bearbeitungen und Werken mit Arrangeur (höchstens 200 Werke je Verlag und Tag, jedes nach 90 Tagen erneut; eine Katalogdatei hat keine Obergrenze), und nach einem Werk, wenn jemand aus Redaktion oder Administration auf [seiner Seite](../guide/works#verlage-durchsuchen) **Verlage durchsuchen** startet.

## Deine Verantwortung

Du bist als Betreiber dafür verantwortlich, die Nutzungsbedingungen jedes Verlags einzuhalten. Lies sie, bevor du einen Verlag aktivierst, und aktiviere ihn nur, wenn sie automatische Metadaten-Abfragen erlauben.

Anthology hält die `robots.txt` jeder Website und deine Anzahl Anfragen pro Minute ein, liest nur Webseiten und JSON, speichert Seiten 30 Tage lang und pausiert, wenn eine Website sagt, dass sie überlastet ist. Es gibt sich als Anthology zu erkennen.

## Einen Verlag hinzufügen

Wähle **Verlag hinzufügen** und gib den Namen an, auf Wunsch das Land, die Website, die **Anfragen pro Minute** (6 ist ein rücksichtsvoller Wert) und den **Adapter**:

| Adapter | Für | Du richtest ein |
|---|---|---|
| **Strukturierte Daten** | Websites, die ihre Produkte mit schema.org-Daten beschreiben | die **Such-URL** |
| **HTML-Selektoren** | alle anderen Websites | die **Such-URL** und CSS-Selektoren für die Treffer und ihre Felder |
| **Sprachmodell** | Websites ohne brauchbare strukturierte Daten, wenn der Betreiber ein [Sprachmodell](#websites-die-ein-sprachmodell-liest) konfiguriert hat | die **Such-URL**, wahlweise einen Selektor für die Links der Treffer |
| **Katalogdatei** | eine Liste in einer Datei, ohne etwas abzufragen | siehe [unten](#verlage-mit-katalogdatei) |

In der **Such-URL** steht `{query}` für den Suchbegriff. Öffne die Suche auf der Website des Verlags, suche etwas, kopiere die Adresse und ersetze dein Wort durch `{query}`.

<Screenshot name="publisher" alt="Ein Verlag mit seiner Konfiguration" />

Bei **HTML-Selektoren** wählt **Ein Treffer** jeden Eintrag der Trefferliste aus; die anderen Selektoren gelten innerhalb davon. **Titel** ist Pflicht. Ein Selektor liest den Text eines Elements; mit `@Attribut` liest er stattdessen ein Attribut. **Produktlink** liest von selbst die Adresse eines Links. Die Selektoren **Produktseite: …** ergänzen, was die Trefferliste nicht zeigt.

## Websites, die ein Sprachmodell liest

Viele Websites zeigen die Angaben nur als Text auf der Seite. Hat der Betreiber [ein Sprachmodell konfiguriert](./configuration#sprachmodell), wird der Adapter **Sprachmodell** angeboten, und das Formular sagt **Gelesen von … auf …** mit dem Namen des Modells und seinem Host. Du gibst nur die **Such-URL** ein, keine Selektoren für die Felder.

Anthology liest zuerst, was die Website in strukturierten Daten sagt. Das Modell fragt es nur nach dem, was dort fehlt: nach der Trefferliste und nach den Produktseiten, deren Titel zum gesuchten passt. Jeder Wert, den das Modell meldet, muss in einer Textstelle der Seite stehen; andere werden verworfen. Das Modell kann trotzdem Felder verwechseln, etwa den Komponisten als Arrangeur nennen. Deshalb wird, was es gelesen hat, immer nur ein Vorschlag in der [Prüfliste](../guide/review#verlagsausgaben), mit den Textstellen daneben, auch wenn ISWC oder ISMN übereinstimmen. So gelesene Testtreffer sind als **Vom Sprachmodell gelesen** markiert.

<Screenshot name="publisher-model" alt="Die Testsuche eines Verlags, den ein Sprachmodell liest" />

### Was gesendet wird

Das Modell bekommt feste Anweisungen und den Text der Seite des Verlags: den sichtbaren Text samt Titel, ohne Menüs, Skripte und Formulare, mit den Links auf dieselbe Website als Nummern. Sonst wird nichts gesendet: nicht die Adresse, nicht der Titel oder die Person, die du suchst, nichts aus deiner Bibliothek. Eine Seite mit Treffern wiederholt allerdings meistens den Suchbegriff, deshalb steht er oft im Text. Bei einem gehosteten Modell geht dieser Text an den Anbieter; lies in seinen Bedingungen, was er damit macht. Beim Aktivieren werden Modell und Host genannt, und du bestätigst, dass die Nutzungsbedingungen des Verlags es erlauben, seinen Text an sie zu geben.

### Vorbehaltene Seiten

Ein Verlag kann seine Seiten mit dem TDM Reservation Protocol gegen Text- und Data-Mining vorbehalten: in der Kopfzeile seiner Antworten, in der Seite oder in `/.well-known/tdmrep.json`. Anthology gibt eine solche Seite nie an das Modell, und keine Seite des Verlags, solange es diese Datei gibt, sie sich aber nicht lesen lässt. Strukturierte Daten werden weiterhin gelesen.

### Kosten und das Tageslimit

Ein gehosteter Anbieter verlangt meistens Geld für den gelesenen und geschriebenen Text, und dein eigenes Modell braucht Rechenzeit auf deinem Computer. Eine Suche fragt das Modell höchstens sechsmal, meistens zweimal. Derselbe Seitentext wird nur einmal gefragt: Anthology behält die Antwort. Der Betreiber begrenzt die Anfragen pro Tag (Vorgabe 300, [Konfiguration](./configuration#sprachmodell)). Die tägliche automatische Suche verbraucht höchstens vier Fünftel davon, damit von Menschen gestartete Suchen noch gehen. Ist das Limit erreicht, sagt eine Suche das, und die Werke der automatischen Suche werden an einem anderen Tag gesucht.

Ein Modell braucht je Seite unter Umständen Minuten, deshalb können eine Suche und eine Testsuche viel länger dauern als mit den anderen Adaptern. Beide enden nach zehn Minuten, zuzüglich höchstens der Anfrage, die dann gerade läuft.

### Wenn sich das Modell ändert

Konfiguriert der Betreiber einen anderen **Host**, etwa einen Anbieter statt eines Modells zu Hause, werden alle Verlage mit diesem Adapter deaktiviert: Starte eine neue Testsuche und bestätige die Nutzungsbedingungen erneut, die dann den neuen Host nennen. Ein anderes Modell auf demselben Host ändert nichts. Ohne konfiguriertes Modell zeigt ein solcher Verlag **Kein Sprachmodell konfiguriert** und wird nicht durchsucht.

## Testen und aktivieren

1. Gib unter **Testsuche** den Titel eines Werks ein, das der Verlag verkauft (mit dem Adapter **Sprachmodell** werden nur Treffer mit ähnlichem Titel gelesen), auf Wunsch auch eine Person, und wähle **Testsuche starten**. Sie liest höchstens drei Produktseiten und hält die Anfragen pro Minute ein, kann also eine Weile dauern. Spätestens nach zehn Minuten endet sie.
2. Prüfe die Treffer und ihre Felder. **Anfragen** zeigt die abgefragten Adressen und ob die `robots.txt` sie erlaubt hat.
3. Bestätige, dass die Nutzungsbedingungen automatische Metadaten-Abfragen erlauben, und wähle **Aktivieren**.

<Screenshot name="publisher-test" alt="Die Treffer einer Testsuche" />

Zum Aktivieren braucht es eine erfolgreiche Testsuche mit der gespeicherten Konfiguration. Änderst du die Website, den Adapter oder seine Konfiguration, wird der Verlag deaktiviert, bis du ihn erneut getestet hast; eine Website auf einem anderen Host braucht auch die Bestätigung erneut. **Deaktivieren** schaltet einen Verlag ab, ohne etwas zu verlieren.

Benennst du einen Verlag um, heißt er auch an seinen Ausgaben so. **Löschen** behält die Ausgaben der Werke mit dem Namen des Verlags und schließt seine offenen Vorschläge in der Prüfliste; erfasst du den Verlag erneut, übernimmt er die Ausgaben bei der nächsten Suche.

Ist der Adapter eines Verlags nicht mehr installiert, erscheint der Verlag als **Nicht verfügbar**.

## Verlage mit Katalogdatei

Nicht jeder Verlag hat eine Website, die sich abfragen lässt, und vielleicht führt dein Verein eine eigene Liste der Noten im Schrank. Wähle für beides den Adapter **Katalogdatei**: Die Produkte kommen aus einer CSV- oder Excel-Datei (`.xlsx`), die du importierst. Ein solcher Verlag braucht keine Website und keine Bestätigung der Nutzungsbedingungen, und Anthology kontaktiert ihn nie, auch wenn du eine Website angibst.

1. Wähle **Verlag hinzufügen**, gib den Namen an, wähle den Adapter **Katalogdatei** und **Speichern**.
2. Wähle unter **Katalog** **Datei importieren**.
3. Prüfe die **Kopfzeile** und welche Spalte zu welchem Feld gehört. Anthology schlägt beides anhand der Überschriften vor und zeigt die ersten Zeilen. Wähle zuerst das **Tabellenblatt**, wenn die Datei mehrere hat. Nur der **Titel** ist Pflicht. Wird keine Kopfzeile erkannt, wähle sie selbst (eine der ersten 20 Zeilen); hat die Datei keine, ergänze eine und lade sie erneut hoch.
4. Wähle **Importieren**. Der Import läuft im Hintergrund. Danach zeigt der Abschnitt die Datei, die Anzahl Produkte, das Datum und welche Zeilen warum nicht übernommen wurden.
5. Starte eine **Testsuche** und wähle **Aktivieren**. Die Werke deiner Bibliothek werden sofort in der Datei gesucht, danach nach jedem Import und einmal am Tag, ohne Obergrenze je Tag.

<Screenshot name="publisher-catalogue-import" alt="Die ersten Zeilen einer Datei und die den Feldern zugeordneten Spalten" />

<Screenshot name="publisher-catalogue" alt="Der Katalog eines Verlags mit Datei" />

### Was die Datei enthalten darf

Ein Produkt je Zeile. Anthology kennt die Spalten Titel, Komponist, Arrangeur, Originaltitel, Besetzung, Schwierigkeitsgrad, Dauer, Bestellnummer, ISMN, ISWC und Produktlink, mit deutschen oder englischen Überschriften. Mehrere Komponisten oder Arrangeure in einer Zelle trennst du mit `;`, `/`, `&` oder einem Zeilenumbruch, nicht mit einem Komma. Ein Produktlink wird nur angezeigt, wenn er zur Website des Verlags führt. Eine Zeile ohne Titel wird ausgelassen, ebenso eine, die Bestellnummer, ISMN, Titel und Personen einer anderen wiederholt.

CSV-Dateien können `;`, `,` oder einen Tabulator als Trennzeichen verwenden, in UTF-8, UTF-16 oder Windows-1252. Formeln in Excel-Dateien werden nicht berechnet; gelesen wird der gespeicherte Wert. Eine Datei darf höchstens 20 MB (entpackt 200 MB), 100.000 Zeilen und 100 Spalten haben. PDF-Dateien und das alte Format `.xls` lassen sich nicht importieren.

### Eine neuere Datei

Eine neue Datei ersetzt den Katalog als Ganzes. Bis der Import fertig ist, wird der bisherige durchsucht; schlägt er fehl oder wird er abgebrochen, bleibt der bisherige. Anthology merkt sich deine Spaltenzuordnung. Ordnest du anders zu, ist der Verlag inaktiv, bis eine neue Testsuche erfolgreich ist.

Nach einem Import werden offene und zurückgestellte Vorschläge des Verlags geschlossen und die Werke erneut gesucht, damit Vorschläge und Ausgaben die Werte der neuen Datei zeigen. Was du abgelehnt hast, bleibt abgelehnt, und Ausgaben bleiben, auch wenn die Datei sie nicht mehr enthält. Mit den Vorschlägen geschieht dasselbe, wenn du die Website eines solchen Verlags änderst, denn sie enthalten einen Link.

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
| Kein Treffer passt zum gesuchten Titel | Sprachmodell: Suche nach einem Titel, den der Verlag führt. |
| Das Sprachmodell antwortet nicht | Prüfe, ob der Modellserver läuft und von Anthology aus erreichbar ist; ein langsames Modell braucht vielleicht ein längeres [Zeitlimit](./configuration#sprachmodell). |
| Das Sprachmodell lehnt die Anfrage ab | Prüfe Schlüssel, Modellname und Adresse. |
| Das Sprachmodell hat nicht den ganzen Text gesehen oder ist den Anweisungen nicht gefolgt | Meist ist die Kontextlänge des Modellservers zu klein, siehe [Ollama](./configuration#selbst-betrieben-mit-ollama). Sonst eignet sich das Modell nicht. |
| Die Antwort des Sprachmodells war nicht verwendbar | Versuche es erneut; bleibt es dabei, versuche ein anderes Modell. |
| Die Anfragen für heute sind aufgebraucht | Warte bis morgen oder erhöhe das Tageslimit. |
| Der Verlag behält sich Text- und Data-Mining vor | Die Seite wird nicht an das Modell gegeben. |

Ein Server, der das Internet nur über einen Proxy erreicht, kann keine Verlage abfragen.
