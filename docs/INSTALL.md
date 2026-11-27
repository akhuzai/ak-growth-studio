# Installation

## Windows 10/11
1. Download `AK Growth Studio_2.0.0_x64-setup.exe` from the **Release installers** workflow artifacts (or a GitHub Release).
2. Run it. It installs for your user, adds a desktop shortcut, and adds a firewall rule for **Private** networks only.
3. Unsigned builds trigger SmartScreen: choose **More info → Run anyway**. Signing is covered in BUILD.md.
4. The app opens and lives in the system tray. Right-click the tray icon for *Open dashboard · Start / Stop / Restart service · Start at login · Quit*.
5. Install FFmpeg if it isn't already: `winget install Gyan.FFmpeg`, then restart the app.

To uninstall: Settings → Apps → AK Growth Studio → Uninstall. This removes the app, the login task and the firewall rule. Your data folder `%LOCALAPPDATA%\AKGrowthStudio` is kept; delete it yourself for a full wipe.

## macOS 11+ (Apple Silicon or Intel)
1. Open the `.dmg` that matches your Mac (`AK-Growth-Studio-macOS-AppleSilicon.dmg` for M1 and later, `AK-Growth-Studio-macOS-Intel.dmg` for Intel) and drag the app to Applications.
2. Unsigned builds: right-click the app → **Open** → Open (first time only). If macOS says the app "is damaged", run `xattr -cr "/Applications/AK Growth Studio.app"` in Terminal once. Signed and notarized builds open normally.
3. The menu-bar icon has the same controls. *Start at login* installs a LaunchAgent.
4. Install FFmpeg: `brew install ffmpeg`.
5. When macOS asks whether to accept incoming network connections, choose **Allow** (this is for phone access on your Wi-Fi).

Data folder: `~/Library/Application Support/AKGrowthStudio`.

## Headless / server mode (any OS)
```bash
pip install -r backend/requirements.txt && (cd frontend && npm ci && npm run build)
cd backend && python -m akgs.main service install     # starts at login, keeps running with the UI closed
python -m akgs.main status
```

## Keep the computer awake
Background work (comment monitoring, analysis) and phone access only happen while the host computer is **on and awake**.
- Windows: Settings → System → Power → Sleep: *Never* when plugged in.
- macOS: System Settings → Battery/Energy → *Prevent automatic sleeping when the display is off*.

When the computer was off, the app catches up once on wake (missed-comment reconciliation, one run per missed schedule). It never reports work it didn't do.
