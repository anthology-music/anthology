# Werke

Ein **Werk** ist ein Musikstück unabhängig von jeder Aufnahme: ein Lied, ein Arrangement davon für Blasmusik oder ein Medley aus mehreren Liedern. **Werke** in der Hauptnavigation listet sie, oben mit der Zahl der Werke jeder Art.

<Screenshot name="works" alt="Die Werkliste mit ihren Arten" />

## Arten von Werken

| Art | Beispiel |
|---|---|
| Original | ein Lied oder Stück, wie es geschrieben wurde |
| Arrangement | das Lied, für Blasmusik arrangiert |
| Medley | mehrere Originale in einem Stück, in ihrer Reihenfolge |
| Bearbeitung | eine andere Fassung, z. B. mit neuem Text |

Jedes Werk hat seine **Mitwirkenden** – Komposition, Text und Arrangement – und kann eine Besetzung, einen Grad, eine Dauer und eine ISWC haben.

## Die Werkseite

<Screenshot name="work" alt="Ein Medley mit seinen Originalen und Aufnahmen" />

- **Enthaltene Originale** listet, was ein Medley oder Arrangement enthält, in der Reihenfolge, und wie viele davon in der Bibliothek sind. Ein Original in der Bibliothek hat eine Wiedergabetaste; **Originale abspielen** spielt alle. Ein fehlendes Original hat **Aufnehmen**: Es öffnet Streaming mit vorausgefüllter Quellsuche, und du entscheidest, was du bestellst.
- **Aufnahmen dieses Werks** listet die Titel des Werks – von Alben oder die eigenen Konzert- und Probeaufnahmen deiner Musik.
- **Enthalten in** listet die Medleys und Arrangements, in denen ein Werk vorkommt.
- Das Herz markiert das Werk als Favorit; **In diesem Werk suchen** durchsucht seine Aufnahmen.

### Ausgaben der Verlage

Wurde ein Produkt aus einem Verlagskatalog als dieses Werk übernommen oder durch seine ISWC oder ISMN bestätigt, listet die Seite es unter **Ausgaben**: Verlag, Titel, Bestellnummer, ISMN, Besetzung, Schwierigkeitsgrad, Dauer, der Link zur Produktseite des Verlags und wann die Seite gelesen wurde (bei einer Katalogdatei: wann sie importiert wurde; ein Link nur, wenn die Datei einen nennt). Ohne Ausgabe wird der Abschnitt nicht gezeigt.

<Screenshot name="work-editions" alt="Ein Werk mit einer Ausgabe und der Verlagssuche" />

Redaktion und Administratoren lösen eine falsche Ausgabe mit dem Lösen-Symbol, und **Rückgängig** holt sie zurück, solange du auf der Seite bist. Eine gelöste Ausgabe wird nicht erneut verknüpft oder vorgeschlagen.

### Verlage durchsuchen

Redaktion und Administratoren finden auf der Werkseite die **Verlagssuche**, sobald mindestens ein Verlag aktiv ist. **Verlage durchsuchen** sucht das Werk bei allen, im Hintergrund und im Tempo jedes Verlags, und zeigt je Verlag das letzte Ergebnis: Treffer, nichts gefunden oder warum es fehlschlug. Gefundenes wartet in der [Prüfliste](./review), außer eine ISWC oder ISMN bestätigt es.

Arrangements, Medleys, Bearbeitungen und Werke mit Arrangeur werden außerdem einmal am Tag von selbst gesucht.

Ein Wert eines Verlags füllt nur ein leeres Feld, das niemand geleert hat. Deine eigenen Werte bleiben.

Das Menü **⋮** eines Titels und der Player zeigen die Werke der laufenden Aufnahme.

## Werke aus MusicBrainz

Erkennt Anthology eine Aufnahme mit MusicBrainz, holt es auch die Werke der Aufnahme mit Komponisten und ISWC und verknüpft sie – im Hintergrund, ohne dein Zutun. Das geschieht einmal für die bestehende Bibliothek und danach monatlich erneut. Eine Medley-Aufnahme wird mit jedem enthaltenen Werk verknüpft.

Deine Änderungen haben Vorrang: Ein berichtigter Titel bleibt, und eine Verknüpfung oder Person, die du entfernst, kommt nicht wieder.

## Werke bearbeiten

Redaktion und Administratoren legen Werke mit **Neues Werk** an und ändern sie mit **Werk bearbeiten**.

<Screenshot name="work-editor" alt="Der Dialog zum Bearbeiten eines Werks und seiner Mitwirkenden" />

- **Mitwirkende:** Wähle eine bestehende Person oder tippe einen neuen Namen, um sie anzulegen.
- **Originale:** **Original hinzufügen** findet ein Werk über die Suche; die Pfeile ändern die Reihenfolge.
- **Aufnahmen:** **Aufnahme verknüpfen** findet einen Titel über die Suche; das Verknüpfungssymbol löst ihn wieder.
- **Werk löschen** entfernt das Werk mit seinen Mitwirkenden und Verknüpfungen; die Aufnahmen bleiben in der Bibliothek.

Ein Werk kann sich nicht selbst enthalten, weder direkt noch über ein anderes Medley; Anthology lehnt eine solche Änderung ab.

## Personen

**Personen** listet die Komponisten, Texter und Arrangeure; die Seite einer Person zeigt ihre Werke nach Rolle. Die Redaktion kann eine Person umbenennen und zwei Schreibweisen derselben Person **zusammenführen** („J. de Haan“ und „Jacob de Haan“). Personen, die MusicBrainz als verschiedene Künstler kennt, werden nicht zusammengeführt.

## Werke suchen

Werke erscheinen in der Suche als eigene Gruppe. Filter für Werke:

| Filter | Beispiel | Findet |
|---|---|---|
| `work:` | `work:"Nordlicht-Medley"` | das Werk und die Titel seiner Aufnahmen |
| `arranger:` | `arranger:"de Haan"` | Werke nach Arrangeur |
| `grade:` | `grade:3` | Werke nach Grad |
| `publisher:` | `publisher:Nordverlag` | Werke mit einer Ausgabe dieses Verlags |
| `composer:` | `composer:Nord` | Titel und Werke nach Komponist |
