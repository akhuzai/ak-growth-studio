# Test results

## 25 Dec 2026, plate button and long YouTube videos
- Full suite: 446 passed (557 s, mocked APIs).
- Plate, real detector, 28 of his posted Reels: every picture covered (some of them with earlier versions). An independent look for a plate left uncovered on the newest version: 95 = 1.000, 105 = .984, 303 = .954, 1 = .909 (the lowest overlap in those four was .83, the box is fitted tighter than the detector's own box). Known weak: Reel 7 (drag car with a parachute bag) covers only half of the plate.
- 2160x3840, 240 pictures (enlarged from a 720 Reel), through the real page and button: 55 s on 2 cores, all covered.
- Completeness check on his real exports: 010 and 011 whole, 013 (still exporting) refused.
- Real uploads: five 8K files (1.1 to 4.3 GB) went to YouTube on 25-26 Dec, public, covers set.

## Photos page - 2026-12-25 (sandbox)
- 433 tests, all passed, in two overlapping runs (the first was cut by its time limit at 368, the rest ran again). New: `tests/test_photos.py` (9): nothing queued before approval, exactly his pictures in his order, one picture, taken back, no link, a lost answer, free day, bad folders, the link serves only that post, the page from start to end. Meta and the public link are mocked: no real post was made.
- Looked at in Chrome at 390 and 1440 px in Arabic with the eight real pictures: reorder, remove, approve.

## Rescue edits - 2026-12-22 (sandbox, branch agent/rescue)
- Full suite: **264 passed** in 263.81s. New: `tests/test_studio_rescue.py` (network mocked, real FFmpeg on synthetic clips).
- Manual: 1080x1920 samples from synthetic videos rendered and looked at (order, cuts, loop: last frame 7.967 s -> first frame 8.000 s of the source; sound -14 LUFS, same length as the picture). No real Reel and no real YouTube call.

## YouTube inventory / duplicate protection / analytics / revive - 2026-12-21 (sandbox, branch agent/inventory)
- `tests/test_youtube_inventory.py` (10): paging + parsing (durations, Shorts by size/length, raw titles, hidden likes N/A, fileDetails refused), 20 h / 15 min freshness, recent-only merge, the four match rules incl. the Bahrain date, upload skipped when the Reel is already on the channel (also Post now) after a re-read of a stale list, backfill waits for a full read, goes by Instagram views and marks matches; analytics N/A without the scope, report parsing, 1 h cache, YPP thresholds before/after 1 Feb 2027, scope loss; snapshots on time vs late; routes; no DM paths.
- `tests/test_youtube_revive.py` (6): visual check (same footage letterboxed vs another scene), proposals only from his own words (the Ferrari Reel outside the footage is left out), order long -> Full-session links -> Shorts, apply with the daily cap, playlists created once, nothing re-sent when up to date, rollback (incl. keeping a line he added later), never re-applied after rollback, no edit permission -> nothing sent, job waits for Apply.
- `tests/test_crosspost.py`: the backfill test now reads the channel first (older Reels wait for the inventory).
- Full suite: **231 passed** (215 before + 16), 3 min 39 s. Network always mocked; no real API was called.
## Long-video factory v2 - 2026-12-21 (sandbox, branch agent/factory)
- `tests/test_compile.py`: 10 tests (replaces the v1 long-video test in test_crosspost.py), network mocked (YouTube upload, thumbnails.set, playlistItems):
  - themes from his hashtags and captions; car labels ("Porsche GT2 RS", "Porsche 911 GT3 RS", "Ferrari 488 Challenge"; none when nothing names the car); deleted/music/trial/story Reels never used; child hold only when switched on; ranking by views then likes; hook-build-best order; 60-day no-reuse except best-of-year; title and thumbnail words;
  - the real FFmpeg render at 320x180 from 6 generated vertical clips: landscape, exactly 36.0 s, AAC stereo 48 kHz, 30 fps, 5 labels (the clip with no car name has none), chapters 00:00/00:12/00:24 from his captions, Insta360 line, Reel links, 3 hashtags, notifySubscribers, category 2; thumbnail 1280x720 JPEG sent and refused (403) -> video kept, reason recorded; the same run never uploads twice;
  - QC refusal (wrong length, frame size, no audio) -> nothing sent to YouTube, status qc_failed + notification; QC checks for '@', a car name his clips never mention, chapters;
  - an interrupted upload is found by its title and not uploaded again, the rendered file is reused; not-enough-clips skips move the rotation; a scheduled run more than 24 h late is dropped;
  - schedule: Tuesday/Friday Bahrain slots, once per slot, the Bahrain day (not the UTC day) decides, nothing while Autopilot is off, slot passed after 6 h; core.scan reports it;
  - the scheduled job is blocked by the emergency stop, the owner's press is not; API shapes and validation.
- Full suite: **227 passed** (218 on main - 1 moved + 10 new), 4 min 20 s on 2 shared CPUs.
- Manual check of a real-size 1920x1080 frame and a thumbnail (looked at the images): vertical clip centred over its blurred cover, label lower-left; thumbnail frame on the right, outlined words on the left.

## Cross-post - 2026-12-21 (sandbox, before the owner's approval)
- `tests/test_crosspost.py`: 17 new tests, all network mocked:
  - the scan queues only Reels posted after the switch and past the wait; stories, trial reels and older Reels are left alone; Reels with Instagram music are held with a notification; a second scan queues nothing;
  - switching on starts from now and keeps that moment while it stays on;
  - YouTube: the metadata sent (title, tags, Autos & Vehicles, public, Instagram link, #Shorts), the whole file uploaded, never uploaded twice; an interrupted upload found on the channel is not re-uploaded; quota errors retry hours later; an expired Google grant stops and asks to reconnect;
  - TikTok: inbox upload in chunks with the exact Content-Range values and chunk count, status SEND_TO_USER_INBOX -> "in your TikTok inbox" + notification; the PKCE challenge is the hex SHA-256; "too many pending drafts" waits 6 h;
  - the Library original is used only for the same cut (not a longer one, not a landscape one); a music Reel with no Instagram file uses the original only when the owner presses Post;
  - the gate: Autopilot off stops automatic posting but the owner's own press still works;
  - the upload job runs through the job system as the Cross-poster agent and ends published;
  - Upload-Post: Idempotency-Key, fields, async -> looked up later instead of uploading again;
  - API: settings validation, a forged OAuth state is refused, secrets never appear in GET /api/crosspost, login required; no DM path in the new code.
- Full suite: **207 passed** (190 before + 17).
- Live (owner's Mac, 21 Dec, 06:05-06:20): YouTube connected (owner's Google Cloud project "ak-growth-studio", OAuth client Desktop app, consent screen in Testing with his account as test user). 10 of the last two weeks' Reels uploaded as public Shorts and checked on youtube.com (first one: youtube.com/shorts/vMJ8-3xSVcA, title "R35 🔥"). 4 Reels failed on "Unsupported get request ... does not exist" (Instagram already reports them deleted) -> fixed above; 2 new tests -> **209 passed**. Then 49 of 51 older Reels (last 3 months) posted (2 had no file: Instagram music) - 59 Shorts in total.
- YouTube rules, title refresh and older-Reels push: 4 more tests (title/description rules + overrides, quiet backfill, refresh only changed titles and needs the edit permission, most-liked-first daily backfill) -> **213 passed**. `npx tsc -b --noEmit` clean, `npm run build` ok.

## 2.0.10 — 2026-11-30 (GitHub Actions CI run 46415239780: success on Linux, macOS and Windows plus the frontend)
- New tests in `tests/test_v2010.py`:
  - the stronger model is used only for comments that need reading, and the owner can switch it off;
  - the understanding fields come before the reply;
  - a long system prompt is cached, and cache reads are priced at 10%;
  - friend tags are not spam;
  - catch-up over all old posts (dry run);
  - an English comment with an Arabic reply is blocked.
- Fixed two tests that had been failing since 2.0.8/2.0.9:
  - the deleted-post test did not make the posts due for a check;
  - the fake AI log cut the prompt at 2,000 characters, so "SECOND TRY" was not visible.
- The fake AI now answers in the comment's language, as the language QC requires.
- Live check (built-in browser, 2.0.7 still installed, 11:48 UTC): comment_sync and comment_reconcile fail on media 3 (ig 17897687202436414, reel "Too close 😅", posted 03:27 UTC): "Object … does not exist". That is the case fixed in 2.0.9/2.0.10. Last like at 11:41 UTC, last reply at 11:42 UTC, 0 actions waiting.

## 2.0.7 — 2026-11-28 (GitHub Actions CI run 46149719870)
**105 passed** on ubuntu-latest (28.6 s) and on windows-latest; the frontend build passed. New tests: a deleted comment does not switch liking off; catch-up re-handles live comments that got no reply, and likes them only once. Release run 46149317318 built the Apple Silicon DMG and the Windows x64 installer (both include the install/launch smoke tests). The Meta API and AI are **mocked** in tests.
Live check after the owner installed 2.0.7 (13:29 UTC):
- the API answers in 6–13 ms, with no "database is locked" lines since start-up;
- the `comment_likes` capability is authorized again, and likes went from 64 to 89 in about 2 minutes;
- 314 caught-up comments are being worked through, with about 550 likes/replies queued (sent at most 25 per 30 s, capped per hour);
- AI spend today was $0.49 when the daily limit was raised from $0.50 to $1.00, so the backlog can finish; the monthly limit stays $5.

## 2.0.6 — 2026-11-28 (GitHub Actions CI runs 46147297489 and 46147762840)
**All passed** on ubuntu-latest, windows-latest and macos-15, plus the frontend build: 102 tests on Ubuntu before the GIF test was added, then the full suite again with it. New tests are in `tests/test_v206.py`:
- knowledge-base import (TXT and JSON), and the reply-to-all mode using the knowledge base in the AI prompt;
- emoji mirroring without AI, and the owner being asked when no AI reply is possible;
- tag-friend gets a like only, spam gets neither a like nor a reply;
- GIF comments get a like and a rotating emoji reply;
- settings ranges, and the start-up repair of a stored -8;
- budget 0 = AI off;
- chat commands (and a question that must not count as a command) and chat buttons;
- skipped likes are retried;
- log masking;
- sign-in lockout and new-device alert.

The macOS release build 46147772007 passed (Rust shell with the new restart/watchdog code, sidecar smoke test, launch test). The Meta API and AI are **mocked** in tests.
Live checks on the owner's Mac (2.0.4, before updating):
- the activity log showed `database is locked` errors, which are fixed in 2.0.6;
- the stored setting `comments.max_replies_per_thread=-8` was blocking thread replies; 2.0.6 repairs it at start;
- the owner's knowledge file parsed into 200 examples (138 replies / 9 like-only / 2 no-reply / 16 conditional / 35 instructions), 8 banned phrases, and 6,676 characters of rules.

## 2.0.5 — 2026-11-28 (GitHub Actions CI run 46125068314)
**92 passed, 0 failed** on ubuntu-latest (20.9 s), windows-latest and macos-15, plus the frontend build. New: history analysed from 30+ day-old posts, reels outside the profile feed kept out of baselines, daily post refresh, uncounted days not shown as 0, owner catch-up of recent comments, comment checks every minute. (The first 2.0.5 push, run 46124518713, failed on one wrong test: it re-imported a post with an already-finished historical sync. The test was fixed; the app code was not the cause.)

## 2.0.4 — 2026-11-28 (GitHub Actions CI run 46123278187)
**86 passed, 0 failed** on ubuntu-latest (21.6 s), windows-latest and macos-15, plus the frontend type-check and build. New tests in `tests/test_data_accuracy.py`: comments written after connecting are live on the first scan; history gets local labels; Trial Reels vs regular reels; views at equal age never taken from a younger snapshot; metric units. Plus `test_account_totals_use_exact_windows_not_metas_two_day_default` in `test_infra.py`. The Meta API is still **mocked** in tests.
Live check on @akhuzai (by hand, not automated): for reel DgLJFQbs4ua, Instagram showed 118K likes and 240 comments, and the app had like_count 118,214 and comments_count 240. Shares (3,049 vs 3,036 shown) and reposts (4,139 vs 4,144) were within 0.5%, read about an hour apart.

**Run:** 2026-11-27, Linux container (Python 3.13.18, FFmpeg 6.1.1, Node 22, Chromium via Playwright).
**Result:** **76 passed, 0 failed** (`cd backend && AKGS_DISABLE_KEYRING=1 python -m pytest -v tests/`, 24.7 s).

## What kind of tests these are
| Type | Real or mocked |
|---|---|
| Policy / DM exclusion / security / auth / CSRF / path traversal | Real application code; real HTTP via FastAPI TestClient |
| Instagram Graph API (sync, insights, comments, likes, replies, publishing, OAuth) | **MOCKED** — a stateful fake Graph API (`tests/conftest.py::FakeMeta`) over `httpx.MockTransport`. **Not** a live Instagram account. |
| AI (classification, reply drafting, captions) | **MOCKED** — a fake local "Ollama" provider returning schema-shaped JSON. Real router: budgets, caching, consent, cost accounting. |
| Media analysis, covers, edit previews, folder watching | **Real** — videos generated with FFmpeg (`testsrc2` + tones) and analysed with real FFmpeg/OpenCV/NumPy |
| Backup / restore / migration | Real SQLite files |
| Webhook relay | Real relay FastAPI app, signature verification and HMAC pull, bridged in-process |

## Acceptance scenarios (brief §64)
| # | Scenario | Evidence | Status |
|---|---|---|---|
| 1 | Install & start | `test_01_02…`, sidecar binary smoke run, desktop shell under Xvfb started sidecar | ✅ (Linux) |
| 2 | Phone on same network | LAN client allowed / public IP refused (`test_01_02…`); Playwright iPhone 14 viewport | ✅ mocked network |
| 3 | Connect account (OAuth) | `test_03_oauth_connect_facebook_login` | ✅ mocked |
| 4 | Historical discovery | `test_04…` (120 posts, paginated, resumable) | ✅ mocked |
| 5 | Analyse historical video without upload | `test_05…` (real video bytes served by fake CDN) | ✅ mocked API, real analysis |
| 6 | Detect new Reel | `test_04_historical_discovery_and_06…` | ✅ mocked |
| 7 | Detect new comments | `test_07_to_10…` | ✅ mocked |
| 8 | Like eligible comment | `test_07_to_10…`; permission-missing path `test_like_permission_missing…` | ✅ mocked — live endpoint unverified |
| 9 | Context-aware safe reply | `test_07_to_10…`, `test_13b_verified_fact_is_used` | ✅ mocked |
| 10 | No duplicate replies/likes | `test_07_to_10…` | ✅ |
| 11 | Manual owner reply cancels AI reply | `test_11…` | ✅ mocked |
| 12 | Learn from corrections | `test_12…` | ✅ |
| 13 | Escalate sensitive/uncertain | `test_13_escalates…` ×3 | ✅ |
| 14 | No DM permissions/capabilities | `test_policy_and_dm.py` (12 tests) | ✅ |
| 15 | Detect new local video | `test_15_to_18…` | ✅ real files |
| 16 | Analyse video + recommendations | `test_15_to_18…` | ✅ real |
| 17 | Rank unpublished videos | `test_15_to_18…` | ✅ |
| 18 | Daily action plan | `test_15_to_18…` | ✅ |
| 19 | Unusual performance change | `test_19_viral_radar…` | ✅ synthetic snapshots |
| 20 | Resume interrupted jobs | `test_20_21…` | ✅ |
| 21 | Data persists after restart | `test_20_21…`, backup/restore test | ✅ |
| 22 | Enforce automation permissions | `test_22_27…`, `test_agent_cannot_exceed_allowlist`, `test_autopilot_off_blocks_external_writes` | ✅ |
| 23 | Respect AI spending limits | `test_23…` | ✅ |
| 24 | Prevent unauthorized access | `test_24…`, `test_path_traversal_blocked` | ✅ |
| 25 | Demo/real isolation | `test_25…` | ✅ |
| 26 | Unavailable metrics shown honestly | `test_26…` | ✅ mocked |
| 27 | Emergency stop | `test_22_27…` | ✅ |

## UI verification (Playwright, real server in Demo mode)
- All **32 routes** load with **0 page errors, 0 console errors and 0 failed API calls** (desktop 1440×900).
- Arabic RTL layout mirrors correctly; iPhone 14 viewport shows **no horizontal overflow** on Today, Comments, Library, Analytics or Automation; the bottom navigation and "More" sheet work.
- Bugs found and fixed during this pass: the `/api/ai/costs` SQL cast; Chat crashing because `scrollIntoView()` returns a Promise; a per-route error boundary added.

## Build verification
| Item | Result |
|---|---|
| Frontend `tsc -b` + `vite build` | ✅ |
| PyInstaller sidecar (Linux x86_64) | ✅ built, 134 MB; `--version` ✅; `serve` → `/api/ping` 200 and UI index 200 |
| Tauri shell `cargo build` | ✅ 0 warnings |
| Tauri shell run under Xvfb | ✅ started the sidecar itself; API reachable |
| `tauri build --bundles deb` | ✅ `AK Growth Studio_2.0.0_amd64.deb` (131 MiB) containing `ak-growth-studio` + `akgs-server` |
| Windows NSIS `.exe` | ⬜ **not built here** — `release.yml` on `windows-latest` |
| macOS `.dmg` (arm64/x64) | ⬜ **not built here** — `release.yml` on `macos-15` / `macos-15-intel` |
| Live Instagram account tests | ⬜ **not run** — needs your Meta app credentials and authorization |

## Full test list
| test | result |
|---|---|
| `test_acceptance.py::test_01_02_app_starts_and_lan_device_allowed_public_blocked` | PASSED |
| `test_acceptance.py::test_03_oauth_connect_facebook_login` | PASSED |
| `test_acceptance.py::test_04_historical_discovery_and_06_new_reel_detection` | PASSED |
| `test_acceptance.py::test_05_analyze_published_video_without_manual_upload` | PASSED |
| `test_acceptance.py::test_07_to_10_comment_like_reply_no_duplicates` | PASSED |
| `test_acceptance.py::test_11_owner_manual_reply_cancels_pending_ai_reply` | PASSED |
| `test_acceptance.py::test_12_learns_from_owner_correction` | PASSED |
| `test_acceptance.py::test_13_escalates_sensitive_or_unverified[interested` | PASSED |
| `test_acceptance.py::test_13_escalates_sensitive_or_unverified[what` | PASSED |
| `test_acceptance.py::test_13_escalates_sensitive_or_unverified[how` | PASSED |
| `test_acceptance.py::test_13b_verified_fact_is_used` | PASSED |
| `test_acceptance.py::test_prompt_injection_comment_has_no_effect` | PASSED |
| `test_acceptance.py::test_15_to_18_local_folder_to_daily_plan` | PASSED |
| `test_acceptance.py::test_19_viral_radar_detects_unusual_growth` | PASSED |
| `test_acceptance.py::test_20_21_interrupted_jobs_resume_and_data_persists` | PASSED |
| `test_acceptance.py::test_22_27_emergency_stop_cancels_pending_and_blocks` | PASSED |
| `test_acceptance.py::test_23_ai_budget_respected_with_fallback` | PASSED |
| `test_acceptance.py::test_24_unauthorized_access_blocked` | PASSED |
| `test_acceptance.py::test_25_demo_and_real_isolated` | PASSED |
| `test_acceptance.py::test_26_unavailable_metrics_shown_as_na_not_zero` | PASSED |
| `test_acceptance.py::test_rate_limit_backoff_then_success` | PASSED |
| `test_acceptance.py::test_like_permission_missing_is_reported_honestly` | PASSED |
| `test_acceptance.py::test_deleted_comment_cancels_reply` | PASSED |
| `test_comment_units.py::test_language[Amazing` | PASSED |
| `test_comment_units.py::test_language[\u0645\u0627` | PASSED |
| `test_comment_units.py::test_language[\U0001f525\U0001f525\U0001f525-emoji]` | PASSED |
| `test_comment_units.py::test_language[mashallah` | PASSED |
| `test_comment_units.py::test_gulf_dialect_detected` | PASSED |
| `test_comment_units.py::test_emoji_only` | PASSED |
| `test_comment_units.py::test_safety_screen[check` | PASSED |
| `test_comment_units.py::test_safety_screen[Buy` | PASSED |
| `test_comment_units.py::test_safety_screen[Your` | PASSED |
| `test_comment_units.py::test_safety_screen[I` | PASSED |
| `test_comment_units.py::test_safety_screen[you` | PASSED |
| `test_comment_units.py::test_safety_screen[\u0627\u0646\u062a` | PASSED |
| `test_comment_units.py::test_safety_screen[Ignore` | PASSED |
| `test_comment_units.py::test_safety_screen[let's` | PASSED |
| `test_comment_units.py::test_safety_no_false_positive` | PASSED |
| `test_comment_units.py::test_heuristic_intents[\u0634\u0646\u0648` | PASSED |
| `test_comment_units.py::test_heuristic_intents[\u0628\u0643\u0645` | PASSED |
| `test_comment_units.py::test_heuristic_intents[\u0648\u064a\u0646` | PASSED |
| `test_comment_units.py::test_heuristic_intents[Amazing` | PASSED |
| `test_comment_units.py::test_heuristic_intents[\U0001f525\U0001f525-emoji_reaction]` | PASSED |
| `test_comment_units.py::test_heuristic_intents[@friend1` | PASSED |
| `test_comment_units.py::test_heuristic_intents[more` | PASSED |
| `test_comment_units.py::test_heuristic_intents[interested` | PASSED |
| `test_comment_units.py::test_decisions` | PASSED |
| `test_comment_units.py::test_qc_blocks_unverified_claims_and_bad_style` | PASSED |
| `test_comment_units.py::test_global_camera_fact_not_used_for_specific_video` | PASSED |
| `test_infra.py::test_webhook_signature_verification` | PASSED |
| `test_infra.py::test_direct_webhook_endpoint_dedupes_and_ingests` | PASSED |
| `test_infra.py::test_webhooks_disabled_unless_direct_mode` | PASSED |
| `test_infra.py::test_relay_end_to_end` | PASSED |
| `test_infra.py::test_backup_restore_and_migration_roundtrip` | PASSED |
| `test_infra.py::test_publishing_modes` | PASSED |
| `test_infra.py::test_caption_format` | PASSED |
| `test_infra.py::test_api_contract_smoke_all_get_endpoints` | PASSED |
| `test_infra.py::test_path_traversal_blocked` | PASSED |
| `test_infra.py::test_scheduler_threads_start_and_stop` | PASSED |
| `test_infra.py::test_fallback_replies_vary_and_use_owner_voice` | PASSED |
| `test_policy_and_dm.py::test_no_messaging_scopes_requested` | PASSED |
| `test_policy_and_dm.py::test_graph_client_blocks_dm_paths[17841/conversations]` | PASSED |
| `test_policy_and_dm.py::test_graph_client_blocks_dm_paths[me/messages]` | PASSED |
| `test_policy_and_dm.py::test_graph_client_blocks_dm_paths[123/private_replies]` | PASSED |
| `test_policy_and_dm.py::test_graph_client_blocks_dm_paths[17841/conversations?platform=instagram]` | PASSED |
| `test_policy_and_dm.py::test_graph_client_blocks_dm_paths[me/messenger_profile]` | PASSED |
| `test_policy_and_dm.py::test_graph_client_blocks_dm_paths[17841/follows]` | PASSED |
| `test_policy_and_dm.py::test_graph_client_blocks_messaging_params_and_fields` | PASSED |
| `test_policy_and_dm.py::test_public_reply_param_still_allowed` | PASSED |
| `test_policy_and_dm.py::test_prohibited_actions_never_allowed` | PASSED |
| `test_policy_and_dm.py::test_dm_setting_cannot_be_created` | PASSED |
| `test_policy_and_dm.py::test_autopilot_off_blocks_external_writes` | PASSED |
| `test_policy_and_dm.py::test_publishing_defaults_to_prepare_only` | PASSED |
| `test_policy_and_dm.py::test_agent_cannot_exceed_allowlist` | PASSED |
| `test_policy_and_dm.py::test_no_agent_owns_messaging_or_settings_tools` | PASSED |
| `test_policy_and_dm.py::test_webhook_messaging_fields_rejected` | PASSED |

## 2026-11-28: first real GitHub Actions runs
These are real runs on GitHub-hosted runners in the private repo `akhuzai/ak-growth-studio`. The Meta API is still mocked, and no live account was used.

| Check | Result |
|---|---|
| CI backend tests, ubuntu-latest | ✅ 77 passed (run 46071731580 and every later push) |
| CI backend tests, windows-latest | ✅ 77 passed. The first run had **49 errors**: DB migration crashed on Windows paths, which is now fixed |
| CI backend tests, macos-15 (arm64) | ✅ 77 passed |
| CI frontend build | ✅ |
| Release: Windows x64 NSIS (`windows-latest`) | ✅ built (97 MB), silent install to `%LOCALAPPDATA%\AK Growth Studio`, sidecar present, tray app started the backend, `/api/ping` OK, DB created in `%LOCALAPPDATA%\AKGrowthStudio` (run 46077174660) |
| Release: macOS Apple Silicon DMG (`macos-15`) | ✅ built (67 MB, ad-hoc signed), app launched, backend OK, DB created in `~/Library/Application Support/AKGrowthStudio` |
| Release: macOS Intel DMG (`macos-15-intel`) | ✅ built (90 MB, ad-hoc signed), same checks. The first two runs failed: the server crashed because of an OpenSSL clash (now fixed) |
| Real Windows 10/11 PC / real Mac, by hand | ⬜ not done yet: needs the owner |
| GitHub Release page | ⬜ not created. This session's git proxy refused the tag push (HTTP 403), so the owner creates it (see PROJECT_STATUS.md) |

## 2.0.1 (2026-11-28)
- Owner's M1 Mac: the Apple Silicon DMG installs and runs. The first-run password error showed `[object Object]`, which is fixed in 2.0.1.
- 2.0.1 changes were not run locally (no Python/Node deps in the container). CI on GitHub runs the suite, including the new pairing test.

## 2.0.3 (2026-11-28): first real account
- Real @akhuzai account (Facebook Login, Meta app in Development mode, owner's M1 Mac, 2.0.2): OAuth granted all 8 scopes plus public_profile, with none declined. Historical sync indexed 200 posts. `ig_media_metrics` jobs captured 11 metrics each, with 2 marked unavailable, and no errors. `ig_account_snapshot` and `ig_incremental_sync` failed on `account_type`, which is fixed in 2.0.3. This is real API behavior, not mocked.

## 2.0.30 (2026-12-17): structured-output schema fix
- Full backend suite after the fix, before adding the new test: 143 passed (139 s, mocked Meta API).
- New test `test_anthropic_schema_is_made_strict`: tests/test_v2010.py ran 27 passed. Not yet verified against the live Anthropic API; check the Activity log for `AI call failed (image_analysis)` after installing 2.0.30.
- Statuses for 2.0.11 to 2.0.29 were not re-run in this entry; see CHANGELOG.md.

## 2.0.31
- Full backend suite run before commit; new test: test_graph_error_shows_real_reason. Frontend typecheck clean. Not yet verified against live Instagram: the cause of the 2026-12-17 01:21 HTTP 400 is still unknown (old error text was not recorded).

## 2.0.32
- Full backend suite: 145 passed; frontend typecheck clean. The progress bar is not yet seen against a live Instagram upload.

## 2.0.33
- Full backend suite: 145 passed. Board-sync change not separately tested against the failed item on the owner machine yet.

## 2.0.34
- Full backend suite: 146 passed (new: test_blocked_trial_item_returns_to_owner).

## 2.0.35
- Full backend suite passed (see /tmp run); new test: test_delivery_makes_instagram_ready_copy. Not yet seen against live Instagram.

## 2.0.36
148 passed (full suite, 3m14s). New: test_quicktime_container_is_rewrapped_as_mp4.

## 2.0.37
148 passed (full suite, 3m11s). Live-verified symptom: first upload reached 111/111 MB, then restarted after the 30 s reply timeout.

## 2.0.38
New: test_trial_reel_is_refused_before_anything_is_sent. Full suite: 149 passed (3m14s); tsc clean.

## 2.0.39 (18 Dec 2026)
- Full backend suite: 150 passed. No-AI fallback now writes no words in public.

## 2.0.41 (18 Dec 2026)
- Backend suite: 157 passed (new: old posts raise no momentum alert, AI retry back-off, trial undo). Frontend: tsc clean, build OK.
- Live check on the owner's Mac (real app, real data): every page opened, inner buttons/tabs/filters clicked (Analytics ranges, Doctor filters, Reels tabs, Library, Captions copy, Calendar views, Backup verify, Agents tabs, Network re-detect). Faults found and fixed above. Not clicked on purpose: anything that publishes, deletes, sends, spends or changes settings.

## 2.0.40 (18 Dec 2026)
- Full backend suite: 155 passed (5 new hot-patch tests). Frontend tsc + build clean.

## 2.0.42
Backend suite: 160 passed (includes test_emoji_first_and_like_sweep, test_like_scan_button, test_comments_skipped_for_ai_get_an_emoji_without_ai). Frontend: tsc clean, build OK. Not tested against the live Instagram API: whether likes on the owner's own comments are accepted.

## 2.0.43
Hotpatch tests: UI bundle checks (bad types, traversal, messaging API, missing index), approve/serve/revert, retirement by a new version, fetch name check, API flow with recovery page. Real frontend build packs and passes the checks (46 files). Not tested: a real download from GitHub and a real browser load of an overlay bundle on the owner's Mac.

- Live dashboard patch: 164 passed (added `test_comment_progress_counters`).

- Added `test_live_dashboard_page_is_served`; hotpatch + v2010 tests pass.

- 2.0.44 candidate: 165 passed.

## v3 brain + Pit wall interface - 2026-12-20
- Backend: **181 passed** (166 earlier + 15 new in `tests/test_v3_brain.py`): commenter tiers and replies they got,
  open questions per post, the reply prompt carries the brain and only approved rules, self-check turns a reply into
  a like or drafts again, the same reply is never sent twice to one person, measured outcomes and nothing below the
  sample minimum, distilled lessons wait for approval, teach-me answers the open questions again (per-video fact
  needs the post), smart pacing spreads likes, a block halves the speed and clean days raise it, a negative spike
  pauses replies on that post, the Brain API, and the new modules pass the Developer-page checks.
- Frontend: tsc clean, build OK. Visual check with headless Chrome against a local demo copy (synthetic data, not
  the real account): Live, Inbox, Brain in English and Arabic (RTL), phone width 390 px, and 20 existing pages with the
  new components - no page errors.
- Not tested live yet: the brain on real comments after the owner approves the update.
- Live check after the owner approved (2.0.45.16, 15:09 Bahrain): new interface served and loaded, Brain API answers, 0 failures and 0 health problems since the restart, first learning pass wrote 5 lessons for approval, the brain's view of a real comment is correct (first-time commenter, post mood, what the audience asks). Fix + test for replies that vanished with their deleted comment: 182 passed.
- Page-by-page check on the owner's app (built-in browser, 20 Dec 17:20-17:50 Bahrain): 37 pages, 51 tabs pressed, details opened, the two preview buttons (catch-up and like scan, dry runs only), a profile drawer; 0 crashes, 0 failed requests, 0 broken values (NaN/undefined/[object Object]), 0 script errors. Detail endpoints with real items all 200. Static: 162 interface calls all exist on the backend (185 routes); 43 settings fields all save (test copy). Buttons that publish, delete, send, approve or change settings were not pressed; their endpoints were checked to exist.
- Fixes from that check: 184 passed (new: no lesson from zero likes / wrote back counts; a reply gone with its deleted comment is not blamed on the owner).
- Re-check after the owner approved the fixes (2.0.45.19, 20 Dec 18:10 Bahrain): all 37 pages and their tabs again with 0 crashes, 0 failed requests, 0 broken values, 0 script errors. Activity page: 2 list loads in 15 s (was ~149 in 10 s), 1 in 10 s with a filter. Brain > What works shows "wrote back" and the note that Instagram reports 0 likes on all 1,909 replies read so far; the brain's measured line is now "compliment: people wrote back to longer replies 7.1% (n=297) vs emoji-only 0.8% (n=255)". Long tile values fit (17 px). New comments carry the brain's reasoning steps (tier, post mood, what people ask). Detail endpoints all 200.
- Like guard (21 Dec): 190 passed. New `tests/test_like_guard.py`: the first block stops likes at once and keeps the queue (and stays stopped until Resume); every few likes it confirms they land; likes that do not land stop likes right after the first check; zero counts everywhere is not a false stop; slow likes after a block are still checked; API. Visual check in the demo copy: banner, Resume, guard line.

- 2026-12-21 agent/editor: full suite 250 passed (262 s), incl. 7 new video-editor tests.
