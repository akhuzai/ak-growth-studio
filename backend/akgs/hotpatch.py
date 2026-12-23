"""Owner-approved hot patches for the backend (Python only).

How it works
* A proposed change (file + new content) is stored as *pending*. Nothing runs until the owner presses Approve.
* Approved files live in <data dir>/patches/active/akgs/... and are imported instead of the bundled copy (a meta-path
  finder installed at the very start of `import akgs`). The bundled app is never modified; Revert deletes the overlay.
* Every approval or revert raises the patch level shown after the version (2.0.39 -> 2.0.39.1). Installing a newer app
  version retires the overlay (the new build already contains the fixes).
* Safe mode: if the app does not stay up for 45 s after a patch twice in a row, all patches are quarantined.
* Never patchable: this file, the policy layer, security, config, auth and the dev routes themselves.
* UI bundles (2.0.43): the built web interface can be replaced the same way. A bundle is a zip of the built frontend,
  fetched from the project's own GitHub repo (ui-patches/<name>.zip), checked (file types, size, no Direct Message API),
  listed file by file for the owner, and only activated by Approve. It lives in <data dir>/patches/active_ui and is
  served instead of the bundled interface. Revert deletes it. /api/dev/recovery works even if the new UI is broken.
"""
from __future__ import annotations

import difflib
import hashlib
import importlib.abc
import io
import importlib.util
import json
import os
import re
import shutil
import sys
import threading
import time
import uuid
import zipfile
from pathlib import Path

from . import __version__

PROTECTED_FILES = {"akgs/__init__.py", "akgs/hotpatch.py", "akgs/policy.py", "akgs/config.py", "akgs/main.py",
                   "akgs/api/routes_dev.py", "akgs/api/deps.py", "akgs/api/routes_auth.py"}
PROTECTED_PREFIXES = ("akgs/security/",)
# permanent rule: no Direct Messages. Proposed code may not mention the messaging API surface.
DM_RE = re.compile(r"instagram_manage_messages|pages_messaging|me/messages|/conversations|messaging_postbacks|\bsend_dm\b", re.I)
MAX_BYTES = 400_000
UI_PATH = "ui/bundle"
UI_EXT = {".html", ".js", ".css", ".svg", ".png", ".webmanifest", ".json", ".ico", ".woff", ".woff2", ".txt"}
UI_MAX_ZIP = 12_000_000
UI_MAX_UNPACKED = 30_000_000
UI_REPO_PREFIX = "https://raw.githubusercontent.com/akhuzai/ak-growth-studio/main/ui-patches/"


def patches_dir() -> Path:
    from .config import default_data_dir
    return default_data_dir() / "patches"


def source_root() -> Path:
    """Folder that holds the bundled source (a data folder in the packaged app, the package itself in development)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass and (Path(meipass) / "akgs_src").is_dir():
        return Path(meipass) / "akgs_src"
    return Path(__file__).resolve().parent


def _state_path() -> Path:
    return patches_dir() / "state.json"


def load_state() -> dict:
    try:
        s = json.loads(_state_path().read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        s = {}
    s.setdefault("base_version", __version__)
    s.setdefault("level", 0)
    s.setdefault("enabled", False)
    s.setdefault("unconfirmed", False)
    s.setdefault("boot_tries", 0)
    s.setdefault("history", [])
    return s


def save_state(s: dict) -> None:
    patches_dir().mkdir(parents=True, exist_ok=True)
    tmp = _state_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(s, indent=1), encoding="utf-8")
    tmp.replace(_state_path())


def effective_version() -> str:
    lvl = load_state().get("level", 0)
    return f"{__version__}.{lvl}" if lvl else __version__


def active_root() -> Path:
    return patches_dir() / "active"


def ui_root() -> Path:
    return patches_dir() / "active_ui"


def ui_active() -> bool:
    return (ui_root() / "index.html").is_file()


def all_active() -> list[str]:
    """Backend files plus the UI bundle (shown on the Developer page)."""
    return active_files() + ([UI_PATH] if ui_active() else [])


def active_files() -> list[str]:
    root = active_root()
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*.py")) if root.is_dir() else []


class _Finder(importlib.abc.MetaPathFinder):
    def __init__(self, root: Path):
        self.root = root

    def find_spec(self, name, path=None, target=None):  # noqa: ANN001
        if not name.startswith("akgs."):
            return None
        base = self.root.joinpath("akgs", *name.split(".")[1:])
        f, pkg = base.with_suffix(".py"), base / "__init__.py"
        if f.is_file():
            return importlib.util.spec_from_file_location(name, f)
        if pkg.is_file():
            return importlib.util.spec_from_file_location(name, pkg, submodule_search_locations=[str(base)])
        return None


def started() -> None:
    """Called by main.serve when the whole app has been built. Only from here on do patches count as good: 45 s later they are confirmed.
    (Before 23 Dec 2026 the 45 s ran from the first line of the program. On a slow start they ended before the crash, so safe mode never came.)"""
    def run():
        time.sleep(45)
        s = load_state()
        if s.get("unconfirmed"):
            s["unconfirmed"], s["boot_tries"] = False, 0
            save_state(s)
    threading.Thread(target=run, daemon=True).start()


def install() -> None:
    """Called once from akgs/__init__.py, before any other akgs module is imported."""
    if os.environ.get("AKGS_NO_PATCHES"):
        return
    try:
        s = load_state()
        if s["base_version"] != __version__:  # a new build is installed: its code already contains the patches
            if active_root().is_dir():
                shutil.move(str(active_root()), str(patches_dir() / f"retired-{s['base_version']}-{int(time.time())}"))
            if ui_root().is_dir():
                shutil.move(str(ui_root()), str(patches_dir() / f"retired-ui-{s['base_version']}-{int(time.time())}"))
            s.update(base_version=__version__, level=0, unconfirmed=False, boot_tries=0)
            s["history"].append({"ts": time.time(), "event": "new app version - patches retired"})
            save_state(s)
        if not active_files():
            return
        if s["unconfirmed"]:
            s["boot_tries"] += 1
            if s["boot_tries"] >= 3:  # it did not stay up twice: safe mode
                shutil.move(str(active_root()), str(patches_dir() / f"quarantine-{int(time.time())}"))
                s.update(unconfirmed=False, boot_tries=0)
                s["history"].append({"ts": time.time(), "event": "safe mode - patches quarantined after failed starts"})
                save_state(s)
                return
            save_state(s)
        sys.meta_path.insert(0, _Finder(active_root()))
    except Exception:  # noqa: BLE001 - a broken patch store must never stop the app
        pass


# ---------------------------------------------------------------- proposals
def _norm(path: str) -> str:
    p = (path or "").replace("\\", "/").strip().lstrip("/")
    if not p.startswith("akgs/") or not p.endswith(".py") or ".." in p.split("/"):
        raise ValueError("Only backend Python files under akgs/ can be changed")
    return p


def is_protected(p: str) -> bool:
    return p in PROTECTED_FILES or p.startswith(PROTECTED_PREFIXES)


def original_text(p: str) -> str:
    f = source_root() / p.removeprefix("akgs/")
    return f.read_text(encoding="utf-8") if f.is_file() else ""


def current_text(p: str) -> str:
    f = active_root() / p
    return f.read_text(encoding="utf-8") if f.is_file() else original_text(p)


def tree() -> list[dict]:
    root, act, out = source_root(), set(active_files()), []
    for f in sorted(root.rglob("*.py")):
        rel = "akgs/" + f.relative_to(root).as_posix()
        if "__pycache__" in rel or "/migrations/" in rel:
            continue
        out.append({"path": rel, "protected": is_protected(rel), "patched": rel in act, "size": f.stat().st_size})
    for rel in act:
        if not any(o["path"] == rel for o in out):
            out.append({"path": rel, "protected": False, "patched": True, "size": 0})
    return out


def propose(path: str, content: str, note: str = "", author: str = "claude") -> dict:
    p = _norm(path)
    if is_protected(p):
        raise ValueError(f"{p} is protected and cannot be changed from here")
    if len(content.encode("utf-8")) > MAX_BYTES:
        raise ValueError("file too large")
    if DM_RE.search(content):
        raise ValueError("Direct Messages are permanently excluded: the change mentions the messaging API")
    try:
        compile(content, p, "exec")
    except SyntaxError as e:
        raise ValueError(f"syntax error line {e.lineno}: {e.msg}") from e
    before = current_text(p)
    if before == content:
        raise ValueError("no change")
    diff = "".join(difflib.unified_diff(before.splitlines(True), content.splitlines(True), f"a/{p}", f"b/{p}", n=3))
    pid = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    d = patches_dir() / "pending"
    d.mkdir(parents=True, exist_ok=True)
    rec = {"id": pid, "path": p, "note": note[:500], "author": author, "created": time.time(), "diff": diff, "content": content}
    (d / f"{pid}.json").write_text(json.dumps(rec), encoding="utf-8")
    return {k: v for k, v in rec.items() if k != "content"}


def _check_ui_zip(data: bytes) -> list[dict]:
    """Every file of a UI bundle is checked before it is even listed for approval."""
    if len(data) > UI_MAX_ZIP:
        raise ValueError("UI bundle too large")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise ValueError("not a zip file") from e
    infos, total, out = z.infolist(), 0, []
    for i in infos:
        n = i.filename
        if i.is_dir():
            continue
        parts = n.split("/")
        if n.startswith("/") or ".." in parts or "\\" in n or n.startswith("."):
            raise ValueError(f"unsafe path in bundle: {n}")
        if Path(n).suffix.lower() not in UI_EXT:
            raise ValueError(f"file type not allowed in a UI bundle: {n}")
        total += i.file_size
        if total > UI_MAX_UNPACKED:
            raise ValueError("UI bundle unpacks to too much data")
        raw = z.read(n)
        if Path(n).suffix.lower() in (".html", ".js", ".css", ".json", ".webmanifest", ".svg", ".txt") and DM_RE.search(raw.decode("utf-8", "ignore")):
            raise ValueError(f"Direct Messages are permanently excluded: {n} mentions the messaging API")
        out.append({"path": n, "size": i.file_size, "sha": hashlib.sha256(raw).hexdigest()})
    names = {o["path"] for o in out}
    if "index.html" not in names or not any(n.startswith("assets/") and n.endswith(".js") for n in names):
        raise ValueError("a UI bundle needs index.html and assets/*.js")
    return out


def _ui_current() -> dict[str, str]:
    """sha of every file the UI is serving now (overlay, else the bundled dist)."""
    from .api.app import static_dir
    sd = static_dir()
    cur: dict[str, str] = {}
    if sd:
        for f in sd.rglob("*"):
            if f.is_file():
                cur[f.relative_to(sd).as_posix()] = hashlib.sha256(f.read_bytes()).hexdigest()
    return cur


def propose_ui(data: bytes, name: str, note: str = "", author: str = "claude") -> dict:
    files = _check_ui_zip(data)
    cur = _ui_current()
    new = {f["path"]: f for f in files}
    lines = [f"UI bundle {name}.zip - sha256 {hashlib.sha256(data).hexdigest()[:16]} - {len(files)} files, {len(data)//1024} KB"]
    for p, f in sorted(new.items()):
        tag = "added  " if p not in cur else ("changed" if cur[p] != f["sha"] else None)
        if tag:
            lines.append(f"+ {tag} {p} ({f['size']} bytes)")
    for p in sorted(set(cur) - set(new)):
        lines.append(f"- removed {p}")
    pid = time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
    d = patches_dir() / "pending"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{pid}.zip").write_bytes(data)
    rec = {"id": pid, "path": UI_PATH, "kind": "ui", "note": note[:500], "author": author, "created": time.time(),
           "diff": "\n".join(lines)}
    (d / f"{pid}.json").write_text(json.dumps(rec), encoding="utf-8")
    return rec


def fetch_ui(name: str) -> bytes:
    """Download a UI bundle from the project's own GitHub repo (public). Nothing runs until the owner approves."""
    import httpx  # httpx ships its own CA bundle (certifi); the bundled app's urllib has none and failed to verify GitHub
    if not re.fullmatch(r"[A-Za-z0-9._-]{3,80}", name or ""):
        raise ValueError("bad bundle name")
    with httpx.Client(timeout=40, follow_redirects=True, headers={"User-Agent": "akgs-dev"}) as http:
        resp = http.get(f"{UI_REPO_PREFIX}{name}.zip")
        resp.raise_for_status()
        data = resp.content[: UI_MAX_ZIP + 1]
    if len(data) > UI_MAX_ZIP:
        raise ValueError("UI bundle too large")
    return data


def _approve_ui(r: dict, zpath: Path) -> dict:
    data = zpath.read_bytes()
    _check_ui_zip(data)  # checked again right before activation
    tmp = patches_dir() / f"ui-tmp-{int(time.time())}"
    shutil.rmtree(tmp, ignore_errors=True)
    zipfile.ZipFile(io.BytesIO(data)).extractall(tmp)
    if ui_root().is_dir():
        bk = patches_dir() / "backup" / (time.strftime("%Y%m%d-%H%M%S") + "-ui")
        bk.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(ui_root()), str(bk))
    tmp.replace(ui_root())
    s = load_state()
    s["level"] += 1
    s["history"].append({"ts": time.time(), "event": "approved", "path": UI_PATH, "note": r.get("note", ""), "level": s["level"]})
    save_state(s)
    zpath.unlink(missing_ok=True)
    return {"level": s["level"], "version": f"{__version__}.{s['level']}", "path": UI_PATH}


def pending() -> list[dict]:
    d = patches_dir() / "pending"
    out = []
    for f in sorted(d.glob("*.json")) if d.is_dir() else []:
        try:
            r = json.loads(f.read_text(encoding="utf-8"))
            out.append({k: v for k, v in r.items() if k != "content"})
        except Exception:  # noqa: BLE001
            pass
    return out


def reject(pid: str) -> None:
    base = patches_dir() / "pending" / re.sub(r"[^0-9a-z-]", "", pid)
    base.with_suffix(".json").unlink(missing_ok=True)
    base.with_suffix(".zip").unlink(missing_ok=True)


def approve(pid: str) -> dict:
    f = patches_dir() / "pending" / f"{re.sub(r'[^0-9a-z-]', '', pid)}.json"
    if not f.is_file():
        raise ValueError("proposal not found")
    r = json.loads(f.read_text(encoding="utf-8"))
    p = r["path"]
    if r.get("kind") == "ui":
        res = _approve_ui(r, f.with_suffix(".zip"))
        f.unlink(missing_ok=True)
        return res
    # re-check: the rules may have changed and the content is compiled again before it is ever activated
    if is_protected(p) or DM_RE.search(r["content"]):
        raise ValueError("not allowed")
    compile(r["content"], p, "exec")
    dst = active_root() / p
    if dst.is_file():
        bk = patches_dir() / "backup" / time.strftime("%Y%m%d-%H%M%S")
        (bk / p).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(dst, bk / p)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(r["content"], encoding="utf-8")
    s = load_state()
    s["level"] += 1
    s["unconfirmed"], s["boot_tries"] = True, 0
    s["history"].append({"ts": time.time(), "event": "approved", "path": p, "note": r.get("note", ""), "level": s["level"]})
    save_state(s)
    f.unlink(missing_ok=True)
    return {"level": s["level"], "version": f"{__version__}.{s['level']}", "path": p}


def revert(path: str | None = None) -> dict:
    s = load_state()
    if path == UI_PATH:
        shutil.rmtree(ui_root(), ignore_errors=True)
    elif path:
        (active_root() / _norm(path)).unlink(missing_ok=True)
    else:
        if active_root().is_dir():
            shutil.rmtree(active_root())
        shutil.rmtree(ui_root(), ignore_errors=True)
    s["level"] += 1
    s["history"].append({"ts": time.time(), "event": "reverted", "path": path or "all", "level": s["level"]})
    if not all_active():  # nothing left: back to the plain app version
        s["level"], s["unconfirmed"] = 0, False
    save_state(s)
    return {"version": effective_version()}


def restart_soon(delay: float = 1.5) -> None:
    """Exit with a non-zero code: the desktop shell and the launch agent both bring the service back up."""
    threading.Timer(delay, lambda: os._exit(75)).start()
