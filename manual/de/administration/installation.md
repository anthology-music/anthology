# Installation

Anthology läuft als ein Pod aus Containern. Jeder Teil ist ein OCI-Image und funktioniert mit **Podman** wie mit **Docker**:

| Container | Lizenz | Nötig |
|---|---|---|
| `anthology-server` – API und Web-App, der einzige veröffentlichte Port (8400) | MIT | ja |
| `anthology-tagger` – liest und schreibt Tags | GPL-2.0-or-later | ja |
| `postgres` – die Datenbank | PostgreSQL | ja |
| Quelldienste (eigene Repositories) | eigene | optional |

Die Images liegen auf ghcr.io für `linux/amd64` und `linux/arm64`: `ghcr.io/anthology-music/anthology-server` und `ghcr.io/anthology-music/anthology-tagger`, getaggt mit der Version (`0.1.0`, `0.1`) und `latest`.

## Voraussetzungen

- Ein Linux-Host mit **Podman 5** oder neuer (empfohlen, rootless mit systemd) oder **Docker** mit Compose.
- 2 GB Arbeitsspeicher für eine kleine Bibliothek; PostgreSQL und die Bibliothek wachsen mit deiner Sammlung.
- Speicherplatz für deine Musik: Verlustfreie Originale von 500 000 Titeln brauchen etwa 12 bis 18 TB.

## Installationspakete

Jedes [Release](https://github.com/anthology-music/anthology/releases) bietet zwei Pakete, deren Images auf dieses Release festgelegt sind. Entpacke eines und folge seiner `README.md`:

- `anthology-<version>-compose.tar.gz` – für Docker Compose oder Podman Compose;
- `anthology-<version>-quadlet.tar.gz` – für Podman Quadlet.

## Podman mit Quadlet (empfohlen)

Quadlet macht aus den Unit-Dateien systemd-Dienste: Der Pod startet mit deiner Benutzersitzung und startet neu, wenn etwas ausfällt.

```sh
mkdir -p ~/.config/containers/systemd
cp *.pod *.container *.volume ~/.config/containers/systemd/
openssl rand -base64 32 | podman secret create anthology-db-password -
systemctl --user daemon-reload
systemctl --user start anthology-pod
```

Damit der Pod ohne offene Anmeldung weiterläuft: `loginctl enable-linger $USER`.

## Docker oder Podman mit Compose

```sh
mkdir -p secrets && chmod 700 secrets && openssl rand -base64 32 > secrets/db_password
docker compose up -d        # oder: podman compose up -d
```

Der Ordner `secrets` ist privat (`chmod 700`). Die Datei selbst bleibt lesbar: Server und PostgreSQL lesen sie in ihren Containern als Benutzer ohne Root-Rechte, deshalb starten sie nach `chmod 600` auf der Datei nicht.

## Installation prüfen

Öffne `http://<host>:8400`. Eine neue Installation öffnet die Einrichtung, in der du das erste Konto anlegst – siehe [Erste Schritte](./first-steps). Der Server meldet seinen Zustand unter `/api/v1/health` und `/api/v1/ready`.

## Die Apps für deine Benutzer

Angemeldete Benutzer bekommen die [Desktop-App](/de/guide/desktop-app) und die [Android-App](/de/guide/android-app) unter **Einstellungen › Apps** von deinem Server, in seiner eigenen Version. Das geht nur mit veröffentlichten Versionen: Images mit dem Tag `edge` bieten keine Pakete an.

Standardmäßig lädt der Server ein Paket aus dem Release des Projekts auf GitHub, sobald zum ersten Mal jemand danach fragt, und behält es im Cache-Volume. Die Anfrage verrät die angefragte Version und sonst nichts. Ein Proxy wird aus `HTTPS_PROXY` übernommen. `ANTHOLOGY_APPS_DOWNLOAD=false` schaltet das ab.

Für einen Server ohne Internetzugang oder mit abgeschaltetem Herunterladen stellst du die Dateien selbst bereit:

1. Lege auf dem Host einen Ordner an.
2. Lade aus dem [Release](https://github.com/anthology-music/anthology/releases) genau der Version deines Servers `packages.json`, `packages.json.sig` und die Pakete, die du anbieten willst, hinein. Behalte die Dateinamen.
3. Mache die Dateien lesbar (`chmod -R a+rX apps`), binde den Ordner schreibgeschützt unter `/data/apps` ein (`ANTHOLOGY_APPS_DIR`) und starte den Server neu:

```
# Quadlet, in anthology-server.container
Volume=%h/anthology/apps:/data/apps:ro,z

# Compose, unter den volumes von anthology-server
- ./apps:/data/apps:ro,z
```

In diesem Ordner schreibt und löscht der Server nie. Ersetze die Dateien nach einem Update des Servers durch die der neuen Version.

## Versionen

Solange Anthology unter 1.0 ist, ist jedes Release eine Vorabversion, und `latest` folgt ihr. Um bei einer Version zu bleiben, nimm ihren Tag (`:0.1.0`) oder ein Installationspaket. Einstellungen › Über Anthology zeigt die laufende Version.
