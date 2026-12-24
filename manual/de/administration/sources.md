# Quelldienste

Quelldienste sind optionale, eigenständige Container, die Musik aus anderen Quellen anbieten – etwa von Streamingdiensten oder Online-Shops. Sie leben in eigenen Repositories (Organisation `anthology-sources`) unter eigenen Lizenzen; Anthology spricht mit ihnen über eine dokumentierte Schnittstelle (siehe [API für Quellen](/de/source-api/)).

## Einen Quelldienst hinzufügen

1. Nimm den Container des Dienstes in den Pod auf, mit dem Import-Volume unter `/data/imports`.
2. Trage seine URL in `ANTHOLOGY_SOURCE_SERVICES` ein (durch Kommas getrennt, z. B. `http://localhost:8420`).
3. Starte den Server neu. Er prüft jeden Dienst jede Minute; **Streaming › Quellenstatus** zeigt, ob er verfügbar ist und warum nicht.

Braucht ein Dienst eine Anmeldung, tragen Administratoren sie unter **Einstellungen › Quellen** ein. Die Werte werden verschlüsselt gespeichert und nie wieder angezeigt.

Bei manchen Diensten bestätigst du die Anmeldung stattdessen auf der Seite des Anbieters:

1. Wähle unter **Einstellungen › Quellen** **Anmelden**.
2. Öffne den Link, gib den Code ein, falls einer angezeigt wird, und bestätige.
3. Kurz darauf zeigen die Einstellungen **Angemeldet**, und die Quelle ist für alle verfügbar. Ist der Link abgelaufen, wähle **Erneut anmelden**.

Der Dienst merkt sich diese Anmeldung selbst, in seinem eigenen Volume; ohne dieses Volume musst du sie nach jedem Neustart erneut bestätigen.

Solange eine Anmeldung läuft, zieht **Abbrechen** den Link zurück. Meldet der Dienst kurz nach deiner Bestätigung noch immer keine Anmeldung, wähle **Erneut anmelden**.

**Abmelden** löscht die gespeicherten Werte und beendet die Sitzung im Dienst. Solange der Dienst das Abmelden nicht bestätigt hat, sagen die Einstellungen das, das Abmelden wird wiederholt, die Quelle bleibt nicht verfügbar, und eine neue Anmeldung ist erst möglich, wenn die alte Sitzung beendet ist. Das passiert, wenn der Dienst nicht antwortet oder seine gespeicherte Sitzung nicht löschen kann; prüfe im zweiten Fall, ob das State-Volume des Dienstes beschreibbar ist. Manche Dienste bieten kein Abmelden: Dann sagen die Einstellungen, dass ihre Sitzung möglicherweise noch besteht.

Solange eine Quelle abgemeldet ist, warten ihre unfertigen Bestellungen und laufen nach der nächsten Anmeldung von selbst weiter.

## Quellen nutzen

Redaktion und Administratoren durchsuchen auf der Seite **Streaming** eine Quelle oder fügen einen Link ein. Anthology zeigt bei jedem Titel, ob du ihn schon hast und in welcher Qualität. Eine Bestellung lädt die Titel im Hintergrund und importiert sie; der Import bestätigt sich selbst, und sein Ergebnis wird pro Titel angezeigt.

<Screenshot name="source-search" alt="Ein bei einem Quelldienst gefundenes Album mit seinen Titeln" />

::: tip Deine Verantwortung
Downloads von kommerziellen Diensten unterliegen deren Bedingungen. Die Nutzung von Quelldiensten liegt bei dir.
:::
