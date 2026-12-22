"""His own AI, on his own computer. The app installs and runs Ollama itself (free, open source, official GitHub release, checksum verified),
downloads open models that fit this machine, tests them on his real data (ai/bench.py) and uses the winner. Nothing leaves the computer.

Work split: text generation on the GPU (Metal / CUDA, done by Ollama), embeddings for memory search on the CPU, one generation at a time.
Background thinking steps aside while the computer is short of memory, on battery, or while he is waiting for an answer in the chat."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import zipfile
from contextlib import contextmanager
from pathlib import Path

import httpx
from sqlalchemy.orm import Session

from .. import activity, settings
from ..config import get_config

log = logging.getLogger("akgs.local")
K_STATE, K_MODEL, K_ROUTES, K_CAND, K_BENCH = "ai.local_state", "ai.local_model", "ai.local_routes", "ai.local_candidates", "ai.local_bench"
RELEASE = "https://api.github.com/repos/ollama/ollama/releases/latest"
ASSET = {"darwin": ("ollama-darwin.tgz",), "linux": ("ollama-linux-amd64.tgz",), "win32": ("ollama-windows-amd64.zip",)}
PORT = 11435                                  # its own port: a separately installed Ollama (11434) is used as it is, never touched
EMBED = "embeddinggemma"                      # 100+ languages, about 0.6 GB, fast enough on the CPU
# (model, download in GB, memory it needs in GB while running). Sizes as published by Ollama; the real ones are measured by the test.
CATALOG = [("qwen3.5:4b", 3.3, 4.5), ("qwen3.5:9b", 6.6, 8.0), ("gemma4:e4b", 6.6, 8.0), ("gemma4:12b", 8.0, 9.8), ("qwen3.8:27b", 16.8, 20.0)]
NAME = re.compile(r"^[a-z0-9][a-z0-9._/-]{1,60}(:[A-Za-z0-9._-]{1,40})?$")
TRANSPORT: httpx.BaseTransport | None = None  # tests
_proc: subprocess.Popen | None = None
_busy: dict = {}                              # progress shown on the page while a download runs
_gpu = threading.Lock()                       # one generation at a time
_asked_at = 0.0                               # when he last started waiting for an answer; 0 = he is not waiting


class Wait(RuntimeError):
    """Not now: background work gives way."""


def root() -> Path:
    p = get_config().data_dir / "localai"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _run(*cmd: str, timeout: float = 15) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


# --------------------------------------------------------------------------- the machine
_hw: dict | None = None


def hardware() -> dict:
    global _hw
    if _hw:
        return _hw
    h: dict = {"os": sys.platform, "arch": platform.machine(), "cores": os.cpu_count(), "cpu": platform.processor() or None, "ram_gb": None, "gpu": None, "vram_gb": None, "shared": False}
    if sys.platform == "darwin":
        h["ram_gb"] = round(int(_run("/usr/sbin/sysctl", "-n", "hw.memsize") or 0) / 2**30, 1) or None
        h["cpu"] = _run("/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string").strip() or None
        try:
            g = json.loads(_run("/usr/sbin/system_profiler", "SPDisplaysDataType", "-json", timeout=30))["SPDisplaysDataType"][0]
            h["gpu"] = f"{g.get('sppci_model') or h['cpu']}, {g.get('sppci_cores')} GPU cores"
        except (ValueError, KeyError, IndexError):
            h["gpu"] = h["cpu"]
        if h["ram_gb"]:                                          # Apple Silicon: one memory; macOS lets the GPU use about 2/3 (3/4 above 36 GB)
            h["shared"], h["vram_gb"] = True, round(h["ram_gb"] * (0.67 if h["ram_gb"] <= 36 else 0.75), 1)
    else:
        try:
            h["ram_gb"] = round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1)
        except (ValueError, OSError, AttributeError):
            pass
        q = _run("nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits").strip().split("\n")[0]
        if "," in q:
            n, v = q.rsplit(",", 1)
            h["gpu"], h["vram_gb"] = n.strip(), round(float(v) / 1024, 1)
    _hw = h
    return h


def load() -> dict:
    """How busy the computer is right now."""
    out: dict = {"pressure": None, "battery": False, "idle_s": None}
    if sys.platform == "darwin":
        p = _run("/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level", timeout=5).strip()
        out["pressure"] = {"1": "normal", "2": "high", "4": "critical"}.get(p)
        out["battery"] = "Battery Power" in _run("/usr/bin/pmset", "-g", "batt", timeout=5)
        m = re.search(r'"HIDIdleTime"\s*=\s*(\d+)', _run("/usr/sbin/ioreg", "-c", "IOHIDSystem", "-d", "4", timeout=5))
        out["idle_s"] = int(int(m.group(1)) / 1e9) if m else None
    return out


def fits(models: list[tuple[str, float, float]] | None = None) -> list[str]:
    """The catalog models this computer can hold and still be usable, small first."""
    h = hardware()
    room = h["vram_gb"] * (0.8 if h["shared"] else 1) if h["vram_gb"] else (h["ram_gb"] or 8) * 0.6     # shared memory: his other apps live there too
    return [n for n, _d, need in models or CATALOG if need <= room]


# --------------------------------------------------------------------------- the engine
def _http(timeout: float = 10) -> httpx.Client:
    return httpx.Client(transport=TRANSPORT, timeout=timeout, follow_redirects=True)


def _alive(base: str) -> str | None:
    try:
        with _http(3) as c:
            r = c.get(f"{base}/api/version")
        return r.json().get("version") if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None


def base(db: Session) -> str:
    cfg = (settings.get(db, "ai.providers") or {}).get("ollama") or {}
    return (cfg.get("base_url") or f"http://127.0.0.1:{PORT}").rstrip("/")


def _binary() -> Path | None:
    for p in sorted(root().glob("engine-*/**/ollama*"), reverse=True):
        if p.name in ("ollama", "ollama.exe") and p.is_file():
            return p
    return None


def install(db: Session) -> str:
    """Download the official build, check its SHA-256 against the one GitHub publishes, unpack it inside the app's own folder."""
    names = ASSET.get(sys.platform) or ()
    with _http(30) as c:
        rel = c.get(RELEASE, headers={"Accept": "application/vnd.github+json"}).json()
    asset = next((a for n in names for a in rel.get("assets") or [] if a.get("name") == n), None)
    if asset is None:
        raise RuntimeError(f"no Ollama build for this system in {rel.get('tag_name') or 'the latest release'}")
    want = str(asset.get("digest") or "")
    if not want.startswith("sha256:"):
        raise RuntimeError("the release has no checksum, not installing it")
    ver, tmp = re.sub(r"[^\w.-]", "", str(rel["tag_name"])), root() / "download.part"
    if shutil.disk_usage(root()).free < 30 * 2**30:
        raise RuntimeError("less than 30 GB free on the disk")
    sha, got = hashlib.sha256(), 0
    with _http(120) as c, c.stream("GET", asset["browser_download_url"]) as r, tmp.open("wb") as f:
        r.raise_for_status()
        for b in r.iter_bytes(1 << 20):
            f.write(b)
            sha.update(b)
            got += len(b)
            _busy.update(step="engine", pct=round(100 * got / max(1, asset.get("size") or got)))
    if "sha256:" + sha.hexdigest() != want:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("the downloaded engine does not match its checksum")
    out = root() / f"engine-{ver}"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir()
    if names[0].endswith(".zip"):
        with zipfile.ZipFile(tmp) as z:
            if any(n.startswith("/") or ".." in Path(n).parts for n in z.namelist()):
                raise RuntimeError("unsafe archive")
            z.extractall(out)
    else:
        with tarfile.open(tmp) as t:
            t.extractall(out, filter="data")
    tmp.unlink(missing_ok=True)
    b = _binary()
    if b is None:
        raise RuntimeError("the engine file is missing in the download")
    b.chmod(0o755)
    activity.log(db, "ai_engineer", "Local AI engine installed", "ok", source="github.com/ollama/ollama", result=ver, evidence={"sha256": want, "file": asset["name"]})
    return ver


def start(db: Session) -> str | None:
    """The version of a running engine, starting ours when none answers."""
    global _proc
    for url in (base(db), f"http://127.0.0.1:{PORT}", "http://127.0.0.1:11434"):
        v = _alive(url)
        if v:
            _use(db, url)
            return v
    b = _binary()
    if b is None:
        return None
    env = {k: v for k, v in os.environ.items() if not k.startswith(("DYLD_", "LD_", "_MEI", "_PYI", "PYTHON"))}
    env.update(OLLAMA_HOST=f"127.0.0.1:{PORT}", OLLAMA_MODELS=str(root() / "models"), OLLAMA_MAX_LOADED_MODELS="2", OLLAMA_NUM_PARALLEL="1",
               OLLAMA_KEEP_ALIVE="5m", OLLAMA_FLASH_ATTENTION="1", OLLAMA_KV_CACHE_TYPE="q8_0", OLLAMA_NO_CLOUD="1")
    logf = (root() / "engine.log").open("wb")
    _proc = subprocess.Popen([str(b), "serve"], env=env, stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,  # noqa: S603 - our own verified file
                             cwd=str(b.parent), **({"start_new_session": True} if os.name != "nt" else {}))
    for _ in range(40):
        time.sleep(0.5)
        v = _alive(f"http://127.0.0.1:{PORT}")
        if v:
            _use(db, f"http://127.0.0.1:{PORT}")
            return v
        if _proc.poll() is not None:
            break
    tail = (root() / "engine.log").read_bytes()[-300:].decode("utf-8", "replace")
    raise RuntimeError(f"the engine did not start: {tail}")


def _use(db: Session, url: str) -> None:
    cfg = dict(settings.get(db, "ai.providers") or {})
    o = dict(cfg.get("ollama") or {})
    if o.get("base_url") != url or not o.get("enabled"):
        cfg["ollama"] = {**o, "enabled": True, "base_url": url}
        settings.set_(db, "ai.providers", cfg)


def installed(db: Session) -> dict[str, float]:
    """{model: size in GB} on this computer."""
    try:
        with _http(10) as c:
            ms = c.get(f"{base(db)}/api/tags").json().get("models") or []
        return {re.sub(r":latest$", "", m["name"]): round((m.get("size") or 0) / 1e9, 1) for m in ms}
    except (httpx.HTTPError, ValueError, KeyError):
        return {}


def pull(db: Session, model: str) -> None:
    if not NAME.match(model) or model.endswith("cloud"):
        raise ValueError("not a local model name")
    url = base(db)
    db.commit()
    with _http(180) as c, c.stream("POST", f"{url}/api/pull", json={"model": model}) as r:
        r.raise_for_status()
        for ln in r.iter_lines():
            d = json.loads(ln) if ln.strip() else {}
            if d.get("error"):
                raise RuntimeError(f"{model}: {d['error'][:200]}")
            if d.get("total"):
                _busy.update(step=model, pct=round(100 * (d.get("completed") or 0) / d["total"]))
    activity.log(db, "ai_engineer", f"Model downloaded: {model}", "ok", source="ollama.com", result=f"{installed(db).get(model)} GB")


def remove(db: Session, model: str) -> None:
    with _http(30) as c:
        c.request("DELETE", f"{base(db)}/api/delete", json={"model": model})


def candidates(db: Session) -> list[str]:
    mine = [m for m in settings.get(db, K_CAND) or [] if isinstance(m, str) and NAME.match(m)]
    return mine or fits()[-3:]


# --------------------------------------------------------------------------- sharing the machine
@contextmanager
def turn(interactive: bool, exam: bool = False):
    """One generation at a time. He goes first; background work leaves when the computer needs its memory."""
    global _asked_at
    if interactive:
        _asked_at = time.time()
    else:
        if time.time() - _asked_at < 300:                      # a flag that was never cleared must not stop the company
            raise Wait("he is talking to the assistant")
        x = load()
        if exam:                                               # a new model has to be loaded once to be measured
            x["pressure"] = None
        if x["battery"] or x["pressure"] == "critical" or (x["pressure"] == "high" and (x["idle_s"] or 0) < 120):
            raise Wait("on battery" if x["battery"] else "the computer needs its memory")
    if not _gpu.acquire(timeout=240 if interactive else 60):
        _asked_at = 0.0
        raise Wait("another answer is being written")
    try:
        yield
    finally:
        _gpu.release()
        if interactive:
            _asked_at = 0.0


def embed(db: Session, texts: list[str]) -> list[list[float]] | None:
    """Meaning vectors, on the CPU so the graphics card stays free for thinking."""
    if not texts or EMBED not in installed(db):
        return None
    try:
        with _http(120) as c:
            r = c.post(f"{base(db)}/api/embed", json={"model": EMBED, "input": [t[:1500] for t in texts], "options": {"num_gpu": 0}, "keep_alive": "10m"})
        v = r.json().get("embeddings") if r.status_code == 200 else None
        return v if v and len(v) == len(texts) else None
    except (httpx.HTTPError, ValueError):
        return None


def ears(db: Session) -> str | None:
    """The installed model that understands speech."""
    return next((m for m in installed(db) if m.startswith(("gemma4:e2b", "gemma4:e4b", "gemma4:12b"))), None)


def hear(db: Session, data: bytes) -> str:
    """His voice as text, on this computer. Any recording format; the sound is not kept."""
    from ..media.probe import ffmpeg_bin
    m = ears(db)
    if m is None:
        raise RuntimeError("السمع للحين ما نزل. جرب بعد شوي")
    p = subprocess.run([ffmpeg_bin(), "-v", "error", "-i", "pipe:0", "-vn", "-ac", "1", "-ar", "16000", "-t", "120", "-f", "wav", "pipe:1"], input=data, capture_output=True, timeout=60)  # noqa: S603
    if p.returncode or len(p.stdout) < 8000:                       # an iPhone video keeps its index at the end: a pipe cannot seek back to it
        tmp = root() / "voice.tmp"
        tmp.write_bytes(data)
        try:
            p = subprocess.run([ffmpeg_bin(), "-v", "error", "-i", str(tmp), "-vn", "-ac", "1", "-ar", "16000", "-t", "120", "-f", "wav", "pipe:1"], capture_output=True, timeout=60)  # noqa: S603
        finally:
            tmp.unlink(missing_ok=True)
    if p.returncode or len(p.stdout) < 8000:
        raise RuntimeError("ما سمعت شي بالتسجيل")
    url = base(db)
    db.commit()
    with turn(True), _http(180) as c:
        r = c.post(f"{url}/v1/audio/transcriptions", data={"model": m, "response_format": "json"}, files={"file": ("voice.wav", p.stdout, "audio/wav")})
    if r.status_code != 200:
        raise RuntimeError(f"ما قدرت أفهم الصوت: {r.text[:150]}")
    return str(r.json().get("text") or "").strip()[:4000]


# --------------------------------------------------------------------------- set up step by step, by itself
_setup = threading.Lock()


def work(db: Session, minutes: float = 25) -> dict:
    """The job: step after step until nothing is left. Never two at once: they would take both general workers and measure each other."""
    if not _setup.acquire(blocking=False):
        return {"already_running": True}
    try:
        t0, total, r = time.time(), {}, {}
        while time.time() - t0 < minutes * 60:
            r = tick(db)
            db.commit()
            for k in ("installed", "models", "tested", "samples"):
                if r.get(k):
                    total[k] = total.get(k, 0) + 1
            if not (r.get("installed") or r.get("models") or r.get("tested") or r.get("skipped")):
                break
        return {**r, **total}
    finally:
        _setup.release()


def tick(db: Session) -> dict:
    """One step per call: engine -> memory model -> each candidate -> test -> choose. Safe to stop at any point and go on later."""
    from . import bench
    st = dict(settings.get(db, K_STATE) or {})
    done: dict = {}
    try:
        v = start(db)
        if v is None:
            _busy.update(step="engine", pct=0)
            db.commit()
            done = {"installed": 1, "version": install(db)}
            db.commit()
            v = start(db)
        st.update(version=v, error=None)
        have = installed(db)
        todo = [m for m in (EMBED, *candidates(db)) if m not in have and m not in (st.get("skip") or {})]
        if todo:
            m = todo[0]
            _busy.update(step=m, pct=0)
            try:
                pull(db, m)
                done["models"] = 1
            except (RuntimeError, httpx.HTTPStatusError) as e:      # a wrong name must not block the others
                st["skip"] = {**(st.get("skip") or {}), m: str(e)[:200]}
                done["skipped"] = 1
        else:
            for m in candidates(db):
                if m in have and bench.due(db, m):
                    _busy.update(step=f"test {m}", pct=None)
                    db.commit()
                    done = {"tested": 1, "model": m, **bench.run(db, m)}
                    break
        best = bench.choose(db)
        if best and not done:                                    # nothing else to do: prepare the reply samples once
            done = {"samples": int(bench.reply_samples(db, best))}
        st["ready"] = bool(settings.get(db, K_MODEL))
        left = len([m for m in (EMBED, *candidates(db)) if m not in installed(db) and m not in (st.get("skip") or {})])
        done["left"] = left
    except Wait as e:
        done["waiting"] = str(e)
    except (RuntimeError, OSError, httpx.HTTPError, tarfile.TarError, zipfile.BadZipFile, ValueError) as e:
        st["error"] = str(e)[:300]
        activity.log(db, "ai_engineer", "Local AI step failed", "warn", error=str(e)[:300])
        done["error"] = str(e)[:200]
    finally:
        _busy.clear()
    settings.set_(db, K_STATE, st)
    return done


def status(db: Session) -> dict:
    st = settings.get(db, K_STATE) or {}
    return {"machine": hardware(), "engine": st.get("version"), "error": st.get("error"), "skipped": st.get("skip") or {}, "now": dict(_busy) or None,
            "model": settings.get(db, K_MODEL), "routes": settings.get(db, K_ROUTES) or {}, "candidates": candidates(db), "installed": installed(db) if st.get("version") else {},
            "tests": settings.get(db, K_BENCH) or {}, "free_only": settings.get(db, "ai.free_only"), "replies": settings.get(db, "ai.local_replies"), "ears": ears(db) if st.get("version") else None}


# --------------------------------------------------------------------------- awake while he sleeps
_caf: subprocess.Popen | None = None


def keep_awake(db: Session) -> bool:
    """While plugged in, the Mac does not fall asleep by itself (the screen still does). A closed lid always sleeps."""
    global _caf
    if sys.platform != "darwin" or not settings.get(db, "system.keep_awake", True):
        if _caf and _caf.poll() is None:
            _caf.terminate()
        return False
    if _caf is None or _caf.poll() is not None:
        try:
            _caf = subprocess.Popen(["/usr/bin/caffeinate", "-s", "-w", str(os.getpid())], stdin=subprocess.DEVNULL)  # noqa: S603
        except OSError:
            return False
    return True
