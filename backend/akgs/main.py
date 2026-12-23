"""Command line / service entry point.

  akgs serve                  run the server + background agents (what the desktop app and the OS service run)
  akgs status                 print status and LAN URLs
  akgs service install        install login/background service (Windows Task Scheduler, macOS LaunchAgent, systemd --user)
  akgs service uninstall      remove it
  akgs backup | restore FILE  database backup / verified restore
  akgs run-once               process queued jobs once (diagnostics)
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

from . import __version__
from .config import get_config

EDITION = os.environ.get("AKGS_EDITION", "1")  # "2" = the second copy for another account (own autostart entry)
_SUFFIX = "" if EDITION in ("", "1") else EDITION
LAUNCH_AGENT = Path.home() / "Library" / "LaunchAgents" / f"com.akgrowth.studio{_SUFFIX}.plist"
SYSTEMD_UNIT = Path.home() / ".config" / "systemd" / "user" / "ak-growth-studio.service"
WIN_TASK = f"AKGrowthStudio{_SUFFIX}"


def _exe_cmd() -> list[str]:
    # the autostart entry starts the service without the desktop shell: give it its own data folder explicitly,
    # so a second copy of the app never opens the first copy's database
    dd = ["--data-dir", str(get_config().data_dir)]
    if getattr(sys, "frozen", False):  # PyInstaller sidecar
        return [sys.executable, *dd, "serve"]
    return [sys.executable, "-m", "akgs.main", *dd, "serve"]


def _ensure_streams() -> None:
    """Write the server's output to logs/server.log.

    pythonw.exe / GUI launches have no console (stdout/stderr are None), and the desktop shell discards the
    packaged sidecar's pipes, so without this nothing would be kept when something goes wrong. Crashes in C code
    (FFmpeg/OpenCV) are written there too (faulthandler)."""
    frozen = getattr(sys, "frozen", False)
    if not (frozen or sys.stdout is None or sys.stderr is None):
        return
    path = get_config().sub("logs") / "server.log"
    try:
        if path.exists() and path.stat().st_size > 5 * 1024 * 1024:
            path.replace(path.with_suffix(".log.1"))
    except OSError:
        pass
    log = open(path, "a", buffering=1, encoding="utf-8", errors="replace")
    if frozen or sys.stdout is None:
        sys.stdout = log
    if frozen or sys.stderr is None:
        sys.stderr = log
    try:
        import faulthandler
        faulthandler.enable(file=log, all_threads=True)
    except Exception:  # noqa: BLE001
        pass
    from datetime import datetime, timezone
    print(f"--- start {datetime.now(timezone.utc).isoformat()} pid={__import__('os').getpid()}", flush=True)


def serve(args) -> None:
    _ensure_streams()
    import uvicorn
    from .api.app import create_app
    cfg = get_config()
    if args.port:
        cfg.boot.port = args.port
    if args.host:
        cfg.boot.bind_host = args.host
    kw = {}
    if cfg.boot.https_enabled:
        from .network import ensure_self_signed
        c, k = ensure_self_signed()
        kw = {"ssl_certfile": cfg.boot.tls_cert or str(c), "ssl_keyfile": cfg.boot.tls_key or str(k)}
    from .network import access_urls
    print(f"AK Growth Studio {__version__} - data: {cfg.data_dir}")
    for u in access_urls():
        print(f"  open: {u}")
    app = create_app()
    from . import hotpatch
    hotpatch.started()
    uvicorn.run(app, host=cfg.boot.bind_host, port=cfg.boot.port, log_level="warning", **kw)


def status(_args) -> None:
    import httpx
    cfg = get_config()
    scheme = "https" if cfg.boot.https_enabled else "http"
    try:
        r = httpx.get(f"{scheme}://127.0.0.1:{cfg.boot.port}/api/ping", timeout=3, verify=False)
        up = r.status_code == 200
    except httpx.HTTPError:
        up = False
    from .network import access_urls
    print(json.dumps({"running": up, "port": cfg.boot.port, "data_dir": str(cfg.data_dir), "urls": access_urls(),
                      "service_installed": service_installed()}, indent=2))


def service_installed() -> bool:
    s = platform.system()
    if s == "Darwin":
        return LAUNCH_AGENT.exists()
    if s == "Windows":
        return subprocess.run(["schtasks", "/Query", "/TN", WIN_TASK], capture_output=True).returncode == 0
    return SYSTEMD_UNIT.exists()


def service(args) -> None:
    s = platform.system()
    cmd = _exe_cmd()
    if args.action == "install":
        if s == "Darwin":
            LAUNCH_AGENT.parent.mkdir(parents=True, exist_ok=True)
            prog = "".join(f"<string>{c}</string>" for c in cmd)
            log = get_config().sub("logs")
            LAUNCH_AGENT.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.akgrowth.studio{_SUFFIX}</string>
<key>ProgramArguments</key><array>{prog}</array>
<key>RunAtLoad</key><true/><key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
<key>StandardOutPath</key><string>{log}/service.log</string><key>StandardErrorPath</key><string>{log}/service.err</string>
</dict></plist>""")
            subprocess.run(["launchctl", "load", "-w", str(LAUNCH_AGENT)])
        elif s == "Windows":
            subprocess.run(["schtasks", "/Create", "/F", "/SC", "ONLOGON", "/RL", "LIMITED", "/TN", WIN_TASK, "/TR",
                            " ".join(f'"{c}"' for c in cmd)], check=True)
        else:
            SYSTEMD_UNIT.parent.mkdir(parents=True, exist_ok=True)
            SYSTEMD_UNIT.write_text(f"[Unit]\nDescription=AK Growth Studio\nAfter=network-online.target\n\n[Service]\n"
                                    f"ExecStart={' '.join(cmd)}\nRestart=on-failure\n\n[Install]\nWantedBy=default.target\n")
            if shutil.which("systemctl"):
                subprocess.run(["systemctl", "--user", "daemon-reload"])
                subprocess.run(["systemctl", "--user", "enable", "--now", "ak-growth-studio"])
        print("Background service installed - starts at login.")
    elif args.action == "uninstall":
        if s == "Darwin" and LAUNCH_AGENT.exists():
            subprocess.run(["launchctl", "unload", "-w", str(LAUNCH_AGENT)])
            LAUNCH_AGENT.unlink()
        elif s == "Windows":
            subprocess.run(["schtasks", "/Delete", "/F", "/TN", WIN_TASK])
        elif SYSTEMD_UNIT.exists():
            if shutil.which("systemctl"):
                subprocess.run(["systemctl", "--user", "disable", "--now", "ak-growth-studio"])
            SYSTEMD_UNIT.unlink()
        print("Background service removed. Your data folder was left untouched: " + str(get_config().data_dir))


def do_backup(_args) -> None:
    from .db import init_db
    from .backup import create_backup
    init_db()
    print(create_backup("manual"))


def do_restore(args) -> None:
    from .backup import restore_backup
    print(json.dumps(restore_backup(Path(args.file)), indent=2, default=str))


def run_once(_args) -> None:
    from .db import init_db
    from .jobs import handlers  # noqa: F401
    from .jobs.core import drain, ensure_schedules, reconcile_schedules
    from .db import session_scope
    init_db()
    with session_scope() as db:
        ensure_schedules(db)
        reconcile_schedules(db)
    print(f"processed {drain(200)} job(s)")


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="akgs", description="AK Growth Studio")
    p.add_argument("--data-dir")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd")
    sp = sub.add_parser("serve")
    sp.add_argument("--port", type=int)
    sp.add_argument("--host")
    sp.set_defaults(fn=serve)
    sub.add_parser("status").set_defaults(fn=status)
    sv = sub.add_parser("service")
    sv.add_argument("action", choices=["install", "uninstall"])
    sv.set_defaults(fn=service)
    sub.add_parser("backup").set_defaults(fn=do_backup)
    rs = sub.add_parser("restore")
    rs.add_argument("file")
    rs.set_defaults(fn=do_restore)
    sub.add_parser("run-once").set_defaults(fn=run_once)
    args = p.parse_args(argv)
    if args.data_dir:
        os.environ["AKGS_DATA_DIR"] = args.data_dir
    if not getattr(args, "fn", None):
        args = p.parse_args(["serve"])
    args.fn(args)


if __name__ == "__main__":
    main()
