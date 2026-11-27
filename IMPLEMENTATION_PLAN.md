# Implementation plan (from the AK GROWTH STUDIO V2.0 brief)

Legend: ✅ implemented and tested · 🟡 implemented, needs live verification or has limits · ⬜ not yet

## Phase 1 — Working foundation
✅ Repository, architecture docs · ✅ SQLite WAL + Alembic · ✅ auth (scrypt, sessions, devices, CSRF, rate limit) · ✅ LAN server (IP detection, QR, mDNS, self-signed HTTPS) · ✅ persistent scheduler (leases, recovery, dedupe, priorities, reconciliation) · ✅ responsive PWA · ✅ Tauri shell (tray, start/stop/restart, start at login) · 🟡 Windows/macOS installers (CI workflow; not built in the dev container)

## Phase 2 — Automatic Instagram intelligence
✅ OAuth (Facebook Login + Instagram Login), scope validation, DM-scope rejection · ✅ capability matrix · ✅ resumable historical audit · ✅ incremental new-post detection · ✅ adaptive polling tiers + quota stretching · ✅ insights checkpoints, N/A handling · ✅ account snapshots and daily insights · ✅ media retrieval + video analysis of published Reels · ✅ partial-analysis labelling + local-original matching · 🟡 metric names per live account

## Phase 3 — Autonomous community management
✅ comment polling + direct webhooks + relay (signature, dedupe, replay window) · ✅ contextual understanding (AI with context; heuristic fallback) · ✅ decision/escalation matrix · ✅ likes (🟡 live endpoint) · ✅ replies with grace period, QC, thread/loop guards, budgets, circuit breakers · ✅ manual-reply detection and cancellation · ✅ provenance (human/ai/ai_removed) · ✅ retrieval voice learning + one-step corrections · ✅ emergency stop · ✅ complete DM exclusion

## Phase 4 — Media & content intelligence
✅ folder watcher (watchdog + scans, stability, duplicates, removable drives) · ✅ FFprobe/FFmpeg/OpenCV/NumPy analysis (hook, strongest moments, cuts, shake, exposure, audio) · ✅ covers with crop previews · 🟡 vehicle recognition (needs vision AI + consent) · ✅ verified corrections · ✅ captions in the owner format · ✅ Content DNA · ✅ Publish Next with estimates

## Phase 5 — Growth intelligence
✅ Viral Radar + Second Wave · ✅ audience request clustering · ✅ follower conversion (attribution only when Instagram provides it) · ✅ trend feeds (🟡 Audio API) · ✅ competitors via Business Discovery · ✅ posting-time heatmap · ✅ experiments (controlled vs observational)

## Phase 6 — Advanced production
✅ edit previews (FFmpeg, OTIO) · ✅ calendar (day/week/month, drag & drop, stages, draft plans) · ✅ Trial Reels tracking + publishing gate · ✅ shooting planner · ✅ sponsorships + PDF/CSV reports · ✅ publishing modes A/B/C (resumable upload) · ⬜ partnership label parameter

## Phase 7 — Hardening
✅ 76 automated tests (unit, integration, acceptance, mocked API contract, security) · ✅ Playwright UI check (32 routes, desktop, RTL, iPhone) · ✅ sidecar + shell builds on Linux · 🟡 native installers via CI · ✅ documentation set
