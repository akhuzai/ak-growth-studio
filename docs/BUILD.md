# Building installers

| Artifact | Where it's built | Command |
|---|---|---|
| Web UI | any OS | `cd frontend && npm ci && npm run build` |
| Backend sidecar | **native** OS (PyInstaller can't cross-compile) | `pyinstaller desktop/sidecar/akgs-server.spec --distpath desktop/sidecar/dist` |
| Windows `.exe` (NSIS) | `windows-latest` | `cd desktop && npx tauri build --target x86_64-pc-windows-msvc --bundles nsis` |
| macOS `.dmg` (Apple Silicon) | `macos-15` | `npx tauri build --target aarch64-apple-darwin --bundles app,dmg` |
| macOS `.dmg` (Intel) | `macos-15-intel` | `npx tauri build --target x86_64-apple-darwin --bundles app,dmg` |

Before `tauri build`, copy the sidecar to `desktop/src-tauri/binaries/akgs-server-<target-triple>[.exe]`. The **Release installers** workflow (`.github/workflows/release.yml`) does every step, uploads the artifacts, and runs on tags `v*` or manually.

## Signing (optional, recommended)
- **macOS:** add repository secrets `APPLE_CERTIFICATE` (base64 .p12 of a *Developer ID Application* certificate), `APPLE_CERTIFICATE_PASSWORD`, `APPLE_SIGNING_IDENTITY`, `APPLE_ID`, `APPLE_PASSWORD` (an app-specific password) and `APPLE_TEAM_ID`. Tauri signs the app and sidecar and notarizes automatically when these are set. The sidecar uses `desktop/sidecar/entitlements.plist`, which allows network server/client and unsigned executable memory (needed by the PyInstaller runtime).
- **Windows:** use an OV/EV code-signing certificate with `signtool`, or Azure Trusted Signing. Set `bundle.windows.certificateThumbprint` in `tauri.conf.json`, or add a signing step after the build. Unsigned installers work, but SmartScreen warns.

## FFmpeg
The installers don't bundle FFmpeg; users install it with winget or brew (see INSTALL.md). To bundle it, add an LGPL static build as a second `externalBin` and set the `AKGS_FFMPEG`/`AKGS_FFPROBE` paths.

## What was verified in the development container (Linux)
- `pyinstaller` built `akgs-server` (134 MB). Running it served the UI and API and migrated a fresh database.
- `cargo build` of the Tauri shell succeeded with 0 warnings. Under Xvfb the shell started the sidecar itself, and the API responded.
- `npx tauri build --bundles deb` (see TEST_RESULTS.md) validated the bundle configuration.
- The Windows `.exe` and macOS `.dmg` were **not** built here; they need the native runners in the workflow.
