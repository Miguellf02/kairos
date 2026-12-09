"""Cuentas: contraseñas (scrypt), invitaciones de un solo uso y alta de usuarios nuevos.

Nadie ve los datos de otra cuenta: el aislamiento lo fuerza la sesión de BD (infra/db.py). Aquí
solo se crean y validan cuentas. La cuenta 1 (admin) es la que ya existía; su contraseña inicial
es la del .env, guardada con hash en el primer arranque.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
from datetime import UTC, date, datetime, timedelta

from sqlmodel import Session, col, select

from kairos.infra.db import bind_user
from kairos.infra.log import get_logger
from kairos.infra.models import DEFAULT_USER_ID, ChecklistItem, Invite, Profile, User, utcnow
from kairos.services.seed import DEFAULT_CHECKLIST, infer_kind

log = get_logger(__name__)

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,23}$")
MIN_PASSWORD = 8
INVITE_DAYS = 7

# scrypt de la stdlib: sin dependencias nuevas. ~50 ms por intento en este PC.
_N, _R, _P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    b64 = base64.urlsafe_b64encode
    return f"scrypt${_N}${_R}${_P}${b64(salt).decode()}${b64(dk).decode()}"


DUMMY_HASH = (
    "scrypt$16384$8$1$AAAAAAAAAAAAAAAAAAAAAA==$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
)


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, dk = stored.split("$")
    except ValueError:
        return False
    if algo != "scrypt":
        return False
    b64d = base64.urlsafe_b64decode
    got = hashlib.scrypt(
        password.encode(), salt=b64d(salt), n=int(n), r=int(r), p=int(p), dklen=len(b64d(dk))
    )
    return hmac.compare_digest(got, b64d(dk))


def session_key(user: User) -> str:
    """Huella del hash de la contraseña: va en la cookie y la invalida al cambiar la contraseña."""
    return hashlib.sha256(user.password_hash.encode()).hexdigest()[:12]


def normalize_username(raw: str) -> str:
    return raw.strip().lower()


def valid_username(username: str) -> bool:
    return bool(USERNAME_RE.match(username))


def by_username(session: Session, username: str) -> User | None:
    return session.exec(select(User).where(User.username == normalize_username(username))).first()


def ensure_owner_password(session: Session, env_password: str) -> None:
    """La cuenta original entra con la contraseña del .env hasta que la cambie en Ajustes."""
    owner = session.get(User, DEFAULT_USER_ID)
    if owner is None or owner.password_hash or not env_password:
        return
    owner.password_hash = hash_password(env_password)
    session.add(owner)
    session.commit()
    log.info("accounts.owner_password_set")


def set_password(session: Session, user: User, password: str) -> None:
    user.password_hash = hash_password(password)
    session.add(user)
    session.commit()


# ------------------------------------------------------------------------------ invitaciones


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_invite(session: Session, created_by: int) -> tuple[str, Invite]:
    token = secrets.token_urlsafe(24)
    invite = Invite(
        token_hash=_token_hash(token),
        created_by=created_by,
        expires_at=utcnow() + timedelta(days=INVITE_DAYS),
    )
    session.add(invite)
    session.commit()
    session.refresh(invite)
    return token, invite


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def open_invite(session: Session, token: str) -> Invite | None:
    """La invitación si sigue valiendo (sin usar y sin caducar)."""
    invite = session.exec(select(Invite).where(Invite.token_hash == _token_hash(token))).first()
    if invite is None or invite.used_at is not None or _aware(invite.expires_at) < utcnow():
        return None
    return invite


def pending_invites(session: Session) -> list[Invite]:
    rows = session.exec(
        select(Invite).where(col(Invite.used_at).is_(None)).order_by(col(Invite.created_at).desc())
    ).all()
    return [i for i in rows if _aware(i.expires_at) >= utcnow()]


class AccountError(ValueError):
    pass


def register(
    session: Session, token: str, username: str, password: str, name: str, today: date
) -> User:
    """Crea la cuenta de una invitación válida, con su perfil y su checklist por defecto."""
    invite = open_invite(session, token)
    if invite is None:
        raise AccountError("La invitación no es válida o ha caducado")
    username = normalize_username(username)
    if not valid_username(username):
        raise AccountError("Usuario: 3-24 letras minúsculas, números, punto, guion o guion bajo")
    if len(password) < MIN_PASSWORD:
        raise AccountError(f"La contraseña necesita al menos {MIN_PASSWORD} caracteres")
    if by_username(session, username) is not None:
        raise AccountError("Ese usuario ya existe")
    user = User(
        username=username,
        name=name.strip()[:60] or username,
        password_hash=hash_password(password),
    )
    session.add(user)
    session.flush()
    invite.used_at = utcnow()
    invite.used_by = user.id
    session.add(invite)
    session.commit()
    session.refresh(user)
    assert user.id is not None
    seed_user(session.get_bind(), user.id, user.name, today)
    log.info("accounts.registered", user_id=user.id)
    return user


def seed_user(engine: object, uid: int, name: str, today: date) -> None:
    """Perfil vacío (programa general) y la checklist por defecto. Los objetivos y las
    preferencias del plan los pone la persona en la bienvenida."""
    with Session(engine) as s:  # type: ignore[arg-type]
        bind_user(s, uid)
        if s.exec(select(Profile)).first() is None:
            s.add(Profile(name=name, program="general", plan_start=today))
        if s.exec(select(ChecklistItem)).first() is None:
            for pos, item in enumerate(DEFAULT_CHECKLIST):
                s.add(
                    ChecklistItem(
                        label=item["label"],
                        kind=infer_kind(item["label"], item.get("kind")),
                        position=pos,
                    )
                )
        s.commit()


def users(session: Session) -> list[User]:
    return list(session.exec(select(User).order_by(col(User.id))))
