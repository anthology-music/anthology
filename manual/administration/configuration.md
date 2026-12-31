# Configuration

The server is configured with environment variables starting with `ANTHOLOGY_`. In the Quadlet files they are `Environment=` lines of `anthology-server.container`; in Compose they are under `environment:` of `anthology-server`.

## Important settings

| Variable | Default | Meaning |
|---|---|---|
| `ANTHOLOGY_DATABASE_URL` | set by the pod | PostgreSQL connection; the password comes from `ANTHOLOGY_DATABASE_PASSWORD_FILE` |
| `ANTHOLOGY_TIME_ZONE` | `UTC` | time zone of schedules, e.g. `Europe/Zurich` |
| `ANTHOLOGY_IMPORT_ROOTS` | `/data/imports` | folders admins may import from, comma-separated |
| `ANTHOLOGY_MUSICBRAINZ_CONTACT` | – | your e-mail or URL, sent to MusicBrainz as the required contact |
| `ANTHOLOGY_ACOUSTID_API_KEY` | – | enables fingerprint lookups at AcoustID |
| `ANTHOLOGY_MUSICBRAINZ_URL` | – | a local MusicBrainz mirror (no rate limit) |
| `ANTHOLOGY_SOURCE_SERVICES` | – | URLs of source services, comma-separated |
| `ANTHOLOGY_PUBLISHERS_PRIVATE_HOSTS` | – | hosts of [publishers](./publishers) that may have internal addresses (`host` or `host:port`, comma-separated); link-local addresses stay refused |
| `ANTHOLOGY_PLUGINS_DIR` | `<data>/plugins` | folder of [publisher plugins](./publishers#plugins), read at the start of the server |
| `ANTHOLOGY_APPS_DOWNLOAD` | `true` | whether the server fetches the [packages of the apps](./installation#the-apps-for-your-users) from the project's release |
| `ANTHOLOGY_APPS_DIR` | `<data>/apps` | folder with packages you provide yourself, only read |
| `ANTHOLOGY_TLS_CA_FILE` | – | the certificate of [your own certificate authority](#https-and-access-from-outside), offered to users for download |
| `ANTHOLOGY_RAUMFELD_HOSTS` | – | Raumfeld host addresses when discovery cannot find them |
| `ANTHOLOGY_OUTPUT_MEDIA_URL` | – | the server's address as the speakers see it |
| `ANTHOLOGY_TRANSCODE_CACHE_GB` | `20` | size of the transcode cache |
| `ANTHOLOGY_THUMBNAIL_CACHE_MB` | `512` | size of the cover thumbnails |
| `ANTHOLOGY_JOBS_THROTTLE` | `normal` | background jobs at once: `gentle`, `normal`, `fast` |

## Language model

With a language model, [publishers](./publishers#websites-read-by-a-language-model) without structured data can be read. It is off until you configure it. Anthology has no default model and recommends none: choose one and check with the [test search](./publishers#testing-and-activating) what it reads.

| Variable | Default | Meaning |
|---|---|---|
| `ANTHOLOGY_LLM_API` | – (off) | `openai` for a server with an OpenAI-compatible interface, self-hosted or not; `anthropic` for the Claude API |
| `ANTHOLOGY_LLM_MODEL` | – | the name of the model, required |
| `ANTHOLOGY_LLM_URL` | – | the base address of the server, required for `openai`; without user name, query and fragment |
| `ANTHOLOGY_LLM_API_KEY_FILE` | – | a file with the API key, required for `anthropic` |
| `ANTHOLOGY_LLM_CONTEXT_TOKENS` | `16000` | what the model reads and writes in one request, at least 8000 |
| `ANTHOLOGY_LLM_TIMEOUT_SECONDS` | `180` | how long one request may take; models without a graphics card are slow |
| `ANTHOLOGY_LLM_DAILY_REQUESTS` | `300` | requests per day, `0` for no limit; the automatic search uses at most four fifths |

With an incomplete configuration the server does not start and names the setting. The key is read from the file at the start and is never shown or logged. The model must support structured answers that follow a JSON schema. Which publishers may use the model is decided per publisher, see [Publishers](./publishers#websites-read-by-a-language-model).

### Self-hosted with Ollama

```ini
Environment=ANTHOLOGY_LLM_API=openai
Environment=ANTHOLOGY_LLM_MODEL=<name of a model you pulled>
Environment=ANTHOLOGY_LLM_URL=http://host.containers.internal:11434/v1
```

`host.containers.internal` is the host of a Podman container; in Compose with Docker use `host.docker.internal` and add `extra_hosts: ["host.docker.internal:host-gateway"]` to `anthology-server`. Ollama listens on `127.0.0.1` only by default, so containers cannot reach it: set `OLLAMA_HOST` (for the Linux service: `systemctl edit ollama.service`, `Environment="OLLAMA_HOST=0.0.0.0:11434"`). Ollama asks for no password, so make sure only your computer and containers reach the port, for example with a firewall.

**Set the context length.** On machines with less than 24 GiB of video memory, Ollama uses 4,096 tokens by default. Longer texts may be cut without an error, and its OpenAI-compatible interface cannot change that. Set it at least to `ANTHOLOGY_LLM_CONTEXT_TOKENS`, for example `OLLAMA_CONTEXT_LENGTH=16000` for the Ollama server, or build a model with `PARAMETER num_ctx 16000` in a Modelfile. `ollama ps` shows the context length in use. If it is too small, searches say that the model did not see the whole text.

Choose a model that runs on your computer: Ollama's cloud models do not support structured answers.

### Hosted: the Claude API

Create an API key in the Claude Console and put it into a file that only you can read on the host, then give it to the server as a secret:

```bash
podman secret create anthology-llm-api-key ./llm_api_key
```

```ini
Secret=anthology-llm-api-key,type=mount,target=/run/secrets/anthology-llm-api-key
Environment=ANTHOLOGY_LLM_API=anthropic
Environment=ANTHOLOGY_LLM_MODEL=<model name from the provider's list>
Environment=ANTHOLOGY_LLM_API_KEY_FILE=/run/secrets/anthology-llm-api-key
```

In Compose, mount the file as the database password is mounted (`./secrets/llm_api_key:/run/secrets/llm_api_key:ro,z`, file mode `0644` in a folder with mode `0700`); see the commented lines in `compose.yaml`. The text of publishers' pages then goes to the provider, and requests usually cost money: check its terms and prices, and set a spending limit there. Another hosted provider with an OpenAI-compatible interface is configured with `ANTHOLOGY_LLM_API=openai`, its address and, if it asks for one, its key file.

## Data volumes

| Volume | Mounted at | Content | Back up |
|---|---|---|---|
| `anthology-library` | `/data/library` | your music (originals) and the cover images | yes |
| `anthology-db` | PostgreSQL | the database | yes (`pg_dump`) |
| `anthology-keys` | `/data/keys` | signing keys; losing them signs out every device | yes |
| `anthology-imports` | `/data/imports` | incoming files | optional |
| `anthology-cache` | `/data/cache` | transcodes, tagged copies, thumbnails, fetched packages of the apps | no |

An existing collection can replace the library volume with a bind mount of a host folder (`Volume=/srv/music:/data/library:Z`); the server and the tagger need the same path.

## HTTPS and access from outside

The server speaks plain HTTP on port 8400. For access beyond your network, put a reverse proxy with TLS in front (for example Caddy, Traefik or nginx) and forward WebSocket upgrades for `/api/v1/ws`. The server trusts `X-Forwarded-*` headers from `127.0.0.1` only; set `FORWARDED_ALLOW_IPS` to the proxy's address if it runs elsewhere.

The [desktop app](/guide/desktop-app) and the [Android app](/guide/android-app) connect over HTTPS to certificates their device trusts; with an authority of your own, add it there ([computer](/guide/desktop-app#a-certificate-of-your-own-authority), [Android](/guide/android-app#a-certificate-of-your-own-authority)).

**Recommended: a certificate every computer already trusts**, for example from [Let's Encrypt](https://letsencrypt.org/), which Caddy and Traefik can get on their own. Then nobody has to install anything.

If you use an authority of your own instead, the server can offer its certificate to signed-in users under **Settings › Apps**. Mount the PEM file read-only into the server and name it in `ANTHOLOGY_TLS_CA_FILE` (see the commented lines in the unit files and in `compose.yaml`). The file must hold exactly one certificate of an authority and **no private key**, or the server refuses to start. Users see the certificate's SHA-256 fingerprint and are told to compare it with you over another way; give it to them on the phone or in person. They then add the certificate to their system ([computer](/guide/desktop-app#a-certificate-of-your-own-authority), [Android](/guide/android-app#a-certificate-of-your-own-authority)).
