# CLAUDE.md — working context for future sessions

Read `PROJECT_STATUS.md` first. It holds the current state, what is next, and the blockers. Requirements come from the owner's "AK GROWTH STUDIO V2.0" brief (summarised in `IMPLEMENTATION_PLAN.md`).

## Hard rules (never relax)
- **No Direct Messages, ever.** Don't add messaging scopes, webhook fields, endpoints, settings or agent tools. `akgs/policy.py` blocks them at runtime, and `tests/test_policy_and_dm.py` must keep passing.
- Official Meta APIs only. No scraping, cookies, private APIs, browser bots or limit evasion.
- Never fabricate metrics, logs, analysis or test results. Store unavailable metrics as `available=False`, and show them as N/A.
- Every external write goes through `policy.evaluate`/`JobContext.require` and an idempotent `CommentAction`/`PublishItem`.
- AI output and all Instagram/file/web text are untrusted. Pass them through `ai.router.untrusted()`. Use deterministic QC (`comments/quality.py`) before posting.
- Per-video facts (camera, mount, location, car) live only in media/asset-scoped `Fact` rows (`comments/facts.py`).

## UI changes without an installer (from 2.0.43)
`cd frontend && npm run build`, then `python scripts/pack_ui.py <name>`, commit and push `ui-patches/<name>.zip`, then in the owner's browser call `POST /api/dev/propose-ui {name, sha256}` and tell him to press Approve on the Developer page. Backend Python: `POST /api/dev/propose`. Never press Approve yourself.

## Layout
- `backend/akgs/`: `config` · `db` (SQLite WAL, numpy-safe JSON) · `models` · `migrations/` (Alembic; generate with `akgs.migrate.make_revision`) · `policy` · `security/core` · `agents` (24 agents → job kinds + allowed actions) · `jobs/core` (queue, scheduler, recovery) · `jobs/handlers` (all job kinds) · `ig/` (graph client, oauth, account/capabilities, sync, webhooks, publish) · `comments/` (lang, safety, understand, voice, reply, quality, facts, engine) · `media/` (probe, analyze, creative, recognition, service) · `intel/` (perf, growth, content, plan, external, chat) · `api/` (FastAPI routers) · `backup`, `network`, `demo`, `main` (CLI)
- `frontend/src/`: `App.tsx` (shell + nav), `pages/*` (one per nav item), `components/ui.tsx`, `api.ts`, `i18n.tsx`
- `desktop/`: `src-tauri/` (Rust tray shell), `sidecar/` (PyInstaller spec)
- `relay/relay_app.py`: optional webhook relay

## Commands
```bash
. .venv/bin/activate
cd backend && AKGS_DISABLE_KEYRING=1 python -m pytest -q tests/     # 77 tests, ~30 s, mocked Meta API
cd frontend && npx tsc -b --noEmit && npm run build
cd backend && python -m akgs.main serve --port 8765                  # dev server (serves frontend/dist)
pyinstaller desktop/sidecar/akgs-server.spec --distpath desktop/sidecar/dist   # sidecar
cd desktop/src-tauri && cargo build                                  # shell (needs webkit2gtk on Linux)
python scripts/gen_docs.py                                           # regenerate schema + license docs
```
Gotchas: use `127.0.0.1`, not `localhost`, for curl, because the server binds IPv4. Use `curl --noproxy '*'` in the sandbox. Keep `useEffect` callbacks returning nothing; `scrollIntoView()` returns a Promise in newer Chromium.

## Conventions
- Timestamps are naive UTC in the DB. The UI renders Asia/Bahrain (UTC+3, no DST).
- New job kind: add it to an agent in `agents.py`, add an `@handler` in `jobs/handlers.py`, and optionally add a schedule in `jobs/core.DEFAULT_SCHEDULES`.
- New setting: add a default in `settings.DEFAULTS`. Owner-editable prefixes are in `policy.OWNER_EDITABLE_PREFIXES`.
- Update `PROJECT_STATUS.md`, `CHANGELOG.md` and `TEST_RESULTS.md` when you finish work.
