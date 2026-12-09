"""Prueba la migración v1 → v2 → v1 → v2 sobre una COPIA de la BD y comprueba que no se pierde nada.

Uso: uv run python scripts/check_migration.py data/dev.db
"""

from __future__ import annotations

import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

from alembic import command

from kairos.infra.db import alembic_config

V1_HEAD = "e8f6e1819513"
# Cambios de datos intencionados en el upgrade (el downgrade los deshace):
# los ítems de sueño y "0 alcohol" pasan de kind=manual a sleep / alcohol.
UPGRADE_CHANGES = {("checklistitem", "kind")}


def v1_columns(path: Path) -> dict[str, list[str]]:
    con = sqlite3.connect(path)
    tables = [
        r[0]
        for r in con.execute("select name from sqlite_master where type='table'")
        if r[0] not in ("alembic_version", "sqlite_sequence")
    ]
    out = {t: [r[1] for r in con.execute(f"pragma table_info({t})")] for t in tables}
    con.close()
    return out


def snapshot(path: Path, columns: dict[str, list[str]]) -> dict[str, list[tuple[object, ...]]]:
    """Filas de las tablas v1, solo con las columnas v1 (las nuevas no cuentan)."""
    con = sqlite3.connect(path)
    out: dict[str, list[tuple[object, ...]]] = {}
    for t, cols in columns.items():
        out[t] = sorted(con.execute(f"select {','.join(cols)} from {t}").fetchall(), key=repr)  # noqa: S608
    con.close()
    return out


def main() -> None:
    src = Path(sys.argv[1])
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        db = Path(tmp) / "m.db"
        shutil.copy(src, db)
        url = f"sqlite:///{db.as_posix()}"
        cfg = alembic_config(url)
        command.upgrade(cfg, V1_HEAD)  # si la copia es anterior a v1
        command.downgrade(cfg, V1_HEAD)  # si ya estaba en v2
        cols = v1_columns(db)
        before = snapshot(db, cols)
        stable = {t: [c for c in cs if (t, c) not in UPGRADE_CHANGES] for t, cs in cols.items()}
        before_stable = snapshot(db, stable)
        command.upgrade(cfg, "head")
        after_up = snapshot(db, stable)
        con = sqlite3.connect(db)
        bad = [
            t
            for t in cols
            if con.execute(f"select count(*) from {t} where user_id != 1").fetchone()[0]  # noqa: S608
        ]
        ok_fk = con.execute("pragma foreign_key_check").fetchall() == []
        integrity = con.execute("pragma integrity_check").fetchone()[0]
        con.close()
        command.downgrade(cfg, V1_HEAD)
        after_down = snapshot(db, cols)
        command.upgrade(cfg, "head")
        assert before_stable == after_up, "upgrade cambia datos"
        assert before == after_down, "downgrade cambia datos"
        assert not bad, f"user_id distinto de 1 en {bad}"
        assert ok_fk, "foreign_key_check con errores"
        assert integrity == "ok", integrity
        rows = sum(len(v) for v in before.values())
        print(f"OK: {len(before)} tablas, {rows} filas intactas en upgrade y downgrade")


if __name__ == "__main__":
    main()
