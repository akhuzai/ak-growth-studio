"""Backups, verified restore, retention, portable migration bundles (Windows <-> macOS)."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import sqlite3
import zipfile
from datetime import timedelta
from pathlib import Path

from cryptography.fernet import Fernet
from sqlalchemy.orm import Session

from . import __version__, activity, settings
from .config import get_config
from .db import dispose_all, engine_for
from .models import ActivityLog, Comment, utcnow


def _sqlite_backup(src: Path, dst: Path) -> None:
    s = sqlite3.connect(str(src))
    d = sqlite3.connect(str(dst))
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()


def verify_db(path: Path) -> dict:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        ok = con.execute("PRAGMA integrity_check").fetchone()[0]
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        counts = {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables if t.isidentifier()}
        rev = con.execute("SELECT version_num FROM alembic_version").fetchone() if "alembic_version" in tables else None
    finally:
        con.close()
    return {"integrity": ok, "ok": ok == "ok" and "media" in tables, "tables": len(tables), "counts": counts,
            "schema_revision": rev[0] if rev else None}


def create_backup(label: str = "auto") -> Path:
    cfg = get_config()
    stamp = utcnow().strftime("%Y%m%d-%H%M%S")
    out_dir = cfg.sub("backups")
    tmp = out_dir / f".tmp-{stamp}.db"
    _sqlite_backup(cfg.db_path(), tmp)
    info = verify_db(tmp)
    if not info["ok"]:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"backup verification failed: {info['integrity']}")
    zpath = out_dir / f"akgs-{cfg.boot.data_mode}-{label}-{stamp}.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(tmp, "akgs.db")
        z.writestr("manifest.json", json.dumps({"app_version": __version__, "created_utc": stamp, "mode": cfg.boot.data_mode,
                                                "verify": {k: v for k, v in info.items() if k != "counts"},
                                                "sha256": hashlib.sha256(tmp.read_bytes()).hexdigest(),
                                                "note": "Credentials inside are encrypted with this computer's master key."}))
    tmp.unlink(missing_ok=True)
    return zpath


def prune(keep: int) -> int:
    files = sorted(get_config().sub("backups").glob("akgs-*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    n = 0
    for f in files[keep:]:
        if "-manual-" in f.name:
            continue
        f.unlink(missing_ok=True)
        n += 1
    return n


def inspect_backup(zpath: Path) -> dict:
    with zipfile.ZipFile(zpath) as z:
        manifest = json.loads(z.read("manifest.json"))
        tmp = zpath.with_suffix(".verify.db")
        tmp.write_bytes(z.read("akgs.db"))
    try:
        info = verify_db(tmp)
        info["sha256_match"] = hashlib.sha256(tmp.read_bytes()).hexdigest() == manifest.get("sha256")
    finally:
        tmp.unlink(missing_ok=True)
    return {"manifest": manifest, "verify": info}


def restore_backup(zpath: Path) -> dict:
    """Verify then atomically replace the current database (current DB is backed up first)."""
    report = inspect_backup(zpath)
    if not (report["verify"]["ok"] and report["verify"]["sha256_match"]):
        raise RuntimeError("backup failed verification - not restored")
    cfg = get_config()
    pre = create_backup("pre-restore")
    dispose_all()
    target = cfg.db_path()
    for suffix in ("-wal", "-shm"):
        Path(str(target) + suffix).unlink(missing_ok=True)
    with zipfile.ZipFile(zpath) as z:
        tmp = target.with_suffix(".restore.tmp")
        tmp.write_bytes(z.read("akgs.db"))
    os.replace(tmp, target)
    engine_for()
    from .db import init_db
    init_db()  # migrate forward if the backup is older
    return {"restored_from": zpath.name, "safety_backup": pre.name, **report}


# --------------------------------------------------------------------------- migration bundle
def _key_from_pass(passphrase: str, salt: bytes) -> bytes:
    dk = hashlib.scrypt(passphrase.encode(), salt=salt, n=2 ** 15, r=8, p=1, dklen=32, maxmem=64 * 1024 * 1024)
    return base64.urlsafe_b64encode(dk)


def export_migration(passphrase: str) -> Path:
    """Portable bundle: DB + master key, the key encrypted with the owner's passphrase."""
    if len(passphrase) < 10:
        raise ValueError("passphrase must be at least 10 characters")
    from .security.core import secret_store
    zb = create_backup("migration")
    salt = os.urandom(16)
    wrapped = Fernet(_key_from_pass(passphrase, salt)).encrypt(secret_store.raw_key())
    out = zb.with_name(zb.name.replace("-migration-", "-migration-bundle-"))
    with zipfile.ZipFile(zb) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for n in src.namelist():
            dst.writestr(n, src.read(n))
        dst.writestr("master_key.enc", json.dumps({"salt": base64.b64encode(salt).decode(), "key": wrapped.decode()}))
    zb.unlink(missing_ok=True)
    return out


def import_migration(bundle: Path, passphrase: str) -> dict:
    with zipfile.ZipFile(bundle) as z:
        enc = json.loads(z.read("master_key.enc"))
    key = Fernet(_key_from_pass(passphrase, base64.b64decode(enc["salt"]))).decrypt(enc["key"].encode())
    cfg = get_config()
    kf = cfg.data_dir / "master.key"
    kf.write_bytes(key)
    try:
        os.chmod(kf, 0o600)
    except OSError:
        pass
    os.environ["AKGS_DISABLE_KEYRING"] = "1"  # use the imported key file
    from .security.core import secret_store
    secret_store._fernet = None
    res = restore_backup(bundle)
    return {"imported": True, **{k: res[k] for k in ("restored_from", "safety_backup")}}


def retention(db: Session) -> dict:
    cdays = int(settings.get(db, "retention.comment_days"))
    adays = int(settings.get(db, "retention.activity_days"))
    c_cut = utcnow() - timedelta(days=cdays)
    a_cut = utcnow() - timedelta(days=adays)
    # Minimise commenter data: old comments keep text/classification for learning but drop usernames.
    n1 = db.query(Comment).filter(Comment.received_at < c_cut, Comment.username.isnot(None)).update({"username": None})
    n2 = db.query(ActivityLog).filter(ActivityLog.ts < a_cut).delete()
    activity.log(db, "system_recovery", "Retention applied", "ok", result=f"{n1} commenter names removed, {n2} old log rows deleted")
    return {"anonymised_comments": n1, "deleted_logs": n2}


def disk_usage() -> dict:
    cfg = get_config()
    out = {}
    for sub in ("media_cache", "previews", "covers", "proxies", "thumbs", "backups", "reports"):
        p = cfg.data_dir / sub
        out[sub] = sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0
    out["database"] = cfg.db_path().stat().st_size if cfg.db_path().exists() else 0
    out["free_bytes"] = shutil.disk_usage(cfg.data_dir).free
    return out
