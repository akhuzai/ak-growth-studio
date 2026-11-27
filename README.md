# AK Growth Studio 2.0

A private, autonomous Instagram growth and community-management system for **@Akhuzai** (automotive photography and video, Bahrain). It runs on your own computer, keeps one local database, and you open it from any phone or laptop on your home Wi-Fi.

Once you finish the one-time setup, it works on its own:

- Syncs your whole post history and spots new Reels as you publish them.
- Watches public comments, likes the eligible ones and writes safe replies in your style.
- Learns from the replies you write yourself.
- Watches your footage folders and analyses new clips.
- Ranks unpublished videos and writes captions and covers.
- Tracks momentum and older posts that start growing again.
- Builds a daily plan.

It only uses Meta's official APIs. **Direct Messages are permanently out of scope.** No code path, permission, setting or agent can read or send a DM.

## What's in the repository

| Path | What it is |
|---|---|
| `backend/akgs/` | Python 3.11+ FastAPI service: scheduler, 24 agents, Instagram Graph API client, comment engine, media analysis (FFmpeg/OpenCV/NumPy), intelligence modules, SQLite + Alembic |
| `frontend/` | React 19 + TypeScript + Vite + Tailwind 4 PWA (English, and Arabic right-to-left; mobile-first bottom navigation) |
| `desktop/` | Tauri 2 shell (tray/menu bar, start/stop/restart, start at login) and the PyInstaller backend sidecar |
| `relay/` | Optional tiny webhook relay (Option A) that you host on any HTTPS service |
| `.github/workflows/` | CI (tests on Windows, macOS and Linux) and Release (Windows EXE and macOS DMGs on native runners) |
| `docs/` | Install, LAN access, Instagram authorization, Meta App Review, AI providers, Arabic quick start, user manual, build, schema, licenses |

## Quick start (development)

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r backend/requirements.txt
(cd frontend && npm ci && npm run build)
cd backend && python -m akgs.main serve          # http://<this-computer-LAN-IP>:8765
```

You need FFmpeg on your PATH. To install the background service: `python -m akgs.main service install`.

Installers: see [docs/BUILD.md](docs/BUILD.md). The `Release installers` GitHub workflow builds the Windows `.exe` and the macOS `.dmg` files (Apple Silicon and Intel).

## Key documents

[PROJECT_STATUS](PROJECT_STATUS.md) · [ARCHITECTURE](ARCHITECTURE.md) · [API_CAPABILITIES](API_CAPABILITIES.md) · [AUTOMATION_POLICIES](AUTOMATION_POLICIES.md) · [SECURITY](SECURITY.md) · [TEST_RESULTS](TEST_RESULTS.md) · [KNOWN_LIMITATIONS](KNOWN_LIMITATIONS.md) · [Arabic quick start](docs/QUICKSTART_AR.md) · [User manual](docs/USER_MANUAL.md)

## Non-negotiables (enforced in code, see AUTOMATION_POLICIES.md)

- No DMs, no private replies, no messaging scopes or webhooks.
- No unofficial APIs, scraping, password automation or limit evasion.
- No fabricated metrics or logs. Metrics Instagram doesn't provide show **N/A**, never 0. Every activity-log line is a real recorded operation.
- AI never states unverified facts (camera, location, car, prices, results). Those come only from facts you verify for that specific post.
- Originals in your footage folders are never modified or deleted.
- Publishing defaults to **Prepare Only**.
