"""Cabeceras de seguridad, protección CSRF y log de peticiones (un middleware ASGI ligero).

CSRF: la cookie de sesión es `SameSite=Lax` (no viaja en POST de otros sitios) y además toda
petición que cambia datos en /api tiene que venir del mismo origen: se mira `Sec-Fetch-Site`
(lo mandan todos los navegadores actuales) y, si no está, `Origin`. Sin ninguna de las dos
cabeceras (curl, tests, el CLI) se deja pasar: no hay navegador que pueda ser engañado.
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from kairos.infra.log import get_logger
from kairos.infra.settings import Settings

log = get_logger(__name__)

UNSAFE = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# El frontend es un bundle propio: nada inline salvo estilos (React usa style="…" para anchos).
CSP = "; ".join(
    [
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob:",
        "font-src 'self' data:",
        "connect-src 'self'",
        "manifest-src 'self'",
        "worker-src 'self'",
        "frame-ancestors 'none'",
        "base-uri 'self'",
        "form-action 'self'",
        "object-src 'none'",
    ]
)


def security_headers(settings: Settings) -> dict[str, str]:
    headers = {
        "Content-Security-Policy": CSP,
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
        "Cross-Origin-Opener-Policy": "same-origin",
    }
    if settings.cookie_secure:  # solo detrás de HTTPS (Tailscale): si no, HSTS no aplica
        headers["Strict-Transport-Security"] = "max-age=31536000"
    return headers


def cross_site(request: Request) -> bool:
    """True si una petición de navegador viene de otro origen."""
    site = request.headers.get("sec-fetch-site")
    if site is not None:
        return site not in ("same-origin", "none")
    origin = request.headers.get("origin")
    if origin is None:
        return False
    host = request.headers.get("host", "")
    return urlsplit(origin).netloc != host


def install(app: FastAPI, settings: Settings) -> None:
    headers = security_headers(settings)

    @app.middleware("http")
    async def _guard(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        start = time.perf_counter()
        path = request.url.path
        if request.method in UNSAFE and path.startswith("/api/") and cross_site(request):
            log.warning("csrf.blocked", method=request.method, path=path)
            response: Response = JSONResponse({"detail": "Origen no permitido"}, status_code=403)
        else:
            response = await call_next(request)
        for k, v in headers.items():
            response.headers.setdefault(k, v)
        if path.startswith("/api/"):
            # Sin query string: puede llevar fechas o textos. Solo ruta, estado y duración.
            log.info(
                "http.request",
                method=request.method,
                path=path,
                status=response.status_code,
                ms=round((time.perf_counter() - start) * 1000, 1),
            )
        return response
