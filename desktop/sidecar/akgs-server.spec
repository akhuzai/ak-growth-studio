# PyInstaller spec - builds the backend + built web UI into one sidecar executable.
# Build from repo root:  pyinstaller desktop/sidecar/akgs-server.spec --distpath desktop/sidecar/dist
import os
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = os.path.abspath(os.path.join(SPECPATH, "..", ".."))
datas = [(os.path.join(root, "backend", "akgs", "migrations"), "akgs/migrations"),
         (os.path.join(root, "frontend", "dist"), "akgs/static"),
         # readable copy of the backend source for the Developer page (hot patches); never imported from here
         (os.path.join(root, "backend", "akgs"), "akgs_src")]
datas += collect_data_files("reportlab") + collect_data_files("alembic")
ffbin = os.path.join(SPECPATH, "ffbin")  # ffmpeg/ffprobe bundled by the release workflow
binaries = [(os.path.join(ffbin, f), "ffbin") for f in os.listdir(ffbin)] if os.path.isdir(ffbin) else []
hidden = (collect_submodules("akgs") + collect_submodules("uvicorn") + collect_submodules("zeroconf")
          + collect_submodules("keyring.backends") + collect_submodules("qrcode") + ["sqlalchemy.dialects.sqlite", "anthropic",
          # standard modules an update may need later: without them it cannot start (23 Dec 2026)
          "imaplib", "poplib", "smtplib", "urllib.robotparser", "wave", "colorsys", "statistics", "graphlib", "html.parser", "xml.etree.ElementTree", "zoneinfo", "tomllib"])

a = Analysis([os.path.join(SPECPATH, "akgs_server.py")], pathex=[os.path.join(root, "backend")], datas=datas, binaries=binaries,
             hiddenimports=hidden, excludes=["tkinter", "matplotlib", "IPython", "pytest"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="akgs-server", console=False, upx=False,
          target_arch=os.environ.get("AKGS_TARGET_ARCH") or None,
          codesign_identity=os.environ.get("APPLE_SIGNING_IDENTITY") or None,
          entitlements_file=os.path.join(SPECPATH, "entitlements.plist") if os.environ.get("APPLE_SIGNING_IDENTITY") else None)
