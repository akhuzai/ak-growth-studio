# Architecture

```
            phone / laptop on home Wi-Fi (PWA)                         Meta (official Graph API v26.0)
                         │  HTTPS optional (self-signed LAN cert)                 ▲   ▲
                         ▼                                                        │   │ comment webhooks
 ┌───────────────── host computer (Windows / macOS) ────────────────┐            │   ▼
 │ Tauri shell (tray/menu bar) ── starts/stops ──► akgs-server       │            │  [optional relay, Option A]
 │                                                  (Python sidecar)  │            │   HMAC pull, outbound only
 │  FastAPI ── LAN-only guard ── auth/CSRF ── REST + SSE             │◄───────────┘
 │     │                                                             │
 │  Scheduler (SQLite-backed queue, leases, recovery, schedules)      │
 │     ├─ urgent worker (priority ≥ 8: comments)                     │
 │     └─ general workers (sync, analysis, intelligence)             │
 │  24 agents ─ allowlisted job kinds + policy actions + AI budgets  │
 │  Policy engine (autonomy matrix, DM exclusion) ◄─ every write     │
 │  AI gateway (Anthropic/OpenAI/Gemini/Ollama) budget·consent·cache │
 │  Media: watchdog + scans → FFprobe → proxy → FFmpeg/OpenCV/NumPy  │
 │  SQLite WAL  ·  encrypted secrets (OS keychain key)  ·  backups   │
 └───────────────────────────────────────────────────────────────────┘
```

## Key decisions

| Decision | Why |
|---|---|
| **Python FastAPI + SQLite (WAL) + Alembic** | One process, one file database, easy backup and migration. WAL lets the API and workers share the DB. JSON columns are serialized NumPy-safely. |
| **Custom SQLite job queue** instead of Celery/Redis | Nothing extra to install. Jobs are durable and use leases, so a crash recovers instead of losing work. Dedupe keys stop duplicate work. Priorities keep comments ahead of video analysis. |
| **Instagram API with Facebook Login as the default** | Comment likes (`instagram_manage_engagement`), the Audio API and Business Discovery need it. Instagram Login is supported, and those features then show as *Unavailable*. A Page token from a long-lived user token doesn't expire. |
| **Polling (Option B) by default, relay (Option A) optional** | Webhooks need a public HTTPS endpoint. The relay stores only verified comment events, and the home app *pulls* them over an HMAC-authenticated request, so nothing connects into the home network. |
| **Deterministic first, AI second** | Spam/abuse/injection screening, decisions, QC, scheduling and metrics are code. AI is used for contextual classification, reply drafting, captions, vision and strategy text. When AI is unavailable the app degrades safely: like-only, owner-phrase reuse, escalation. |
| **Retrieval-based voice** | Owner replies and corrections are stored as `VoiceExample` rows and retrieved by character-trigram similarity. No model training. AI output is never stored as a human example. |
| **Tauri 2 shell + PyInstaller sidecar** | Small native installers (NSIS `.exe`, `.dmg`). The backend can also run as an OS login service (`akgs service install`), so it keeps working while the UI is closed. |
| **LAN-only middleware** | Requests from public IPs are refused, except the signature-verified webhook path in *direct* mode. |

## Comment pipeline
`poll/webhook/relay → ingest (dedupe; historical vs live; owner-reply provenance) → safety screen (hard blocks) → understand (AI with context, or heuristic) → decide (like/reply/escalate/monitor/spam) → thread & loop guards → draft (AI with retrieved voice examples + verified facts, or owner-phrase reuse) → QC (claims, style, links, secrets, DM claims, repetition) → queue CommentAction (likes now, replies after a grace period) → executor (policy, breaker, hourly/daily budgets, live re-check that the comment exists and the owner hasn't replied) → Graph API → ReplyRecord(provenance=ai)`.

## Media pipeline
`watchdog/scan → stable-size check → content hash (dedupe) → ffprobe → thumbnail → 480p proxy (hwaccel auto, CPU fallback) → frames @4fps + hook @12fps (brightness, contrast, Laplacian sharpness, motion, colourfulness, histogram cuts, phase-correlation shake, black frames) + audio (RMS, clipping, silences, spectral centroid/low-band/flatness/flux, modulation → heuristic engine/speech/music) → strongest moments, hook verdicts, loop similarity, timestamped recommendations → covers (scored frames + 9:16/3:4/4:5 crops) → dHash → match to published posts → recognition (verified correction > vision AI > caption hint) → captions → edit previews (FFmpeg + OTIO) → Publish Next`.

## Data model
41 tables; see [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md). Real and Demo data are separate files (`akgs.db`, `akgs-demo.db`).
