"""FastAPI application factory."""
from __future__ import annotations

from contextlib import asynccontextmanager
import os
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .. import __version__
from ..config import get_config
from ..network import is_private_client

STATIC_DIRS = [Path(__file__).resolve().parents[1] / "static", Path(__file__).resolve().parents[3] / "frontend" / "dist"]
MAX_BODY = 5 * 1024 * 1024

CSP = ("default-src 'self'; img-src 'self' data: blob: https://*.cdninstagram.com https://*.fbcdn.net; "
       "media-src 'self' blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; "
       "frame-ancestors 'none'; base-uri 'self'; form-action 'self'")


def static_dir() -> Path | None:
    try:  # an owner-approved UI bundle (Developer page) is served instead of the bundled interface
        from .. import hotpatch
        if hotpatch.ui_active() and not os.environ.get("AKGS_NO_PATCHES"):
            return hotpatch.ui_root()
    except Exception:  # noqa: BLE001
        pass
    for d in STATIC_DIRS:
        if (d / "index.html").exists():
            return d
    return None


def create_app(start_background: bool = True) -> FastAPI:
    from ..app_state import state
    from ..db import init_db

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db()
        from ..db import SessionLocal
        from ..office.models import ensure as ensure_office
        with SessionLocal() as s:
            ensure_office(s)
        if start_background:
            state.start_background()
            cfg = get_config()
            if cfg.boot.mdns_enabled:
                from ..network import mdns
                mdns.start(cfg.boot.port)
        yield
        if start_background:
            from ..network import mdns
            mdns.stop()
            state.stop_background()

    app = FastAPI(title="AK Growth Studio", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None,
                  openapi_url="/api/openapi.json")
    cfg = get_config()
    if cfg.boot.allowed_origins:
        app.add_middleware(CORSMiddleware, allow_origins=cfg.boot.allowed_origins, allow_credentials=True,
                           allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Content-Type", "X-CSRF-Token"])

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = request.client.host if request.client else None
        # LAN-only: refuse public-internet clients, except the signature-verified webhook path in 'direct' mode.
        if not is_private_client(host) and not request.url.path.startswith("/api/webhooks/"):
            return JSONResponse({"detail": "This dashboard is only available on your local network"}, 403)
        cl = request.headers.get("content-length")
        if cl and cl.isdigit() and int(cl) > (8 * MAX_BODY if request.url.path == "/api/office/voice" else MAX_BODY):
            return JSONResponse({"detail": "Request too large"}, 413)
        resp = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(self), geolocation=()"
        resp.headers["Content-Security-Policy"] = CSP
        if request.url.path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    from . import (routes_auth, routes_brain, routes_community, routes_company, routes_content, routes_crosspost,
                   routes_dev, routes_office, routes_partners, routes_photos, routes_studio, routes_system)
    app.include_router(routes_auth.router)
    app.include_router(routes_brain.router)
    app.include_router(routes_crosspost.router)
    app.include_router(routes_crosspost.public)
    app.include_router(routes_content.router)
    app.include_router(routes_community.router)
    app.include_router(routes_company.router)
    app.include_router(routes_studio.router)
    app.include_router(routes_photos.router)
    app.include_router(routes_office.router)
    app.include_router(routes_partners.router)
    app.include_router(routes_system.router)
    app.include_router(routes_dev.router)
    app.include_router(routes_system.public)

    @app.get("/api/ping")
    def ping():
        from ..config import app_name, edition
        return {"ok": True, "app": app_name(), "edition": edition(), "version": __version__, "mode": get_config().boot.data_mode}

    sd = static_dir()
    if sd:
        if (sd / "assets").exists():
            app.mount("/assets", StaticFiles(directory=sd / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                return JSONResponse({"detail": "Not found"}, 404)
            f = (sd / path).resolve()
            if path and f.is_file() and f.parent == sd.resolve():
                return FileResponse(f)
            return FileResponse(sd / "index.html", headers={"Cache-Control": "no-cache"})
    return app
