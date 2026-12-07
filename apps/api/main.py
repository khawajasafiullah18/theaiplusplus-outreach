"""FastAPI entrypoint.

Dev:  uvicorn apps.api.main:app --reload --port 8000
Prod: build the web app, then this serves apps/web/dist at /
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import settings
from .auth import SessionMiddleware, auth_configured, purge_expired
from .db import init_db, log_event
from .routes import router
from .services import templates as tpl_svc

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
)
log = logging.getLogger("outreach")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_dirs()
    init_db()
    sync = tpl_svc.sync_templates()
    log.info("db ready at %s (seeded %s templates, retired %s)",
             settings.db_file(), sync["seeded"], len(sync["retired"]))
    if sync["retired"]:
        log_event("system", "Retired templates from old segments",
                  ", ".join(sync["retired"][:20]), level="warn")
    log_event("system", "api started")
    purge_expired()
    if not auth_configured():
        log.warning("AUTH_PASSWORD_HASH is not set — the dashboard will refuse "
                    "every login. Set it in .env (see apps/api/auth.py).")
    yield
    log.info("api shutting down")


app = FastAPI(title="Instagram Outreach Agent", version="1.0.0", lifespan=lifespan)

# Order matters: the session gate must wrap the API and the /artifacts mount,
# so it is added before those are registered. CORS is added after it so that
# preflight responses still carry the CORS headers.
app.add_middleware(SessionMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173",
                   "http://localhost:4173", "http://127.0.0.1:4173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)

# run artifacts (screenshots, DOM snapshots) served for the UI
settings.artifacts_dir.mkdir(parents=True, exist_ok=True)
app.mount("/artifacts", StaticFiles(directory=str(settings.artifacts_dir)), name="artifacts")

WEB_DIST = settings.root / "apps" / "web" / "dist"
if WEB_DIST.exists():
    app.mount("/assets", StaticFiles(directory=str(WEB_DIST / "assets")), name="assets")

    @app.get("/{full_path:path}")
    async def spa(full_path: str):
        candidate = WEB_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        index = WEB_DIST / "index.html"
        if index.exists():
            # Never let the shell be cached: it references hashed bundles, so a
            # stale index.html silently serves an old UI after a rebuild.
            return FileResponse(index, headers={"Cache-Control": "no-store, must-revalidate"})
        return JSONResponse({"detail": "UI not built"}, status_code=404)
