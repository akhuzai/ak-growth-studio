"""Runtime configuration.

Two layers:
* Bootstrap config (config.json in the data dir): things needed before the DB opens
  (port, bind host, data mode, TLS paths).
* Settings table (akgs.settings): everything else, editable from the UI.
"""
from __future__ import annotations

import json
import os
import platform
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path

APP_NAME = "AK Growth Studio"
APP_SLUG = "ak-growth-studio"
OWNER_TZ = "Asia/Bahrain"


def default_data_dir() -> Path:
    env = os.environ.get("AKGS_DATA_DIR")
    if env:
        return Path(env).expanduser().resolve()
    # edition "2": a second, separate copy of the app for another Instagram account
    suffix = "2" if os.environ.get("AKGS_EDITION") == "2" else ""
    system = platform.system()
    home = Path.home()
    if system == "Windows":
        base = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
        return base / f"AKGrowthStudio{suffix}"
    if system == "Darwin":
        return home / "Library" / "Application Support" / f"AKGrowthStudio{suffix}"
    return Path(os.environ.get("XDG_DATA_HOME", home / ".local" / "share")) / f"ak-growth-studio{suffix}"


def edition() -> str:
    """'2' for the second copy (from the desktop shell, or recognised by its data folder when the autostart service
    starts it without the shell), else '1'."""
    e = os.environ.get("AKGS_EDITION")
    if e:
        return e
    return "2" if default_data_dir().name.lower().endswith("2") else "1"


def app_name() -> str:
    return "Growth Studio 2" if edition() == "2" else "AK Growth Studio"


@dataclass
class BootstrapConfig:
    port: int = 8765
    # 0.0.0.0 = reachable from the LAN (required for phone access). Never port-forward it.
    bind_host: str = "0.0.0.0"
    data_mode: str = "real"  # "real" | "demo" - separate database files, never mixed
    https_enabled: bool = False
    tls_cert: str | None = None
    tls_key: str | None = None
    mdns_enabled: bool = True
    allowed_origins: list[str] = field(default_factory=list)
    # Workers for background jobs. One extra worker is reserved for urgent (comment) work.
    workers: int = 2


class Config:
    """Process-wide config singleton. Thread safe."""

    def __init__(self, data_dir: Path | None = None):
        self._lock = threading.RLock()
        self.data_dir = (data_dir or default_data_dir())
        self.data_dir.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            try:
                os.chmod(self.data_dir, 0o700)  # database, keys and media cache: this user only
            except OSError:
                pass
        for sub in ("media_cache", "previews", "covers", "proxies", "thumbs", "backups", "reports", "tls", "logs"):
            (self.data_dir / sub).mkdir(exist_ok=True)
        self.path = self.data_dir / "config.json"
        self.boot = self._load()

    def _load(self) -> BootstrapConfig:
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text("utf-8"))
                known = {k: v for k, v in raw.items() if k in BootstrapConfig.__dataclass_fields__}
                return BootstrapConfig(**known)
            except (ValueError, TypeError):
                pass
        cfg = BootstrapConfig()
        env_port = os.environ.get("AKGS_PORT")
        if env_port and env_port.isdigit():
            cfg.port = int(env_port)
        return cfg

    def save(self) -> None:
        with self._lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(asdict(self.boot), indent=2), "utf-8")
            os.replace(tmp, self.path)

    def db_path(self, mode: str | None = None) -> Path:
        mode = mode or self.boot.data_mode
        if mode not in ("real", "demo"):
            raise ValueError("data_mode must be real or demo")
        return self.data_dir / ("akgs.db" if mode == "real" else "akgs-demo.db")

    def sub(self, name: str) -> Path:
        p = self.data_dir / name
        p.mkdir(parents=True, exist_ok=True)
        return p


_config: Config | None = None


def get_config() -> Config:
    global _config
    if _config is None:
        _config = Config()
    return _config


def set_config(cfg: Config) -> None:
    """Used by tests and the CLI to point at a specific data dir."""
    global _config
    _config = cfg
