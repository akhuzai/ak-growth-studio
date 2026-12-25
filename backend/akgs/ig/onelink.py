"""A public address for ONE video file (or the pictures of one post), for the few minutes Instagram needs to fetch it.

Trial Reels only work when Instagram fetches the file itself from a public https address (video_url). Nothing else on the computer is reachable:
a separate small server answers one random path with one file, and a free tunnel without an account (localhost.run, else Cloudflare's quick tunnel)
points at that server only. Both are stopped as soon as Instagram has the file."""
from __future__ import annotations

import contextlib
import hashlib
import os
import platform
import re
import secrets
import shutil
import socket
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
LHR = re.compile(r"https://[a-z0-9-]+\.lhr\.(?:life|rocks|pro)")
DNS = ("https://dns.google/resolve", "https://cloudflare-dns.com/dns-query", "https://dns.nextdns.io/dns-query")
FIRST_LOOK, BETWEEN = 20, 30                    # seconds before the first resolver is asked, and between two of them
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


def _handler(files: dict[str, Path]):

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, body: bool) -> None:
            path = files.get(self.path.split("?")[0][1:])
            if path is None:
                self.send_error(404)
                return
            size = path.stat().st_size
            a, b, code = 0, size - 1, 200
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
            if m and (m[1] or m[2]):
                a, b = (int(m[1]), min(size - 1, int(m[2]) if m[2] else size - 1)) if m[1] else (max(0, size - int(m[2])), size - 1)
                if a > b:
                    self.send_error(416)
                    return
                code = 206
            self.send_response(code)
            self.send_header("Content-Type", "image/jpeg" if path.suffix == ".jpg" else "video/mp4")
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


def beside(name: str, i: int) -> str:
    """The address of picture number i of the same post (0 is the address itself)."""
    return f"{name[:-4]}-{i}{name[-4:]}" if i else name


@contextlib.contextmanager
def local(path: Path, more: tuple[Path, ...] = ()):
    """(port, name) of the one-file server on this computer. The other pictures of a post are beside it (see beside)."""
    name = secrets.token_urlsafe(24) + (".jpg" if path.suffix == ".jpg" else ".mp4")
    files = {name: path, **{beside(name, i): p for i, p in enumerate(more, 1)}}
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _handler(files))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield srv.server_address[1], name
    finally:
        srv.shutdown()
        srv.server_close()


def _env() -> dict:
    return {k: v for k, v in os.environ.items() if not k.startswith(("DYLD_", "LD_", "_MEI", "_PYI", "PYTHON"))}


def _ssh(d: Path, port: int) -> list[str]:
    """localhost.run: free, no account, through the ssh that is already on the computer. None of his keys, hosts or settings are used."""
    exe = shutil.which("ssh") or "/usr/bin/ssh"
    null = "NUL" if sys.platform == "win32" else "/dev/null"
    opts = ("StrictHostKeyChecking=accept-new", f'UserKnownHostsFile="{d / "known_hosts"}"', "IdentitiesOnly=yes", f"IdentityFile={null}", "IdentityAgent=none", "ExitOnForwardFailure=yes",
            "ServerAliveInterval=15", "ConnectTimeout=20", "ForwardAgent=no")
    return [exe, "-T", "-F", null, *(x for o in opts for x in ("-o", o)), "-R", f"80:127.0.0.1:{port}", "nokey@localhost.run"]


@contextlib.contextmanager
def _process(cmd: list[str], log: Path):
    with log.open("wb") as lf:
        p = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, stdin=subprocess.PIPE, env=_env())  # noqa: S603 - fixed commands only
        try:
            yield p
        finally:
            p.terminate()
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()


@contextlib.contextmanager
def public(path: Path, wait_s: float = 180, more: tuple[Path, ...] = ()):
    """The https address of this one file, read back from outside before it is handed out. Two free services; the second when the first fails."""
    d = get_config().data_dir / "tunnel"
    d.mkdir(parents=True, exist_ok=True)
    size, said = path.stat().st_size, []
    with local(path, more) as (port, name):
        log = d / "ssh.log"
        with _process(_ssh(d, port), log) as p:
            try:
                url = _simple(p, log, name, size, 60)
            except NoLink as e:
                url = None
                said.append(f"localhost.run: {e}")
            if url:
                yield url
                return
        try:
            exe = binary()
            empty = d / "empty.yml"                      # never a tunnel configuration he may have of his own
            empty.write_text("")
            log = d / "tunnel.log"
            with _process([str(exe), "tunnel", "--config", str(empty), "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"], log) as p:
                url = _address(p, log, name, size, wait_s)
                yield url
        except NoLink as e:
            raise NoLink(" | ".join([*said, f"cloudflare: {e}"])) from e


def _simple(p: subprocess.Popen, log: Path, name: str, size: int, wait_s: float) -> str:
    """The address that localhost.run printed, once the file really comes back from it."""
    end, why = time.time() + wait_s, "no address"
    while time.time() < end:
        text = log.read_text(errors="replace")
        m = LHR.search(text)
        if p.poll() is not None:
            raise NoLink("stopped: " + " ".join(text.split())[-150:])
        if m:
            try:
                with httpx.Client(timeout=15, transport=TRANSPORT) as c:
                    r = c.get(f"{m[0]}/{name}", headers={"Range": "bytes=0-0"})
                if r.status_code == 206 and r.headers.get("content-range", "").endswith(f"/{size}"):
                    return f"{m[0]}/{name}"
                why = f"HTTP {r.status_code}"
            except httpx.HTTPError as e:
                why = f"{type(e).__name__}: {e}"[:120]
        time.sleep(2)
    raise NoLink(why if why != "no address" else "no address: " + " ".join(log.read_text(errors="replace").split())[-150:])


def _named(c: httpx.Client, i: int, host: str) -> bool:
    return bool(c.get(DNS[i], params={"name": host, "type": "A"}, headers={"Accept": "application/dns-json"}).json().get("Answer"))


def _reaches(c: httpx.Client, host: str, name: str, size: int) -> str | None:
    """Ask Cloudflare itself for the file, without looking the new name up. None when the file is there, else what came back."""
    ip = socket.gethostbyname("api.trycloudflare.com")
    r = c.get(f"https://{ip}/{name}", headers={"Host": host, "Range": "bytes=0-0"}, extensions={"sni_hostname": host})
    return None if r.status_code == 206 and r.headers.get("content-range", "").endswith(f"/{size}") else f"HTTP {r.status_code}"


def _address(p: subprocess.Popen, log: Path, name: str, size: int, wait_s: float) -> str:
    """A resolver that is asked before the name exists remembers "missing" for many minutes. So: first the tunnel itself, then a pause,
    then every public resolver at most once, far apart."""
    end, host, edge, asked = time.time() + wait_s, None, "not asked", 0
    while time.time() < end:
        if p.poll() is not None:
            raise NoLink("the tunnel stopped: " + log.read_text(errors="replace")[-200:])
        text = log.read_text(errors="replace")
        m = PUBLIC.search(text)
        if not (m and "Registered tunnel connection" in text):
            time.sleep(1)
            continue
        host = m[0][8:]
        try:
            with httpx.Client(timeout=15, transport=TRANSPORT) as c:
                if edge is not None:
                    edge = _reaches(c, host, name, size)
                    time.sleep(3 if edge else FIRST_LOOK)
                    continue
                if asked < len(DNS):
                    asked += 1
                    if _named(c, asked - 1, host):
                        return f"https://{host}/{name}"
                    time.sleep(BETWEEN)
                    continue
                break
        except (httpx.HTTPError, OSError, ValueError) as e:
            if edge is not None:
                edge = f"{type(e).__name__}: {e}"[:120]
            time.sleep(3)
    if host is None:
        raise NoLink("the tunnel gave no address")
    raise NoLink(f"the tunnel did not answer ({edge})" if edge else f"the name was not known to {asked} resolvers")


def selftest() -> None:
    """The whole way with a meaningless little file: install, tunnel, read it back from outside. Raises NoLink."""
    d = get_config().data_dir / "tunnel"
    d.mkdir(parents=True, exist_ok=True)
    f = d / "test.bin"
    f.write_bytes(secrets.token_bytes(2048))
    try:
        with public(f):
            pass
    finally:
        f.unlink(missing_ok=True)
