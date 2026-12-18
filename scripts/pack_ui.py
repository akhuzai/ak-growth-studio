"""Pack the built web interface (frontend/dist) as a UI bundle for the Developer page.

    cd frontend && npm run build && cd .. && python scripts/pack_ui.py ui-<version>-<short description>

Writes ui-patches/<name>.zip (commit and push it), prints the sha256. Then, on the Developer page, "Propose UI bundle"
(API: POST /api/dev/propose-ui {name, sha256}) lists every changed file and waits for Approve.
The service-worker cache name is made unique so the browser never keeps an old interface.
"""
import hashlib
import re
import subprocess
import sys
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
dist = root / "frontend" / "dist"
name = sys.argv[1] if len(sys.argv) > 1 else None
if not name or not re.fullmatch(r"[A-Za-z0-9._-]{3,80}", name):
    sys.exit("usage: pack_ui.py <name: letters digits . _ ->")
if not (dist / "index.html").is_file():
    sys.exit("run `npm run build` in frontend/ first")
sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root, capture_output=True, text=True).stdout.strip() or "dev"
out = root / "ui-patches" / f"{name}.zip"
out.parent.mkdir(exist_ok=True)
with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted(dist.rglob("*")):
        if f.is_file() and not f.name.endswith(".map"):
            rel = f.relative_to(dist).as_posix()
            data = f.read_bytes()
            if rel == "sw.js":
                data = re.sub(rb'akgs-shell-[\w.-]+', f"akgs-shell-{sha}-{name}".encode(), data)
            z.writestr(rel, data)
print(out, out.stat().st_size, "bytes sha256", hashlib.sha256(out.read_bytes()).hexdigest())
