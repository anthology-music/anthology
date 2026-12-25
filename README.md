# Anthology

Open-source, self-hosted music application: acquire music, listen to it on any device or across rooms, edit tags, link works, arrangements and medleys, and follow sheet music – in one integrated app.

> **Status: pre-release 0.1.** Milestones 1 to 3 (without the desktop and mobile apps) are
> implemented. Pre-releases are meant for trying Anthology out, not for production use: the review
> of the license separation by an open-source license expert (ADR 0004) is pending. Changes:
> [`CHANGELOG.md`](CHANGELOG.md).

## Highlights

- One original per recording – albums and compilations only reference it.
- Sources: CD, existing collections, upload; Tidal, Spotify and YouTube through optional source services (separate repositories); audio only or video.
- Multi-room playback (Teufel Raumfeld first) through output adapters.
- Works, arrangements and medleys with publishers and sheet music (score and parts).
- Effective-quality detection of upscaled files.
- Multi-user: shared library, personal settings per user and device.
- Instant UI through progressive loading; built for 500,000 tracks.

## Repository

| Path | Content |
|---|---|
| `openspec/specs/` | Specifications – the source of truth |
| `openspec/changes/` | Proposed and archived changes |
| `server/` | Python / FastAPI server (MIT) |
| `services/` | Separately licensed containers (tagger, Tidal source, Audiveris) |
| `deploy/` | Podman Quadlet files and Compose file |
| `client/` | Vue 3 + Quasar client (web, Tauri desktop, Capacitor mobile) |
| `packages/` | Shared packages (generated API types) |
| `docs/` | Six-pager, architecture, ADRs (decisions), design (UI reference) |

## Development

This project is developed spec-driven with [OpenSpec](https://github.com/Fission-AI/OpenSpec) and AI coding agents (Claude Code, opencode). Agent rules: `AGENTS.md`.

```
npm install -g @fission-ai/openspec@latest
openspec init        # select Claude Code and OpenCode
openspec list
```

### Lines of code

Without blank lines, comments, documentation, configuration and generated code; updated before each pull request with `uv run tools/line-count/line_count.py`.

<!-- line-count:start -->
| Language | Files | Lines of code | of these in tests |
|---|---:|---:|---:|
| Python | 366 | 48,294 | 16,011 |
| Vue | 109 | 10,880 | 0 |
| TypeScript | 102 | 10,125 | 5,733 |
| JavaScript | 8 | 273 | 0 |
| CSS | 3 | 225 | 0 |
| Shell | 4 | 93 | 38 |
| HTML | 1 | 13 | 0 |
| **Total** | **593** | **69,903** | **21,782** |
<!-- line-count:end -->

## Running

Anthology runs as one pod of OCI containers. **Podman is the primary platform** (rootless, managed by Quadlet); Docker works via Compose. The images are packages of this repository on ghcr.io, for `linux/amd64` and `linux/arm64`, and work with Docker and Podman alike. Every [release](https://github.com/anthology-music/anthology/releases) also offers an installation package for Compose and one for Quadlet with the images pinned to that release.

| Container | License | Required |
|---|---|---|
| `anthology-server` | MIT | yes |
| `anthology-tagger` | GPL-2.0-or-later | yes |
| `postgres` | PostgreSQL | yes |
| `anthology-source-streamrip` / `-ytdlp` / `-spotdl` | GPL-3.0-only / MIT / MIT | optional, separate repositories |
| `audiveris` | AGPL-3.0 | optional |

```
# Podman 5+ with Quadlet (recommended)
cp deploy/quadlet/* ~/.config/containers/systemd/
openssl rand -base64 32 | podman secret create anthology-db-password -
systemctl --user daemon-reload && systemctl --user start anthology-pod

# Docker (or Podman) with Compose
cd deploy && mkdir -p secrets && chmod 700 secrets && openssl rand -base64 32 > secrets/db_password
docker compose up -d
```

Then open `http://<host>:8400`. Details (volumes, backups, HTTPS, updates): [`docs/install.md`](docs/install.md) and the [user manual](https://anthology-music.github.io/anthology/) (English and German). While Anthology is below 1.0, the `latest` tag follows pre-releases; pin a version (`:0.1.0`) to stay on it.

## Sheet music and your responsibility

All signed-in users of an installation can see and play all stored sheet music (scores and parts); there is no public sharing. As an operator you are responsible for the legal conditions of the sheet music you store (e.g. licences from publishers) and must restrict who gets an account accordingly.

## Security

Please report vulnerabilities privately, as described in [`SECURITY.md`](SECURITY.md), not in a public issue.

## License

MIT – see [`LICENSE`](LICENSE). Components with copyleft licenses run in their own containers under `services/` with their own licenses – see `docs/adr/0004-license.md` and `docs/adr/0005-containers-podman.md`.
