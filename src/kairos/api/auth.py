"""Cuentas y sesión: usuario + contraseña → cookie firmada (itsdangerous) con el id del usuario.

- La cookie lleva `{"u": id, "k": huella}`; la huella cambia al cambiar la contraseña, así que
  cambiarla cierra las demás sesiones. Las cookies de antes de las cuentas (`"u": "owner"`) siguen
  valiendo para la cuenta 1.
- Cada petición con login abre una sesión de BD atada a su usuario (`get_session`): los datos de
  otra cuenta no se pueden leer ni tocar (infra/db.py).
- Registro solo con invitación (las crea la cuenta admin en Ajustes).
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from collections.abc import Iterator
from threading import Lock
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from pydantic import BaseModel, Field
from sqlmodel import Session

from kairos.engine.calendar import today_local
from kairos.infra.db import bind_user, get_engine, get_plain_session
from kairos.infra.log import get_logger
from kairos.infra.models import DEFAULT_USER_ID, Invite, User, utcnow
from kairos.infra.settings import Settings, get_settings
from kairos.services import accounts

COOKIE = "kairos_session"
log = get_logger(__name__)
router = APIRouter(prefix="/api/auth", tags=["auth"])

_lock = Lock()
_failures: dict[str, deque[float]] = defaultdict(deque)
MAX_FAILURES_PER_MIN = 5  # por usuario
MAX_GLOBAL_FAILURES_PER_MIN = 30


def _serializer(settings: Settings) -> URLSafeTimedSerializer:
    secret = settings.session_secret.get_secret_value() or settings.password.get_secret_value()
    if not secret:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Auth no configurada (.env)")
    return URLSafeTimedSerializer(secret, salt="kairos-session")


def _cookie_user(request: Request, settings: Settings) -> User | None:
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    try:
        data = _serializer(settings).loads(token, max_age=settings.session_days * 86400)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(data, dict):
        return None
    with Session(get_engine()) as s:
        if data.get("u") == "owner":  # cookie de antes de las cuentas
            return s.get(User, DEFAULT_USER_ID)
        uid = data.get("u")
        if not isinstance(uid, int):
            return None
        user = s.get(User, uid)
        if user is None or data.get("k") != accounts.session_key(user):
            return None
        return user


def current_user(request: Request, settings: Settings = Depends(get_settings)) -> User:
    user = getattr(request.state, "user", None)
    if user is None:
        user = _cookie_user(request, settings)
        if user is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "No autenticado")
        request.state.user = user
    return user


def current_user_id(user: User = Depends(current_user)) -> int:
    assert user.id is not None
    return user.id


def require_auth(user: User = Depends(current_user)) -> None:
    return None


def require_admin(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Solo la cuenta admin")
    return user


def get_session(uid: int = Depends(current_user_id)) -> Iterator[Session]:
    """Sesión de BD atada al usuario de la cookie."""
    with Session(get_engine()) as session:
        bind_user(session, uid)
        yield session


def is_authenticated(request: Request, settings: Settings) -> bool:
    return _cookie_user(request, settings) is not None


# ------------------------------------------------------------------------------ límites


def _rate_limited(key: str) -> bool:
    now = time.monotonic()
    with _lock:
        total = 0
        for k in list(_failures):
            q = _failures[k]
            while q and now - q[0] > 60:
                q.popleft()
            if q:
                total += len(q)
            else:
                del _failures[k]
        return (
            len(_failures.get(key, ())) >= MAX_FAILURES_PER_MIN
            or total >= MAX_GLOBAL_FAILURES_PER_MIN
        )


def _fail(key: str) -> None:
    with _lock:
        _failures[key].append(time.monotonic())


def _set_cookie(response: Response, settings: Settings, user: User) -> None:
    token = _serializer(settings).dumps({"u": user.id, "k": accounts.session_key(user)})
    response.set_cookie(
        COOKIE,
        token,
        max_age=settings.session_days * 86400,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


# ------------------------------------------------------------------------------ login


class LoginIn(BaseModel):
    username: str | None = Field(default=None, max_length=40)  # sin usuario = cuenta admin
    password: str = Field(max_length=200)


@router.post("/login")
def login(
    body: LoginIn,
    response: Response,
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_plain_session),
) -> dict[str, bool]:
    key = accounts.normalize_username(body.username or "") or "#admin"
    if _rate_limited(key):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Demasiados intentos, espera un minuto"
        )
    accounts.ensure_owner_password(db, settings.password.get_secret_value())
    user = (
        accounts.by_username(db, body.username) if body.username else db.get(User, DEFAULT_USER_ID)
    )
    # Se verifica siempre, exista o no la cuenta: el tiempo de respuesta no delata usuarios.
    stored = user.password_hash if user and user.password_hash else accounts.DUMMY_HASH
    if not accounts.verify_password(body.password, stored) or user is None:
        _fail(key)
        log.warning("auth.login_failed")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuario o contraseña incorrectos")
    user.last_login_at = utcnow()
    db.add(user)
    db.commit()
    db.refresh(user)
    _set_cookie(response, settings, user)
    log.info("auth.login_ok", user_id=user.id)
    return {"ok": True}


@router.post("/logout")
def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


def user_json(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "username": user.username,
        "name": user.name,
        "is_admin": user.is_admin,
        "email": user.email,
        "automations": {
            "morning_email": user.morning_email,
            "morning_time": user.morning_time,
            "evening_email": user.evening_email,
            "evening_time": user.evening_time,
        },
    }


@router.get("/me")
def me(request: Request, settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    user = _cookie_user(request, settings)
    return {"authenticated": user is not None, "user": user_json(user) if user else None}


# ------------------------------------------------------------------------------ cuenta


class PasswordIn(BaseModel):
    current: str = Field(max_length=200)
    new: str = Field(min_length=accounts.MIN_PASSWORD, max_length=200)


@router.post("/password")
def change_password(
    body: PasswordIn,
    response: Response,
    user: User = Depends(current_user),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_plain_session),
) -> dict[str, bool]:
    fresh = db.get(User, user.id)
    assert fresh is not None
    key = fresh.username or "#admin"
    if _rate_limited(key):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Demasiados intentos, espera un minuto"
        )
    if not accounts.verify_password(body.current, fresh.password_hash):
        _fail(key)
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "La contraseña actual no es correcta")
    accounts.set_password(db, fresh, body.new)
    db.refresh(fresh)
    _set_cookie(response, settings, fresh)  # esta sesión sigue; las demás se cierran
    return {"ok": True}


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    email: str = Field(default="", max_length=120, pattern=r"^$|^[^@\s]+@[^@\s]+\.[^@\s]+$")


@router.put("/account")
def update_account(
    body: AccountIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_plain_session),
) -> dict[str, Any]:
    fresh = db.get(User, user.id)
    assert fresh is not None
    fresh.name = body.name.strip()
    fresh.email = body.email.strip()
    db.add(fresh)
    db.commit()
    db.refresh(fresh)
    return user_json(fresh)


HHMM = r"^([01]\d|2[0-3]):[0-5]\d$"


class AutomationsIn(BaseModel):
    morning_email: bool
    morning_time: str = Field(pattern=HHMM)
    evening_email: bool
    evening_time: str = Field(pattern=HHMM)


@router.put("/automations")
def update_automations(
    body: AutomationsIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_plain_session),
) -> dict[str, Any]:
    """Qué emails recibe la cuenta y a qué hora. El cierre del día corre a la hora de la noche
    aunque el email esté apagado."""
    fresh = db.get(User, user.id)
    assert fresh is not None
    for k, v in body.model_dump().items():
        setattr(fresh, k, v)
    db.add(fresh)
    db.commit()
    db.refresh(fresh)
    return user_json(fresh)


# ------------------------------------------------------------------------------ invitaciones


@router.get("/invite/{token}")
def check_invite(token: str, db: Session = Depends(get_plain_session)) -> dict[str, bool]:
    return {"valid": accounts.open_invite(db, token[:100]) is not None}


class RegisterIn(BaseModel):
    token: str = Field(max_length=100)
    username: str = Field(max_length=40)
    password: str = Field(max_length=200)
    name: str = Field(default="", max_length=60)


@router.post("/register")
def register(
    body: RegisterIn,
    response: Response,
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_plain_session),
) -> dict[str, Any]:
    if _rate_limited("#register"):
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Demasiados intentos, espera un minuto"
        )
    try:
        user = accounts.register(
            db, body.token, body.username, body.password, body.name, today_local(settings.tz)
        )
    except accounts.AccountError as exc:
        _fail("#register")
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    _set_cookie(response, settings, user)
    return user_json(user)


admin = APIRouter(prefix="/api/admin", tags=["admin"])


@admin.get("/users")
def list_users(
    _admin: User = Depends(require_admin), db: Session = Depends(get_plain_session)
) -> dict[str, Any]:
    """Solo nombres de cuenta y fechas: ningún dato de salud de nadie."""
    return {
        "users": [
            {
                "id": u.id,
                "username": u.username,
                "name": u.name,
                "is_admin": u.is_admin,
                "created_at": u.created_at.isoformat(),
                "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
            }
            for u in accounts.users(db)
        ],
        "invites": [
            {"id": i.id, "expires_at": i.expires_at.isoformat()}
            for i in accounts.pending_invites(db)
        ],
    }


@admin.post("/invites")
def new_invite(
    admin_user: User = Depends(require_admin),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_plain_session),
) -> dict[str, Any]:
    assert admin_user.id is not None
    token, invite = accounts.create_invite(db, admin_user.id)
    base = settings.base_url.rstrip("/")
    return {"url": f"{base}/invitacion/{token}", "expires_at": invite.expires_at.isoformat()}


@admin.delete("/invites/{invite_id}")
def cancel_invite(
    invite_id: int,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_plain_session),
) -> dict[str, bool]:
    invite = db.get(Invite, invite_id)
    if invite is not None and invite.used_at is None:
        db.delete(invite)
        db.commit()
    return {"ok": True}
