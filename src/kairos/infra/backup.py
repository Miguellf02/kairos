"""Copias de seguridad de la BD SQLite: consistentes aunque la app esté escribiendo.

Se usa la API de backup de SQLite (no una copia del fichero), que copia una instantánea
coherente página a página. Cada copia se verifica con `PRAGMA integrity_check` antes de darla
por buena. La restauración guarda antes la BD actual: siempre se puede deshacer.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

PREFIX = "backup-"


class BackupError(RuntimeError):
    pass


def _copy(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    tmp.unlink(missing_ok=True)
    source = sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True)
    target = sqlite3.connect(tmp)
    try:
        source.backup(target)
        # Fichero autocontenido: sin -wal ni -shm al lado (se puede copiar o subir tal cual).
        target.execute("PRAGMA journal_mode=DELETE")
    finally:
        target.close()
        source.close()
    check(tmp)
    tmp.replace(dest)


def check(path: Path) -> None:
    """Falla si el fichero no es una BD SQLite sana."""
    if not path.is_file():
        raise BackupError(f"No existe: {path}")
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        row = con.execute("PRAGMA integrity_check").fetchone()
    except sqlite3.DatabaseError as e:
        raise BackupError(f"{path.name} no es una BD SQLite válida: {e}") from e
    finally:
        con.close()
    if not row or row[0] != "ok":
        raise BackupError(f"{path.name} no pasa integrity_check: {row}")


def backup(db: Path, dest_dir: Path, keep: int = 14, now: datetime | None = None) -> Path:
    """Copia `db` a `dest_dir/backup-AAAAMMDD-HHMMSS.db` y deja solo las `keep` más recientes."""
    if not db.is_file():
        raise BackupError(f"No existe la BD: {db}")
    stamp = (now or datetime.now(UTC).astimezone()).strftime("%Y%m%d-%H%M%S")
    dest = dest_dir / f"{PREFIX}{stamp}.db"
    _copy(db, dest)
    prune(dest_dir, keep)
    return dest


def prune(dest_dir: Path, keep: int) -> list[Path]:
    copies = sorted(dest_dir.glob(f"{PREFIX}*.db"))
    old = copies[:-keep] if keep > 0 else []
    for p in old:
        p.unlink()
    return old


def restore(source: Path, db: Path, now: datetime | None = None) -> Path:
    """Sustituye `db` por `source`. Devuelve dónde quedó guardada la BD anterior."""
    check(source)
    stamp = (now or datetime.now(UTC).astimezone()).strftime("%Y%m%d-%H%M%S")
    previous = db.with_name(f"{db.stem}.pre-restore-{stamp}{db.suffix}")
    if db.is_file():
        _copy(db, previous)
    _copy(source, db)
    for suffix in ("-wal", "-shm"):  # restos del modo WAL de la BD sustituida
        db.with_name(db.name + suffix).unlink(missing_ok=True)
    return previous
