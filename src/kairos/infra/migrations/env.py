"""Entorno de Alembic. La URL viene de la config programática o de KAIROS_* (.env)."""

from __future__ import annotations

from alembic import context
from sqlmodel import SQLModel

import kairos.infra.models  # noqa: F401  (registra las tablas en el metadata)
from kairos.infra.db import make_engine
from kairos.infra.settings import get_settings

config = context.config
target_metadata = SQLModel.metadata
url = config.get_main_option("sqlalchemy.url") or get_settings().db_url


def run_migrations_offline() -> None:
    context.configure(url=url, target_metadata=target_metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = make_engine(url)
    with engine.connect() as connection:
        # SQLite recrea tablas en las migraciones "batch": las FK se apagan mientras tanto
        # (fuera de transacción, si no el PRAGMA no tiene efecto) y se comprueban al final.
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        connection.commit()
        context.configure(
            connection=connection, target_metadata=target_metadata, render_as_batch=True
        )
        with context.begin_transaction():
            context.run_migrations()
        broken = connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
        connection.exec_driver_sql("PRAGMA foreign_keys=ON")
        if broken:
            raise RuntimeError(f"Migración con claves foráneas rotas: {broken[:5]}")
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
