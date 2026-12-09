"""App FastAPI: API + frontend estático + scheduler en un solo proceso."""

from __future__ import annotations

import mimetypes
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from sqlalchemy import text

from kairos import __version__
from kairos.api import (
    account_routes,
    auth,
    calendar_routes,
    community_routes,
    focus_routes,
    routes,
    security,
    training_routes,
)
from kairos.brand import BRAND
from kairos.infra.db import get_engine, run_migrations, session_scope
from kairos.infra.log import get_logger, setup_logging
from kairos.infra.models import DEFAULT_USER_ID
from kairos.infra.settings import Settings, get_settings
from kairos.services.accounts import ensure_owner_password
from kairos.services.foods import sync_seed as sync_food_seed
from kairos.services.seed import seed_from_yaml

log = get_logger(__name__)

IMMUTABLE = {"Cache-Control": "public, max-age=31536000, immutable"}
NO_CACHE = {"Cache-Control": "no-cache"}
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("text/javascript", ".js")  # Windows a veces registra .js como text/plain


def bootstrap(settings: Settings) -> None:
    """Migraciones + seed. Idempotente."""
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.agent_cwd.mkdir(parents=True, exist_ok=True)
    run_migrations(settings.db_url)
    with session_scope(uid=DEFAULT_USER_ID, engine=get_engine()) as session:
        seed_from_yaml(session, settings.profile_path)
        sync_food_seed(session)
        ensure_owner_password(session, settings.password.get_secret_value())


def health_report(settings: Settings) -> JSONResponse:
    """BD (una consulta), LLM (disponibilidad, sin llamarlo) y scheduler. 503 si la BD falla."""
    from kairos.infra.scheduler import jobs_status
    from kairos.services.ai import ai_available

    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        db: dict[str, object] = {"ok": True}
    except Exception as exc:  # el health nunca debe lanzar
        db = {"ok": False, "error": type(exc).__name__}
    llm_ok, llm_detail = ai_available()
    jobs = jobs_status()
    body = {
        "status": "ok" if db["ok"] else "degraded",
        "version": __version__,
        "db": db,
        "llm": {"enabled": settings.llm_enabled, "available": llm_ok, "detail": llm_detail},
        "scheduler": {
            "enabled": settings.scheduler_enabled,
            "running": bool(jobs),
            "next": min((j["next_run"] for j in jobs if j.get("next_run")), default=None),
        },
    }
    return JSONResponse(body, status_code=200 if db["ok"] else 503)


def create_app(settings: Settings | None = None, *, start_scheduler: bool | None = None) -> FastAPI:
    settings = settings or get_settings()
    setup_logging(settings.log_level, settings.log_personal_data)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        bootstrap(settings)
        scheduler = None
        run_sched = settings.scheduler_enabled if start_scheduler is None else start_scheduler
        if run_sched:
            from kairos.infra.scheduler import start_scheduler as _start

            scheduler = _start(settings)
        log.info("app.started", version=__version__, port=settings.port, scheduler=run_sched)
        yield
        if scheduler is not None:
            scheduler.shutdown(wait=False)

    app = FastAPI(title=BRAND.name, version=__version__, lifespan=lifespan)

    security.install(app, settings)
    # Tras Tailscale no hay proxy que comprima: el bundle viaja comprimido desde aquí.
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    @app.get("/api/health")
    def health() -> JSONResponse:
        """Público y sin datos personales: para el supervisor y monitorización."""
        return health_report(settings)

    app.include_router(auth.router)
    app.include_router(auth.admin)
    app.include_router(routes.router)
    app.include_router(calendar_routes.router)
    app.include_router(training_routes.router)
    app.include_router(account_routes.router)
    app.include_router(community_routes.router)
    app.include_router(focus_routes.router)
    for extra in _optional_routers():
        app.include_router(extra)

    static_dir = settings.static_dir

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> Response:
        if path.startswith("api/"):
            raise HTTPException(404)
        index = static_dir / "index.html"
        if not index.exists():
            return Response(
                "Frontend sin compilar: cd web && npm run build", media_type="text/plain"
            )
        candidate = (static_dir / path).resolve()
        if path and candidate.is_file() and _inside(candidate, static_dir):
            headers = NO_CACHE if candidate.name in ("sw.js", "manifest.webmanifest") else None
            if path.startswith("assets/"):  # nombres con hash de contenido: no cambian nunca
                headers = IMMUTABLE
            return FileResponse(candidate, headers=headers)
        return FileResponse(index, headers=NO_CACHE)

    return app


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root.resolve())
    except ValueError:
        return False
    return True


def _optional_routers() -> list[APIRouter]:
    """Routers de IA/emails (hitos 4-5); se importan aquí para evitar ciclos."""
    from kairos.api import ai_routes, stats_routes, system_routes

    return [ai_routes.router, stats_routes.router, system_routes.router]
