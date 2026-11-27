# Changelog

## 2.0.0 build fixes — 2026-11-28
- Release workflow: replaced the retired `macos-13`/`macos-14` runners with `macos-15-intel`/`macos-15` (CI too). The Windows smoke test now finds the app in Tauri's currentUser folder (`%LOCALAPPDATA%\AK Growth Studio`), checks the sidecar is next to it, and fails if the database is missing. The macOS smoke test detects the main binary name. Installers are uploaded under their final names, and a `release` job publishes a GitHub Release on `v*` tags.
- **Fix (Windows and macOS startup):** the database migration crashed with `ValueError: invalid interpolation syntax` whenever the data path needed URL encoding (every Windows path such as `C:\Users\...`, and macOS `Application Support`). `str(engine.url)` percent-encodes the path, and Alembic's ConfigParser treats `%` as interpolation. `migrate.alembic_config` now escapes `%`, and `db._make_engine` builds the URL with `URL.create` instead of parsing a string. Regression test: `test_migrations_work_when_data_path_needs_url_encoding`. Found by the first CI run on windows-latest.
- Release workflow (macOS): missing signing secrets arrived as empty strings, and Tauri then tried to import an empty certificate ("failed to import the signing certificate as a PKCS#12"). Secrets are now exported only when set, and unsigned Mac builds are ad-hoc signed (`-`). The duplicate manual keychain step was removed, since Tauri imports the certificate itself.
- CI: replaced the broken `FedericoCarboni/setup-ffmpeg@v3` action with apt/brew/choco.
- INSTALL.md: new DMG file names and the `xattr -cr` fix for unsigned apps on macOS.

## 2.0.0 — 2026-11-27
First complete build.
- Backend: policy engine with permanent DM exclusion; official Graph API client (backoff, usage headers, pagination); OAuth for both login types; capability matrix; historical and incremental sync; adaptive polling; insights checkpoints; comment engine (screen → understand → decide → QC → idempotent actions → executor with live re-checks); retrieval-based brand voice; media pipeline (FFmpeg/OpenCV/NumPy) with covers and edit previews; intelligence (viral radar, second wave, DNA, fatigue, conversion, posting times, publish next, captions, audience requests, strategy versions, plans, experiments, trends, competitors, events, sponsors, reports, chat); 24 agents; persistent scheduler; backups, verified restore and migration bundles; webhook relay; LAN networking.
- Frontend: 32 sections, setup wizard, English/Arabic RTL, dark/light themes, mobile bottom navigation, PWA.
- Desktop: Tauri 2 tray shell + PyInstaller sidecar; CI and release workflows.
- Fixes found during verification: NumPy values in JSON columns; the job-cancel check discarded handler changes (now a read-only check plus agent-sized leases); action ordering; delayed executor; plans skipped "needs editing" items; costs query; Chat effect cleanup (`scrollIntoView` returns a Promise); per-route error boundary.
