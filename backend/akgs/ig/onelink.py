"""A public address for ONE video file, for the few minutes Instagram needs to fetch it.

Trial Reels only work when Instagram fetches the file itself from a public https address (video_url). Nothing else on the computer is reachable:
a separate small server answers one random path with one file, and Cloudflare's free quick tunnel (no account) points at that server only.
Both are stopped as soon as Instagram has the file."""
from __future__ import annotations

import contextlib
import hashlib
import platform
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx

from ..config import get_config

RELEASE = "https://api.github.com/repos/cloudflare/cloudflared/releases/latest"
TRANSPORT: httpx.BaseTransport | None = None      # tests
DNS = "https://cloudflare-dns.com/dns-query"
PUBLIC = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


class NoLink(Exception):
    """No public address right now; nothing was sent to Instagram."""


def _asset() -> str:
    arm = platform.machine().lower() in ("arm64", "aarch64")
    if sys.platform == "darwin":
        return f"cloudflared-darwin-{'arm64' if arm else 'amd64'}.tgz"
    if sys.platform == "win32":
        return "cloudflared-windows-amd64.exe"
    return f"cloudflared-linux-{'arm64' if arm else 'amd64'}"


def binary() -> Path:
    """The official build from Cloudflare's GitHub release, installed once, only when it matches the published SHA-256."""
    d = get_config().data_dir / "tunnel"
    d.mkdir(parents=True, exist_ok=True)
    exe = d / ("cloudflared.exe" if sys.platform == "win32" else "cloudflared")
    if exe.is_file():
        return exe
    try:
        with httpx.Client(timeout=120, follow_redirects=True, transport=TRANSPORT) as c:
            rel = c.get(RELEASE, headers={"Accept": "application/vnd.github+json"}).json()
            a = next((x for x in rel.get("assets") or [] if x.get("name") == _asset()), None)
            want = str((a or {}).get("digest") or "")
            if not want.startswith("sha256:"):
                raise NoLink("no verified tunnel build for this computer")
            r = c.get(a["browser_download_url"])
            r.raise_for_status()
    except httpx.HTTPError as e:
        raise NoLink(f"could not download the tunnel: {type(e).__name__}") from e
    if "sha256:" + hashlib.sha256(r.content).hexdigest() != want:
        raise NoLink("the downloaded tunnel does not match its checksum")
    tmp = d / "download.part"
    tmp.write_bytes(r.content)
    if a["name"].endswith(".tgz"):
        with tarfile.open(tmp) as t:
            f = next((m for m in t.getmembers() if m.isfile() and Path(m.name).name == "cloudflared"), None)
            if f is None:
                raise NoLink("the tunnel file is missing in the download")
            with (d / "new").open("wb") as o:
                shutil.copyfileobj(t.extractfile(f), o)
        tmp.unlink(missing_ok=True)
        (d / "new").replace(exe)
    else:
        tmp.replace(exe)
    exe.chmod(0o755)
    return exe


def _handler(path: Path, name: str):
    size = path.stat().st_size

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, body: bool) -> None:
            if self.path.split("?")[0] != f"/{name}":
                self.send_error(404)
                return
            a, b, code = 0, size - 1, 200
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
            if m and (m[1] or m[2]):
                a, b = (int(m[1]), min(size - 1, int(m[2]) if m[2] else size - 1)) if m[1] else (max(0, size - int(m[2])), size - 1)
                if a > b:
                    self.send_error(416)
                    return
                code = 206
            self.send_response(code)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(b - a + 1))
            if code == 206:
                self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
            self.end_headers()
            if body:
                left = b - a + 1
                with path.open("rb") as f, contextlib.suppress(ConnectionError):
                    f.seek(a)
                    while left > 0 and (x := f.read(min(1 << 20, left))):
                        self.wfile.write(x)
                        left -= len(x)

        def do_GET(self):  # noqa: N802
            self._send(True)

        def do_HEAD(self):  # noqa: N802
            self._send(False)
    return H


@contextlib.contextmanager
def local(path: Path):
    """(port, name) of the one-file server on this computer."""
    name = secrets.token_urlsafe(24) + ".mp4"
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _handler(path, name))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield srv.server_address[1], name
    finally:
        srv.shutdown()
        srv.server_close()


@contextlib.contextmanager
def public(path: Path, wait_s: float = 90):
    """The https address of this one file. Checked from outside before it is handed out."""
    exe = binary()
    with local(path) as (port, name):
        log = exe.parent / "tunnel.log"
        empty = exe.parent / "empty.yml"                 # never a tunnel configuration he may have of his own
        empty.write_text("")
        with log.open("wb") as lf:
            p = subprocess.Popen([str(exe), "tunnel", "--config", str(empty), "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"],  # noqa: S603 - verified file
                                 stdout=lf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
            try:
                yield _address(p, log, name, path.stat().st_size, wait_s)
            finally:
                p.terminate()
                try:
                    p.wait(10)
                except subprocess.TimeoutExpired:
                    p.kill()


def _address(p: subprocess.Popen, log: Path, name: str, size: int, wait_s: float) -> str:
    end, url, why = time.time() + wait_s, None, "no answer"
    while time.time() < end:
        if p.poll() is not None:
            raise NoLink("the tunnel stopped: " + log.read_text(errors="replace")[-200:])
        text = log.read_text(errors="replace")
        m = PUBLIC.search(text)
        if m and "Registered tunnel connection" in text:
            url = f"{m[0]}/{name}"
            try:
                with httpx.Client(timeout=15, transport=TRANSPORT) as c:
                    # ask a public resolver first: a name looked up too early is remembered as missing by the computer
                    if not c.get(DNS, params={"name": m[0][8:], "type": "A"}, headers={"Accept": "application/dns-json"}).json().get("Answer"):
                        why = "the name does not exist yet"
                    else:
                        r = c.get(url, headers={"Range": "bytes=0-0"})
                        if r.status_code == 206 and r.headers.get("content-range", "").endswith(f"/{size}"):
                            return url
                        why = f"HTTP {r.status_code}"
            except (httpx.HTTPError, ValueError) as e:
                why = f"{type(e).__name__}: {e}"[:120]
            time.sleep(2)
        time.sleep(1)
    raise NoLink(f"the public address did not answer ({why})" if url else "the tunnel gave no address")


def selftest() -> None:
    """The whole way with a meaningless little file: install, tunnel, read it back from outside. Raises NoLink."""
    f = binary().parent / "test.bin"
    f.write_bytes(secrets.token_bytes(2048))
    try:
        with public(f):
            pass
    finally:
        f.unlink(missing_ok=True)
