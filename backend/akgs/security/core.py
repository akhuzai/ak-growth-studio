"""Authentication, credential encryption, sessions, rate limiting and audit helpers."""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import stat
import threading
import time
from collections import defaultdict, deque
from datetime import timedelta
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from ..config import get_config
from ..models import AuthSession, Device, SecretRecord, SecurityEvent, utcnow

# --------------------------------------------------------------------------- passwords
# scrypt (memory-hard, stdlib). n=2**15, r=8, p=1 ~ 32 MiB.
_N, _R, _P, _DKLEN = 2 ** 15, 8, 1, 64
MIN_PASSWORD_LEN = 10


def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD_LEN:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LEN} characters")
    salt = os.urandom(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=_DKLEN, maxmem=64 * 1024 * 1024)
    return "scrypt${}${}${}${}${}".format(_N, _R, _P, base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt_b64, dk_b64 = stored.split("$")
        if algo != "scrypt":
            return False
        salt, expected = base64.b64decode(salt_b64), base64.b64decode(dk_b64)
        dk = hashlib.scrypt(password.encode(), salt=salt, n=int(n), r=int(r), p=int(p), dklen=len(expected),
                            maxmem=64 * 1024 * 1024)
        return hmac.compare_digest(dk, expected)
    except (ValueError, TypeError):
        return False


# --------------------------------------------------------------------------- secret store
KEYRING_SERVICE = "AKGrowthStudio"
KEYRING_USER = "master-key"


class SecretStore:
    """Encrypts credentials (Instagram tokens, AI keys, app secret) with Fernet.

    The master key is stored in the OS keychain (Windows Credential Manager / macOS Keychain /
    Secret Service) when available, else in data_dir/master.key with 0600 permissions.
    Plain-text secrets never reach the browser: the API only reports whether a secret is set.
    """

    def __init__(self):
        self._fernet: Fernet | None = None
        self._raw: bytes = b""
        self._lock = threading.Lock()
        self.backend = "unknown"

    def _key(self) -> bytes:
        cfg = get_config()
        key_file: Path = cfg.data_dir / "master.key"
        if os.environ.get("AKGS_DISABLE_KEYRING") != "1":
            try:
                import keyring  # type: ignore
                from keyring.errors import KeyringError  # type: ignore
                try:
                    k = keyring.get_password(KEYRING_SERVICE, KEYRING_USER + ":" + str(cfg.data_dir))
                    if k is None and not key_file.exists():
                        k = Fernet.generate_key().decode()
                        keyring.set_password(KEYRING_SERVICE, KEYRING_USER + ":" + str(cfg.data_dir), k)
                    if k:
                        self.backend = "os_keychain"
                        return k.encode()
                except (KeyringError, RuntimeError, OSError):
                    pass
            except ImportError:
                pass
        if not key_file.exists():
            key_file.write_bytes(Fernet.generate_key())
            try:
                os.chmod(key_file, stat.S_IRUSR | stat.S_IWUSR)
            except OSError:  # pragma: no cover - windows
                pass
        self.backend = "key_file"
        return key_file.read_bytes().strip()

    @property
    def fernet(self) -> Fernet:
        with self._lock:
            if self._fernet is None:
                self._raw = self._key()
                self._fernet = Fernet(self._raw)
            return self._fernet

    def raw_key(self) -> bytes:
        _ = self.fernet
        return self._raw

    def put(self, db: Session, name: str, value: str) -> None:
        token = self.fernet.encrypt(value.encode()).decode()
        row = db.get(SecretRecord, name)
        if row:
            row.ciphertext = token
        else:
            db.add(SecretRecord(name=name, ciphertext=token))
        db.flush()

    def get(self, db: Session, name: str) -> str | None:
        row = db.get(SecretRecord, name)
        if not row:
            return None
        try:
            return self.fernet.decrypt(row.ciphertext.encode()).decode()
        except InvalidToken:
            return None

    def delete(self, db: Session, name: str) -> None:
        row = db.get(SecretRecord, name)
        if row:
            db.delete(row)
            db.flush()

    def has(self, db: Session, name: str) -> bool:
        return db.get(SecretRecord, name) is not None


secret_store = SecretStore()


# --------------------------------------------------------------------------- sessions
SESSION_TTL = timedelta(days=30)
SESSION_COOKIE = "akgs_session"
CSRF_HEADER = "X-CSRF-Token"


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(db: Session, device_name: str, user_agent: str | None, ip: str | None) -> tuple[str, str, Device]:
    device = Device(name=device_name[:200] or "Unnamed device", user_agent=(user_agent or "")[:400],
                    first_ip=ip, last_ip=ip)
    db.add(device)
    db.flush()
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(24)
    db.add(AuthSession(token_hash=_hash_token(token), csrf_token=csrf, device_id=device.id,
                       expires_at=utcnow() + SESSION_TTL))
    db.flush()
    return token, csrf, device


def resolve_session(db: Session, token: str | None, ip: str | None = None) -> AuthSession | None:
    if not token:
        return None
    s = db.query(AuthSession).filter_by(token_hash=_hash_token(token)).one_or_none()
    if not s or s.revoked or s.expires_at < utcnow():
        return None
    dev = db.get(Device, s.device_id)
    if not dev or dev.revoked:
        return None
    now = utcnow()
    if (now - dev.last_seen).total_seconds() > 600:  # fewer writes: every request must not need the write lock
        dev.last_seen = now
        dev.last_ip = ip
    return s


def revoke_session(db: Session, token: str) -> None:
    s = db.query(AuthSession).filter_by(token_hash=_hash_token(token)).one_or_none()
    if s:
        s.revoked = True


def revoke_device(db: Session, device_id: int) -> None:
    dev = db.get(Device, device_id)
    if dev:
        dev.revoked = True
        db.query(AuthSession).filter_by(device_id=device_id).update({"revoked": True})


def audit(db: Session, kind: str, ip: str | None = None, severity: str = "info", **detail) -> None:
    db.add(SecurityEvent(kind=kind, ip=ip, severity=severity, detail=detail or None))


# --------------------------------------------------------------------------- rate limiting
class RateLimiter:
    """Sliding-window in-memory limiter (per key). Good enough for a single-host LAN app."""

    def __init__(self):
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window_s: float) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and now - q[0] > window_s:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


rate_limiter = RateLimiter()


# --------------------------------------------------------------------------- path safety
class PathNotAllowed(PermissionError):
    pass


def safe_resolve(candidate: str | Path, allowed_roots: list[Path]) -> Path:
    """Resolve a path and ensure it lies inside one of the allowed roots (no traversal/symlink escape)."""
    p = Path(candidate).expanduser().resolve()
    for root in allowed_roots:
        r = Path(root).expanduser().resolve()
        try:
            p.relative_to(r)
            return p
        except ValueError:
            continue
    raise PathNotAllowed(f"Path is outside authorized folders: {p}")


SENSITIVE_DIR_NAMES = {".ssh", ".gnupg", ".aws", "keychains", "appdata", ".config", "library"}


def validate_watch_folder(path: str) -> Path:
    """Owner-selected media folders: must exist, be a directory, and not be a system/home root."""
    p = Path(path).expanduser().resolve()
    if not p.exists() or not p.is_dir():
        raise ValueError("Folder does not exist")
    home = Path.home().resolve()
    forbidden_roots = {Path(p.anchor), home, Path("/"), Path("/Users"), Path("/home"), Path("C:\\"), Path("C:\\Users")}
    if p in forbidden_roots:
        raise ValueError("Select a specific media folder, not a drive root or your whole home folder")
    if any(part.lower() in SENSITIVE_DIR_NAMES for part in p.parts):
        raise ValueError("That folder looks like a system or credentials folder")
    return p
