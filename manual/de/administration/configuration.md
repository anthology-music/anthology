# Konfiguration

Der Server wird mit Umgebungsvariablen eingerichtet, die mit `ANTHOLOGY_` beginnen. In den Quadlet-Dateien sind es `Environment=`-Zeilen von `anthology-server.container`, in Compose stehen sie unter `environment:` von `anthology-server`.

## Wichtige Einstellungen

| Variable | Vorgabe | Bedeutung |
|---|---|---|
| `ANTHOLOGY_DATABASE_URL` | vom Pod gesetzt | PostgreSQL-Verbindung; das Passwort kommt aus `ANTHOLOGY_DATABASE_PASSWORD_FILE` |
| `ANTHOLOGY_TIME_ZONE` | `UTC` | Zeitzone der Zeitpläne, z. B. `Europe/Zurich` |
| `ANTHOLOGY_IMPORT_ROOTS` | `/data/imports` | Ordner, aus denen Administratoren importieren dürfen, durch Kommas getrennt |
| `ANTHOLOGY_MUSICBRAINZ_CONTACT` | – | deine E-Mail oder URL, an MusicBrainz als verlangter Kontakt gesendet |
| `ANTHOLOGY_ACOUSTID_API_KEY` | – | schaltet Fingerabdruck-Abfragen bei AcoustID frei |
| `ANTHOLOGY_MUSICBRAINZ_URL` | – | ein lokaler MusicBrainz-Spiegel (ohne Ratenbegrenzung) |
| `ANTHOLOGY_SOURCE_SERVICES` | – | URLs der Quelldienste, durch Kommas getrennt |
| `ANTHOLOGY_PUBLISHERS_PRIVATE_HOSTS` | – | Hosts von [Verlagen](./publishers), die interne Adressen haben dürfen (`host` oder `host:port`, durch Kommas getrennt); Link-Local-Adressen bleiben abgelehnt |
| `ANTHOLOGY_PLUGINS_DIR` | `<data>/plugins` | Ordner der [Verlags-Plugins](./publishers#plugins), beim Start des Servers gelesen |
| `ANTHOLOGY_APPS_DOWNLOAD` | `true` | ob der Server die [Pakete der Apps](./installation#die-apps-fur-deine-benutzer) aus dem Release des Projekts holt |
| `ANTHOLOGY_APPS_DIR` | `<data>/apps` | Ordner mit Paketen, die du selbst bereitstellst, wird nur gelesen |
| `ANTHOLOGY_TLS_CA_FILE` | – | das Zertifikat [deiner eigenen Zertifizierungsstelle](#https-und-zugriff-von-aussen), das Benutzer herunterladen können |
| `ANTHOLOGY_RAUMFELD_HOSTS` | – | Adressen von Raumfeld-Hosts, wenn die Suche sie nicht findet |
| `ANTHOLOGY_OUTPUT_MEDIA_URL` | – | die Adresse des Servers, wie die Lautsprecher sie sehen |
| `ANTHOLOGY_TRANSCODE_CACHE_GB` | `20` | Grösse des Umwandlungs-Caches |
| `ANTHOLOGY_THUMBNAIL_CACHE_MB` | `512` | Grösse der Cover-Vorschaubilder |
| `ANTHOLOGY_JOBS_THROTTLE` | `normal` | gleichzeitige Hintergrundaufträge: `gentle`, `normal`, `fast` |

## Sprachmodell

Mit einem Sprachmodell lassen sich [Verlage](./publishers#websites-die-ein-sprachmodell-liest) ohne strukturierte Daten lesen. Es ist aus, bis du es konfigurierst. Anthology hat kein vorgegebenes Modell und empfiehlt keines: Wähle eines und prüfe mit der [Testsuche](./publishers#testen-und-aktivieren), was es liest.

| Variable | Vorgabe | Bedeutung |
|---|---|---|
| `ANTHOLOGY_LLM_API` | – (aus) | `openai` für einen Server mit OpenAI-kompatibler Schnittstelle, selbst betrieben oder nicht; `anthropic` für die Claude API |
| `ANTHOLOGY_LLM_MODEL` | – | der Name des Modells, Pflicht |
| `ANTHOLOGY_LLM_URL` | – | die Basisadresse des Servers, Pflicht für `openai`; ohne Benutzername, Query und Fragment |
| `ANTHOLOGY_LLM_API_KEY_FILE` | – | eine Datei mit dem API-Schlüssel, Pflicht für `anthropic` |
| `ANTHOLOGY_LLM_CONTEXT_TOKENS` | `16000` | was das Modell in einer Anfrage liest und schreibt, mindestens 8000 |
| `ANTHOLOGY_LLM_TIMEOUT_SECONDS` | `180` | wie lange eine Anfrage dauern darf; Modelle ohne Grafikkarte sind langsam |
| `ANTHOLOGY_LLM_DAILY_REQUESTS` | `300` | Anfragen pro Tag, `0` für kein Limit; die automatische Suche verbraucht höchstens vier Fünftel |

Bei unvollständiger Konfiguration startet der Server nicht und nennt die Einstellung. Der Schlüssel wird beim Start aus der Datei gelesen und nie angezeigt oder protokolliert. Das Modell muss strukturierte Antworten nach einem JSON-Schema unterstützen. Welche Verlage das Modell nutzen dürfen, wird je Verlag entschieden, siehe [Verlage](./publishers#websites-die-ein-sprachmodell-liest).

### Selbst betrieben mit Ollama

```ini
Environment=ANTHOLOGY_LLM_API=openai
Environment=ANTHOLOGY_LLM_MODEL=<Name eines Modells, das du geladen hast>
Environment=ANTHOLOGY_LLM_URL=http://host.containers.internal:11434/v1
```

`host.containers.internal` ist der Host eines Podman-Containers; in Compose mit Docker nimm `host.docker.internal` und ergänze bei `anthology-server` `extra_hosts: ["host.docker.internal:host-gateway"]`. Ollama hört standardmäßig nur auf `127.0.0.1`, Container erreichen es also nicht: Setze `OLLAMA_HOST` (beim Linux-Dienst: `systemctl edit ollama.service`, `Environment="OLLAMA_HOST=0.0.0.0:11434"`). Ollama verlangt kein Passwort, sorge deshalb dafür, dass nur dein Computer und seine Container den Port erreichen, etwa mit einer Firewall.

**Stelle die Kontextlänge ein.** Auf Rechnern mit weniger als 24 GiB Grafikspeicher nutzt Ollama standardmäßig 4096 Tokens. Längere Texte werden unter Umständen ohne Fehlermeldung abgeschnitten, und über seine OpenAI-kompatible Schnittstelle lässt sich das nicht ändern. Stelle sie mindestens auf `ANTHOLOGY_LLM_CONTEXT_TOKENS`, etwa `OLLAMA_CONTEXT_LENGTH=16000` beim Ollama-Server, oder baue ein Modell mit `PARAMETER num_ctx 16000` in einem Modelfile. `ollama ps` zeigt die verwendete Kontextlänge. Ist sie zu klein, melden Suchen, dass das Modell nicht den ganzen Text gesehen hat.

Wähle ein Modell, das auf deinem Computer läuft: Die Cloud-Modelle von Ollama unterstützen keine strukturierten Antworten.

### Gehostet: die Claude API

Erstelle in der Claude Console einen API-Schlüssel, lege ihn auf dem Host in eine Datei, die nur du lesen kannst, und gib ihn dem Server als Secret:

```bash
podman secret create anthology-llm-api-key ./llm_api_key
```

```ini
Secret=anthology-llm-api-key,type=mount,target=/run/secrets/anthology-llm-api-key
Environment=ANTHOLOGY_LLM_API=anthropic
Environment=ANTHOLOGY_LLM_MODEL=<Modellname aus der Liste des Anbieters>
Environment=ANTHOLOGY_LLM_API_KEY_FILE=/run/secrets/anthology-llm-api-key
```

In Compose hängst du die Datei ein wie das Datenbankpasswort (`./secrets/llm_api_key:/run/secrets/llm_api_key:ro,z`, Dateimodus `0644` in einem Ordner mit Modus `0700`); siehe die auskommentierten Zeilen in `compose.yaml`. Der Text der Verlagsseiten geht dann an den Anbieter, und Anfragen kosten meistens Geld: Prüfe seine Bedingungen und Preise und setze dort eine Ausgabengrenze. Ein anderer gehosteter Anbieter mit OpenAI-kompatibler Schnittstelle wird mit `ANTHOLOGY_LLM_API=openai`, seiner Adresse und, falls er einen verlangt, seiner Schlüsseldatei konfiguriert.

## Daten-Volumes

| Volume | Eingehängt unter | Inhalt | Sichern |
|---|---|---|---|
| `anthology-library` | `/data/library` | deine Musik (Originale) und die Coverbilder | ja |
| `anthology-db` | PostgreSQL | die Datenbank | ja (`pg_dump`) |
| `anthology-keys` | `/data/keys` | Signaturschlüssel; ohne sie sind alle Geräte abgemeldet | ja |
| `anthology-imports` | `/data/imports` | eingehende Dateien | optional |
| `anthology-cache` | `/data/cache` | Umwandlungen, getaggte Kopien, Vorschaubilder, geholte Pakete der Apps | nein |

Eine bestehende Sammlung kann das Bibliotheks-Volume durch einen Bind-Mount eines Host-Ordners ersetzen (`Volume=/srv/music:/data/library:Z`); Server und Tagger brauchen denselben Pfad.

## HTTPS und Zugriff von aussen

Der Server spricht einfaches HTTP auf Port 8400. Für den Zugriff von ausserhalb deines Netzes stelle einen Reverse-Proxy mit TLS davor (etwa Caddy, Traefik oder nginx) und leite WebSocket-Upgrades für `/api/v1/ws` weiter. Der Server vertraut `X-Forwarded-*`-Kopfzeilen nur von `127.0.0.1`; läuft der Proxy anderswo, setze `FORWARDED_ALLOW_IPS` auf seine Adresse.

Die [Desktop-App](/de/guide/desktop-app) und die [Android-App](/de/guide/android-app) verbinden sich per HTTPS mit Zertifikaten, denen ihr Gerät vertraut; eine eigene Zertifizierungsstelle fügst du dort hinzu ([Computer](/de/guide/desktop-app#ein-zertifikat-deiner-eigenen-zertifizierungsstelle), [Android](/de/guide/android-app#ein-zertifikat-deiner-eigenen-zertifizierungsstelle)).

**Empfohlen: ein Zertifikat, dem jeder Computer schon vertraut**, zum Beispiel von [Let's Encrypt](https://letsencrypt.org/), das Caddy und Traefik selbst holen können. Dann muss niemand etwas installieren.

Nutzt du stattdessen eine eigene Zertifizierungsstelle, kann der Server deren Zertifikat angemeldeten Benutzern unter **Einstellungen › Apps** anbieten. Binde die PEM-Datei schreibgeschützt in den Server ein und nenne sie in `ANTHOLOGY_TLS_CA_FILE` (siehe die auskommentierten Zeilen in den Unit-Dateien und in `compose.yaml`). Die Datei darf genau ein Zertifikat einer Zertifizierungsstelle enthalten und **keinen privaten Schlüssel**, sonst startet der Server nicht. Benutzer sehen den SHA-256-Fingerabdruck und sollen ihn auf einem anderen Weg mit dir vergleichen; gib ihn am Telefon oder persönlich weiter. Danach fügen sie das Zertifikat ihrem System hinzu ([Computer](/de/guide/desktop-app#ein-zertifikat-deiner-eigenen-zertifizierungsstelle), [Android](/de/guide/android-app#ein-zertifikat-deiner-eigenen-zertifizierungsstelle)).
