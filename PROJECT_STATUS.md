# Project status — 2026-12-25

## Now (2026-12-25)
- **Plate button** (`studio/plate.py`, `pages/Desk.tsx`) and **his own long videos to YouTube** (`crosspost/own.py`, `POST /api/crosspost/youtube/own`) approved and running (2.0.47.49); five 8K videos uploaded. His exports appear on his Desktop (read only); a finished one is copied into Movies/AK Studio/YouTube and goes up from there.
- **Photos page** (`studio/photos.py`, `api/routes_photos.py`, `pages/Photos.tsx`) sent to the Developer page; the first photo post is prepared. Not tried on the real Instagram yet (Meta and the link are mocked in tests).
- 13 approved Reels, one every two days at 19:00 from 25 Dec. After each upload: location and 5 Collab partners by hand in Instagram.
- Instagram views are lower than before the app; report sent to Instagram on 25 Dec, comments and likes stay at the light level.

## Now (2026-12-22)
`akgs/office/` (central AI, director, memory, approvals, research) is built and tested with a mocked AI; it reaches the Mac through the Developer page. Newest owner rule: nothing is published, sent or changed without his approval, YouTube edits included.

Daily Instagram Reel, automatic YouTube line, duplicate detection and the "Titanium" interface are built and tested; they reach the Mac through
the Developer page (one approval). Owner's rules: Instagram = real footage only and his approval for every video; YouTube = everything, by
itself; text only in the first seconds. Photo tags on old posts are not available from the API, so only caption credits are learned.

## Summary
The application is built end to end: backend service, 24-agent scheduler, web/PWA UI, desktop shell and sidecar, CI and release workflows, and documentation. 105 automated tests (CI for 2.0.7) on Windows, macOS and Linux (GitHub Actions), run against a **mocked** Meta API with real media processing. The UI was verified in a real browser. A Linux `.deb` was built to validate packaging.

**Not yet done:** connecting the real @Akhuzai account, and trying the installers by hand on a real PC/Mac. The `.exe` and both `.dmg` files are built and smoke-tested on GitHub Actions.

## Completed
See IMPLEMENTATION_PLAN.md (phases 1–7). Highlights:
- Policy engine with permanent DM exclusion. Autonomy matrix enforced in code and per agent.
- Official Graph API client, OAuth (both login types), capability matrix, sync, adaptive polling, insights checkpoints with N/A semantics.
- Comment engine: understanding → decision → QC → idempotent actions → guarded executor. Owner-reply learning, corrections, emergency stop.
- Media pipeline: watcher, FFmpeg/OpenCV analysis, covers, edit previews, recognition with verified corrections.
- Intelligence: viral radar, second wave, DNA, fatigue, conversion, posting times, publish next, captions, requests, strategy versions, plans, experiments, trends, competitors, events, sponsors, reports, grounded chat.
- Backups with verified restore and migration bundles. Webhook relay. LAN, QR, mDNS and HTTPS.

## Current task (handoff)
2026-12-22 (branch agent/rescue, not merged): **Rescue edits** (`studio/rescue.py`, `/api/studio/rescue`): new edits of strong Reels whose Short got < 50 views; backend only, no UI. Not tried on his real Reels yet. See CHANGELOG.

2026-12-21 (branch agent/editor): **Video editor** (`akgs/studio/`, agent `editor`, `/api/studio`) built and tested; no UI yet. Publishing of recuts is OFF by default (`studio.auto_publish_recuts`). See CHANGELOG.

2026-12-21: **Long-video factory v2** on branch agent/factory (backend only, not merged yet): themed 8-12 min landscape YouTube videos from his own Reels, Tue + Fri 18:00 Bahrain, rotation starting with Porsche GT / Ferrari / Lamborghini / GT-R / flames; QC before upload; thumbnails.set (refusal tolerated). Needs a UI card on the Cross-post page (GET /api/crosspost/youtube/long, POST /youtube/long/settings, POST /youtube/compilation {theme}). See CHANGELOG.

2026-12-21: **Cross-post** (Instagram -> YouTube Shorts + TikTok) built and proposed through the Developer page (11 backend files + UI bundle v3-crosspost), waiting for the owner's Approve. After approval: connect YouTube (owner's Google Cloud project, OAuth client "Desktop app", consent screen set to In production so tokens do not expire after 7 days), then decide TikTok route (own TikTok developer app -> inbox, needs TikTok app review to leave sandbox; or Upload-Post paid plan for public posting). The same day the owner asked for ways to earn from the account; research and a money plan were prepared in chat (nothing sent in his name without his word).

2026-12-17: **2.0.30** — fixes the Anthropic 400 on `image_analysis` (post-brief schema lacked `additionalProperties:false`; the provider now makes every object schema strict). Versions 2.0.11 to 2.0.29 are described in CHANGELOG.md, which is current; this file is behind for those. Live state on 16-17 Dec: comments backlog done, limits 40 replies/h and 300/day, Anthropic credit balance was $0.37 (owner tops it up), views dropped after 11 Dec with no proof the app caused it, Studio has one video waiting for approval.

2026-11-30: **2.0.10** released (2.0.8 job recovery at start, 2.0.9 deleted-post fix plus Setup in the sidebar, 2.0.10 replies that read the comment first plus a smart model). Before that, on 2026-11-28 16:40 (Bahrain), **2.0.7** was installed on the owner's Mac and running normally (see TEST_RESULTS 2.0.7). Windows 2.0.7 installer: run 46149317318, artifact 15265072855.

Open items:
- 119 comments are in "needs you", mostly questions that need a verified fact (camera, car). The owner can add per-post facts (Reels > post > Verified facts) to unlock automatic answers.
- Likes are sent before replies in the executor queue, so replies wait behind a large like backlog. Consider interleaving.
- The AI budget is $1/day, $5/month (the owner's credit).

### Earlier
2026-11-28 16:10 (Bahrain), **2.0.6** built for macOS (run 46147772007); the Windows build is running (run 46148397948). The owner reported:
- the app was stuck on "loading", and most agents failed (root cause: SQLite write lock held during long jobs; fixed, plus the shell watchdog);
- he wants every comment liked and replied to, including emoji, GIF and Arabic praise (reply-to-all mode; spam replies follow his knowledge file and stay off by default, with a toggle);
- he wants a permanent knowledge base with his personality and example replies (Brand Voice > Knowledge base; his file lives in the chat upload `11ecd7bd-attachment.txt`);
- chat that can do and stop things (commands and buttons);
- a refresh button showing the last update (top bar);
- more security (lockout, new-device alerts, 0700 data folder, masked logs);
- he doesn't want to pay Instagram (the Meta API is free; costs shown are Claude API costs from his $5 credit).

After he installs 2.0.6:
1. import his knowledge file;
2. set budgets to $0.5/day and $5/month, and routing to Sonnet/Haiku (Opus was costly);
3. run catch-up for 48 h;
4. check AI test endpoints, Comments, Account Health > Recent problems.

The built-in browser must use http://127.0.0.1:8765; LAN IPs need a site approval there.

### Earlier
2026-11-28 11:20 (Bahrain), **2.0.5**: after installing 2.0.4, the owner asked to check everything again, like and reply to yesterday's comments, check comments every minute, and add AI.
- Live 2.0.4 check: all 48 UI read endpoints return 200 in under 3 s. 30-day views come from Instagram's own total. Comment counts match for recent posts.
- Found and fixed in 2.0.5: the analyses were empty for an imported history, so they now fall back to 30+ day-old posts. Possible trials are kept out of baselines. Old posts' counts were frozen, so there is now a daily refresh. Uncounted days showed as 0. The follows/unfollows total was missing.
- Owner requests: comment catch-up (48 h) and one-minute checks. The live schedule was already switched to 60 s through the API.
- AI: the owner chose Claude. He creates the API key himself and pastes it in Setup step 4. Then test `/api/ai/test/comment_reply`, run `POST /api/comments/catch-up {"hours":48}`, and watch the first likes/replies (the `comment_likes` capability becomes "authorized" after the first successful like).

### Earlier
2026-11-28 10:50 (Bahrain), **2.0.4**: the owner checked the numbers on the live account and reported "Account views: 1.6M is not right", the other data missing, and asked to verify comments, likes, and regular posts vs Trial Reels, and then every number. What was checked against the live app and Meta's docs, and fixed (details in CHANGELOG 2.0.4):
- Account totals now come from exact since/until windows (24h/7/14/30 days). The old value was Meta's short default window.
- Views at equal age, metric units, and the follower_count / profile_links_taps / follows_and_unfollows definitions are corrected.
- Comments: the live app had 836 comments stored, all "historical" (comments_count across the 200 posts = 8,758; the sweep is still paging through them). Comments written after connecting were wrongly treated as history, so the app had nothing to like or reply to. Fixed. Like/unlike/reply calls match Meta's reference; the `comment_likes` capability stays "unverified" until the first live like succeeds.
- Trial Reels: Meta exposes no read flag. The app uses confirmed trials (published by the app, or marked by the owner) plus "possible" trials (`is_shared_to_feed=false`) for the owner to confirm.
Next: CI and the Apple Silicon build for 2.0.4 → owner installs → run `ig_account_snapshot`, then compare Analytics with Instagram's Professional dashboard (30 days), confirm a new comment gets liked/replied, and have the owner confirm the possible Trial Reels.

### Earlier
2026-11-28 10:15 (Bahrain): **@akhuzai is connected** (2.0.2 on the owner's M1 Mac, Facebook Login). The connection had failed silently at first: @akhuzai was not linked to any Facebook Page, so `/me/accounts` had no `instagram_business_account`. Fix, done with the owner: a new Facebook Page **"Akhuzai"** (Page asset <page id>) was created and @akhuzai (IG user 17840000000000000) linked to it. The authorization shares only that Page (Super Tuner © was left out, since its Page holds @super_tuner). Granted: all 8 requested scopes plus public_profile, none declined. The historical sync started (50 posts queued for metrics and analysis, no errors at first check). Note: the Claude built-in browser blocks Facebook's script redirect to `http://localhost`, but normal browsers follow it.
To do next (small): show the last OAuth failure reason in Setup step 3, and keep "Start autonomous operation" disabled until Instagram is connected (today it could be pressed with no account).

2026-11-28 (later): the owner installed the Apple Silicon DMG on his M1 Mac, and it works. With the owner, a Meta app was created in the built-in browser: **"AK Growth Studio", App ID 1234567890123456**, Business type, Development mode. It has the Instagram product (API setup with Facebook Login) and Facebook Login for Business, with redirect URI `https://127.0.0.1:8765/api/ig/oauth/callback`. All needed permissions, including `instagram_manage_engagement` for comment likes, show Standard access, which is enough for the owner's own account. Meta now labels the Facebook-Login setup as legacy and recommends a new "API setup with Unified login", which the app does not support yet. Version 2.0.1 was built (QR phone sign-in, readable errors, startup screen). The owner then reported three problems: Save looked like it did nothing, Authorize did nothing in the desktop window, and the phone got "URL blocked" (its redirect was not whitelisted). 2.0.2 fixes all three (see CHANGELOG). Next: the owner installs 2.0.2, pastes the App Secret in Setup step 2, presses Save, then step 3 Authorize on the Mac.

2026-11-28: the code is on GitHub (`akhuzai/ak-growth-studio`, branch `main`). CI passes on Ubuntu, Windows and macOS (77 tests). **Release installers** run 46077174660 built all three installers, and each passed its install/launch smoke test:
`AK-Growth-Studio-Windows-x64-Setup.exe`, `AK-Growth-Studio-macOS-AppleSilicon.dmg`, `AK-Growth-Studio-macOS-Intel.dmg`. They are workflow artifacts until 2027-02-25. Get them at https://github.com/akhuzai/ak-growth-studio/actions/runs/46077174660.

Bugs the first real runs found and fixed (see CHANGELOG): DB migration crash on every Windows path and on macOS `Application Support` (**the earlier cross-built EXE has this bug, so don't use it**); empty Apple secrets broke Mac bundling; OpenSSL clash in the Intel-Mac sidecar; retired macOS runners; broken FFmpeg setup action.

Remaining:
1. Create the GitHub Release. The owner does this on github.com (this session's proxy refused the tag push): Releases → *Draft a new release* → tag `v2.0.0` (create on publish, target `main`) → Publish. The tag push re-runs **Release installers**, and its `release` job attaches the three files to that release.
2. Install on a real Windows 10/11 PC and verify: install, tray, http://127.0.0.1:8765, DB in %LOCALAPPDATA%\AKGrowthStudio, restart, uninstall. Do the same on a Mac if one is available.
3. Connect @Akhuzai (below).

## Next steps (in order)
1. Create the v2.0.0 Release (above) and install on the real PC.
2. Create the Meta app (docs/INSTAGRAM_AUTH.md) and connect @Akhuzai.
3. Watch Account Health → Capability matrix on the first day, and confirm the comment-like endpoint and metric availability (KNOWN_LIMITATIONS.md).
4. Add verified facts per post (camera/mount/location) for recent Reels, so replies and captions can use them.
5. Pick items from TODO.md.

## Blockers
- Live verification needs the owner's Meta App ID/Secret and OAuth approval (only the owner can provide these).
- `developers.facebook.com` was unreachable from the build environment, so some 2026 API details are marked ⚠ in API_CAPABILITIES.md.

## How to run
See CLAUDE.md → Commands.

- 2026-12-17: 2.0.31 fixes the Studio card form reset and bare "HTTP 400" publish errors. A publish attempt at 01:21 Bahrain failed with HTTP 400 and the reason was not recorded; retry it from Studio to see the real message.

- 2026-12-17: 2.0.32 adds the live upload progress bar (ig/publish.PROGRESS -> company.progress).

- 2026-12-17: 2.0.33 syncs failed uploads on board load. Open: real cause of the original HTTP 400 still unknown until a retry shows the new error text.

- 2026-12-17: 2.0.34. Studio video 818846885 was approved as a Trial Reel on 12-16 while publishing.trial_reels_allowed is off, so it never uploaded. The HTTP 400 was a separate Publish Next attempt (item 2); real cause still unknown.

- 2026-12-17: 2.0.35 makes an Instagram-ready copy for files over the API limits (real HTTP 400 "Request processing failed" came from 2160px/323-509 MB files). Owner chose this over manual posting.

- 2.0.36: upload copy is clean MP4 (QuickTime files re-wrapped); Instagram container status shown on rejection. Needs live confirmation.
- 2.0.37: long rupload timeout, no blind re-upload. Needs live confirmation.
- 2.0.38: Trial Reels blocked in the API path (Instagram ignored trial_params on resumable upload, live-verified by the owner). Trial must be posted from the Instagram app.

- 2.0.39: no-AI fallback never posts words (live incident: off-topic old reply posted while AI credit was out). Build pending.

- 2.0.41: page-by-page fixes (see CHANGELOG). Hot patches for the backend part were proposed on the Developer page; the installer carries the same plus the UI changes.
- 2.0.42: emoji-first replies, like after every reply, like sweep, and the Like scan button on the comments page (installer; backend part already active as hot patches).
- 2.0.43: UI bundles through the Developer page (no installer for interface changes after this one). Needs this installer once.
- 2.0.40: Developer page / hot patches (backend only). Not yet exercised on the real packaged app: verify the akgs_src copy and the overlay import in the PyInstaller build after install.

- Live Dashboard page + /api/comments/progress shipped as hot patch + UI bundle `live-dashboard`. Likes ceiling 3000 in policy.py waits for the next installer.

- 2.0.44 installer: live dashboard v2 + httpx fix for UI-bundle download + likes ceiling 3000. UI bundle `live-dashboard` is repacked for the sidebar page (propose-ui works only after 2.0.44 is installed).

- 2026-12-20 v3: comment brain (think before replying, self-check, learning, teach me, pulse, smart like pacing) as 15
  backend proposals + new "Pit wall" interface as UI bundle `v3-pit-wall`, all on the Developer page waiting for the
  owner's "Approve all". Protected files untouched. Next installer must include them (a new version retires patches).
  Later: caption polls / comment prompts and the paid-partnership label (Facebook login only), outcome-weighted
  example retrieval.

- 2026-12-21 branch agent/inventory: YouTube channel inventory + duplicate protection (backfill can be switched back on
  after the first full channel read), YouTube Analytics / YPP progress (owner must reconnect YouTube once for the
  analytics scope), Content Resurrection v1 for the 266 long raw sessions first (Apply button; auto switch off by
  default), playlists per session date, "Full session" links on Shorts. 231 tests. Waiting for the integrator's merge
  and a UI (endpoints listed in CHANGELOG / the branch report).
