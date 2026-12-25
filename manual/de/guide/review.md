# Prüfliste und Konflikte

Anthology entscheidet nur selbst, wenn es sicher ist. Alles andere wartet in der **Prüfliste** oder unter den **Konflikten** auf die Redaktion oder einen Administrator. Erst die Entscheidung ändert die Bibliothek.

## Prüfliste

<Screenshot name="review" alt="Die Prüfliste mit einem offenen Eintrag" />

Die Prüfliste sammelt unsichere Ergebnisse:

| Art | Frage | Antworten |
|---|---|---|
| Gleiche Aufnahme? | sind zwei Aufnahmen dieselbe? | zusammenführen oder getrennt lassen |
| MusicBrainz-Vorschlag | passt eine MusicBrainz-Aufnahme? | ID übernehmen oder ablehnen |
| Abweichender Titel | gehört eine importierte Datei trotz ihres Titels zu einer Aufnahme? | gleiche Aufnahme oder eigene Aufnahme |
| Unklarer Qualitätsvergleich | soll eine neue Datei das Original ersetzen? | als Original übernehmen oder Original behalten |
| Qualitätsbefund | ist eine Datei echt oder hochgerechnet? (mit Spektrogramm) | echt oder hochgerechnet |
| Verlagsausgabe | ist dieses Produkt aus einem Verlagskatalog dieses Werk? | übernehmen oder ablehnen |

Jeder Eintrag zeigt die Belege: Titel, Dauer, Formate, Fingerabdrücke. **Zurückstellen** legt einen Eintrag beiseite. Filtere die Liste nach Status, Art, Herkunft und Sicherheit und entscheide viele Einträge auf einmal mit **Alle annehmen** oder **Alle ablehnen**. Abgelehnte Vorschläge kommen nicht wieder.

### Verlagsausgaben

<Screenshot name="review-edition" alt="Ein Vorschlag eines Verlags mit dem, was das Übernehmen ändert" />

Der Eintrag eines Verlags zeigt, was **Übernehmen** ändert, neben dem, was das Werk jetzt hat: die Ausgabe, leere Felder, fehlende Personen und das auf der Seite genannte Original. Er sagt, ob jede Person und das Original schon vorhanden sind oder angelegt würden, und warum eine neue Person angelegt wird, wenn mehrere gleich heißen. Darunter stehen die Texte von der Seite oder aus der Zeile einer Katalogdatei und der Link zur Seite, falls es einen gibt. Übernommen wird alles oder nichts; einzelne Werte korrigierst du danach auf der Werkseite.

Ein Eintrag mit der Markierung **Vom Sprachmodell gelesen** stammt von einem Verlag, dessen Seiten ein [Sprachmodell](/de/administration/publishers#websites-die-ein-sprachmodell-liest) liest. Vergleiche jeden Wert mit der angezeigten Textstelle, denn das Modell kann Felder verwechseln. Filtere nach der Herkunft **Sprachmodell**, um diese Einträge zu sehen.

**Ablehnen** gilt für dieses Produkt und dieses Werk: Es kommt nicht wieder, andere Produkte werden weiter vorgeschlagen. Wurde das Produkt durch ISWC oder ISMN bestätigt und ist schon eine Ausgabe, bleibt die Ausgabe beim Ablehnen erhalten, nur die Ergänzungen entfallen.

**Alle von** mit dem Namen des Verlags zeigt nur dessen Vorschläge, damit du sie gemeinsam entscheiden kannst.

## Konflikte

<Screenshot name="conflicts" alt="Die Konfliktliste" />

Ein Konflikt entsteht, wenn eine automatische Quelle – etwa eine Aktualisierung von MusicBrainz – einen neuen Wert für ein Feld vorschlägt, das eine Person oder ein Import gesetzt hat. Gruppiere die Konflikte nach Album, Künstler, Feld oder Quelle und **übernimm** den Vorschlag oder **behalte** den aktuellen Wert, einzeln oder für eine ganze Gruppe.
