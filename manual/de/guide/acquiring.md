# Musik aufnehmen

**Streaming** ist der Ort, um neue Musik in die Bibliothek zu holen. Alles, was du hier startest, läuft auf dem Server: Du kannst die App schliessen, und der Fortschritt erscheint live unter **Aufträge**.

## Einen Ordner importieren

Administratoren importieren Ordner vom Server mit **Ordner importieren**. Wähle den Ordner und den Speichermodus, prüfe den Bericht und bestätige. Siehe [Eine Sammlung importieren](/de/administration/import).

<Screenshot name="import-dialog" alt="Der Dialog zur Wahl eines Ordners für den Import" />

## Bei einer Quelle bestellen

Betreibt deine Installation Quelldienste, können Redaktion und Administratoren sie durchsuchen oder einen Link in **Suche oder Link** einfügen.

<Screenshot name="source-search" alt="Ein bei einem Quelldienst gefundenes Album mit seinen Titeln" />

1. **Suche** nach einem Künstler, Album oder Titel, oder **Link öffnen**. Wähle eine Quelle oder durchsuche alle.
2. **Titel anzeigen** eines Ergebnisses. Jeder Titel sagt, ob er **Neu**, **Schon vorhanden** oder ein **Besseres Angebot** als deine Kopie ist.
3. Wähle die Titel, die **Qualität** und **Auftrag senden**.

Die Bestellung lädt die Titel und importiert sie selbst. **Aufträge** zeigt bei jedem Titel den Zustand – wartet, lädt, wartet (mit Grund: Ratenbegrenzung oder fehlende Anmeldung), fertig – und das Ergebnis: neu, ersetzt, schon vorhanden, nicht besser als vorhanden oder Prüfung nötig.

Ist die Quelle einer Bestellung abgemeldet, wartet die Bestellung und läuft von selbst weiter, sobald ein Administrator sich wieder angemeldet hat; andere Bestellungen hält sie nicht auf. Brichst du eine Bestellung unter **Aufträge** ab, wird sie als **Abgebrochen** angezeigt. Die schon geladenen Titel werden trotzdem importiert – die Bestellung heisst dann **Abgebrochen, geladene Titel importiert** – und unvollständige Dateien gelöscht. Ist die Quelle gerade nicht erreichbar, wird das abgeschlossen, sobald sie antwortet.

**Quellenstatus** zeigt, welche Quellen verfügbar sind und warum eine es nicht ist.
