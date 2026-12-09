"""Engine SQLite, sesiones y migraciones Alembic programáticas.

Aislamiento por usuario (docs/adr/0005-cuentas.md): toda sesión de BD lleva su usuario en
`session.info` y aquí se fuerza en dos sitios, sin depender de que cada consulta se acuerde:

- lectura: cada SELECT/UPDATE/DELETE del ORM sobre una tabla con `user_id` recibe el filtro
  `user_id = <usuario>` (los alimentos: los comunes más los suyos);
- escritura: antes de guardar, toda fila nueva se queda con el `user_id` de la sesión, y una fila
  de otro usuario no se puede modificar ni borrar.

Una sesión sin usuario que toque esas tablas lanza `TenantError`: falla cerrada.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any, cast

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, Table, event, or_
from sqlalchemy.orm import ORMExecuteState, with_loader_criteria
from sqlalchemy.orm import Session as OrmSession
from sqlalchemy.sql import ClauseElement
from sqlalchemy.sql import util as sql_util
from sqlmodel import Session, create_engine

from kairos.infra.settings import get_settings

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def make_engine(url: str) -> Engine:
    engine = create_engine(url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_conn: Any, _record: Any) -> None:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()

    return engine


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return make_engine(settings.db_url)


def alembic_config(url: str) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", MIGRATIONS_DIR.as_posix())
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def run_migrations(url: str | None = None) -> None:
    command.upgrade(alembic_config(url or get_settings().db_url), "head")


# ------------------------------------------------------------------------------ usuarios

UID_KEY = "kairos_uid"


class TenantError(RuntimeError):
    """Una sesión sin usuario (o con otro) ha intentado tocar datos personales."""


def _owned_models() -> tuple[type[Any], ...]:
    from kairos.infra import models

    # La ficha de comunidad se lee entre usuarios a propósito (docs/COMMUNITY.md); su servicio
    # filtra a mano.
    skip = {models.CommunityProfile}
    return tuple(
        m
        for m in vars(models).values()
        if isinstance(m, type)
        and getattr(m, "__table__", None) is not None
        and "user_id" in m.__table__.c  # type: ignore[attr-defined]
        and m not in skip
    )


@lru_cache
def owned_models() -> tuple[type[Any], ...]:
    return _owned_models()


@lru_cache
def _owned_tables() -> frozenset[str]:
    return frozenset(m.__tablename__ for m in (*owned_models(), _food_model()))


def _food_model() -> type[Any]:
    from kairos.infra.models import Food

    return Food


def bind_user(session: Session, uid: int) -> Session:
    session.info[UID_KEY] = uid
    return session


def session_uid(session: Any) -> int:
    uid = session.info.get(UID_KEY)
    if uid is None:
        raise TenantError("Sesión de BD sin usuario")
    return int(uid)


@event.listens_for(OrmSession, "do_orm_execute")
def _filter_by_user(state: ORMExecuteState) -> None:
    if not (state.is_select or state.is_update or state.is_delete):
        return
    if state.is_column_load or state.is_relationship_load:
        return  # recargas de una fila ya filtrada
    owned = owned_models()
    food = _food_model()
    # Por tablas, no por entidades: `select(func.count()).select_from(Meal)` no tiene entidad.
    tables = {
        t.name
        for t in sql_util.find_tables(
            cast(ClauseElement, state.statement),
            include_joins=True,
            include_aliases=True,
            check_columns=True,
        )
        if isinstance(t, Table)
    }
    if not tables & _owned_tables():
        return
    uid = state.session.info.get(UID_KEY)
    if uid is None:
        raise TenantError("Consulta de datos personales sin usuario")
    opts = [with_loader_criteria(m, m.user_id == uid, include_aliases=True) for m in owned]
    opts.append(
        with_loader_criteria(
            food, or_(food.owner_id.is_(None), food.owner_id == uid), include_aliases=True
        )
    )
    state.statement = state.statement.options(*opts)


@event.listens_for(OrmSession, "before_flush")
def _stamp_user(session: OrmSession, _ctx: Any, _instances: Any) -> None:
    owned = owned_models()
    food = _food_model()
    uid = session.info.get(UID_KEY)
    for obj in session.new:
        if isinstance(obj, owned):
            if uid is None:
                raise TenantError(f"Alta de {type(obj).__name__} sin usuario")
            obj.user_id = uid
        elif isinstance(obj, food) and obj.owner_id is not None:
            if uid is None:
                raise TenantError("Alimento personal sin usuario")
            obj.owner_id = uid
    for obj in (*session.dirty, *session.deleted):
        if isinstance(obj, owned) and obj.user_id != uid:
            raise TenantError(f"{type(obj).__name__} de otro usuario")
        if isinstance(obj, food) and obj.owner_id is not None and obj.owner_id != uid:
            raise TenantError("Alimento de otro usuario")


@contextmanager
def session_scope(*, uid: int | None, engine: Engine | None = None) -> Iterator[Session]:
    """Sesión fuera de una petición (scheduler, CLI, tareas). `uid=None` solo sirve para tablas
    sin datos personales (usuarios, invitaciones, alimentos comunes)."""
    with Session(engine or get_engine()) as session:
        if uid is not None:
            bind_user(session, uid)
        yield session


def get_plain_session() -> Iterator[Session]:
    """Sesión sin usuario (login, registro): solo tablas de cuentas. La de las rutas con login
    es `api.auth.get_session`."""
    with Session(get_engine()) as session:
        yield session
