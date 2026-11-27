# Project status — 2026-11-28

## Summary
The application is built end to end: backend service, 24-agent scheduler, web/PWA UI, desktop shell and sidecar, CI and release workflows, and documentation. 76 automated tests pass, run against a **mocked** Meta API with real media processing. The UI was verified in a real browser. A Linux `.deb` was built to validate packaging.

**Not yet done:** connecting the real @Akhuzai account, and building the Windows `.exe` and macOS `.dmg` (CI workflow ready; needs a GitHub remote).

## Completed
See IMPLEMENTATION_PLAN.md (phases 1–7). Highlights:
- Policy engine with permanent DM exclusion. Autonomy matrix enforced in code and per agent.
- Official Graph API client, OAuth (both login types), capability matrix, sync, adaptive polling, insights checkpoints with N/A semantics.
- Comment engine: understanding → decision → QC → idempotent actions → guarded executor. Owner-reply learning, corrections, emergency stop.
- Media pipeline: watcher, FFmpeg/OpenCV analysis, covers, edit previews, recognition with verified corrections.
- Intelligence: viral radar, second wave, DNA, fatigue, conversion, posting times, publish next, captions, requests, strategy versions, plans, experiments, trends, competitors, events, sponsors, reports, grounded chat.
- Backups with verified restore and migration bundles. Webhook relay. LAN, QR, mDNS and HTTPS.

## Current task (handoff)
Delivered: source ZIP and `AK-Growth-Studio-Windows-x64-Setup.exe`, cross-built on Linux with `scripts/build_windows_installer.sh`: NSIS installer with bundled CPython 3.12.10 (NuGet), win_amd64 wheels, FFmpeg 4.1/FFprobe 5.1 (npm) and the Tauri shell built for x86_64-pc-windows-gnu.
The installer has NOT been run on real Windows (Wine is broken in the build container). It is unsigned.

2026-11-28: the release workflow was fixed before the first push. GitHub retired `macos-13` (2025-12-04) and `macos-14` (2026-11-02), so the Mac jobs now run on `macos-15` (Apple Silicon) and `macos-15-intel`. CI uses `macos-15`. The Windows smoke test now looks in `%LOCALAPPDATA%\AK Growth Studio` (Tauri's currentUser install folder) and fails if the database is missing. Each job uploads its installer under its final name, and a tag push (`v*`) creates the GitHub Release automatically.
The GitHub repo `akhuzai/ak-growth-studio` exists but is still empty (checked 2026-11-28).

Remaining:
1. Push to the private GitHub repo `akhuzai/ak-growth-studio` (branch `main`), then push tag `v2.0.0`. That runs CI plus **Release installers**, which builds `AK-Growth-Studio-Windows-x64-Setup.exe`, `AK-Growth-Studio-macOS-AppleSilicon.dmg` and `AK-Growth-Studio-macOS-Intel.dmg`, runs install/launch smoke tests, and publishes the Release.
2. Fix anything the first workflow run reports.
3. Install the Windows EXE on a real Windows 10/11 PC and verify: install, tray, backend at http://127.0.0.1:8765, DB in %LOCALAPPDATA%\AKGrowthStudio, restart, uninstall.

## Next steps (in order)
1. Push to a GitHub repository and run **Release installers** to get the `.exe`/`.dmg` files.
2. Create the Meta app (docs/INSTAGRAM_AUTH.md) and connect @Akhuzai.
3. Watch Account Health → Capability matrix on the first day, and confirm the comment-like endpoint and metric availability (KNOWN_LIMITATIONS.md).
4. Add verified facts per post (camera/mount/location) for recent Reels, so replies and captions can use them.
5. Pick items from TODO.md.

## Blockers
- Live verification needs the owner's Meta App ID/Secret and OAuth approval (only the owner can provide these).
- `developers.facebook.com` was unreachable from the build environment, so some 2026 API details are marked ⚠ in API_CAPABILITIES.md.

## How to run
See CLAUDE.md → Commands.
