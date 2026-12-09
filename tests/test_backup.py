"""Copias de seguridad: consistentes, verificadas, con rotación y restauración reversible."""

import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from kairos.infra.backup import BackupError, backup, check, restore


def _db(path: Path, rows: int) -> Path:
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE IF NOT EXISTS t (n INTEGER)")
    con.executemany("INSERT INTO t VALUES (?)", [(i,) for i in range(rows)])
    con.commit()
    con.close()
    return path


def _count(path: Path) -> int:
    con = sqlite3.connect(path)
    try:
        return int(con.execute("SELECT count(*) FROM t").fetchone()[0])
    finally:
        con.close()


def test_backup_copies_including_uncheckpointed_wal(tmp_path: Path) -> None:
    db = _db(tmp_path / "app.db", 3)
    # Una conexión abierta con cambios aún en el WAL: la copia debe verlos.
    live = sqlite3.connect(db)
    live.execute("INSERT INTO t VALUES (99)")
    live.commit()
    out = backup(db, tmp_path / "backups", now=datetime(2026, 12, 3, 23, 0, 0))
    live.close()
    assert out.name == "backup-20261203-230000.db"
    assert _count(out) == 4
    check(out)


def test_backup_keeps_only_the_latest(tmp_path: Path) -> None:
    db = _db(tmp_path / "app.db", 1)
    for h in range(5):
        backup(db, tmp_path / "b", keep=3, now=datetime(2026, 12, 3, h, 0, 0))
    names = sorted(p.name for p in (tmp_path / "b").iterdir())
    assert names == [f"backup-20261203-0{h}0000.db" for h in (2, 3, 4)]


def test_backup_of_missing_db_fails(tmp_path: Path) -> None:
    with pytest.raises(BackupError):
        backup(tmp_path / "nope.db", tmp_path / "b")


def test_restore_replaces_and_keeps_previous(tmp_path: Path) -> None:
    db = _db(tmp_path / "app.db", 2)
    copy = backup(db, tmp_path / "b")
    _db(db, 5)  # la BD sigue cambiando: ahora 7 filas
    previous = restore(copy, db, now=datetime(2026, 12, 4, 8, 0, 0))
    assert _count(db) == 2
    assert previous.name == "app.pre-restore-20261204-080000.db"
    assert _count(previous) == 7


def test_restore_refuses_a_corrupt_file(tmp_path: Path) -> None:
    db = _db(tmp_path / "app.db", 2)
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"esto no es sqlite" * 100)
    with pytest.raises(BackupError):
        restore(bad, db)
    assert _count(db) == 2
