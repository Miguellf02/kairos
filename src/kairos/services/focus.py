"""Foco en la BD: el foco activo, sus bloques y qué pasa cuando marcas uno (engine/focus.py)."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlmodel import Session, col, select

from kairos.engine import focus as engine
from kairos.infra.models import Focus, FocusBlock


class FocusError(ValueError):
    pass


def current(session: Session, day: date) -> Focus | None:
    """El foco que manda hoy: el más reciente sin archivar que no haya llegado a su fecha."""
    q = (
        select(Focus)
        .where(col(Focus.archived).is_(False), Focus.start <= day, Focus.target_date >= day)
        .order_by(col(Focus.created_at).desc(), col(Focus.id).desc())
    )
    found = session.exec(q).first()
    if found is not None:
        return found
    # Si no hay uno en curso, el próximo que empiece (para verlo y editarlo antes).
    q = (
        select(Focus)
        .where(col(Focus.archived).is_(False), Focus.start > day)
        .order_by(col(Focus.start), col(Focus.id))
    )
    return session.exec(q).first()


def blocks(session: Session, focus_id: int) -> list[FocusBlock]:
    q = (
        select(FocusBlock)
        .where(FocusBlock.focus_id == focus_id)
        .order_by(col(FocusBlock.day), col(FocusBlock.position), col(FocusBlock.id))
    )
    return list(session.exec(q))


def day_caps(f: Focus) -> dict[date, int]:
    out = {}
    for k, v in (f.days or {}).items():
        if isinstance(v, dict) and v.get("cap") is not None:
            out[date.fromisoformat(k)] = int(v["cap"])
    return out


def day_note(f: Focus, d: date) -> str:
    v = (f.days or {}).get(d.isoformat())
    return str(v.get("note") or "") if isinstance(v, dict) else ""


def limits(f: Focus) -> engine.Limits:
    return engine.Limits(
        start=f.start,
        end=f.end,
        weekday_cap=f.weekday_cap_min,
        weekend_cap=f.weekend_cap_min,
        day_caps=day_caps(f),
        areas=list(f.areas or []),
    )


def _plain(rows: list[FocusBlock]) -> list[engine.Block]:
    return [
        engine.Block(
            id=b.id or 0,
            day=b.day,
            minutes=b.minutes,
            title=b.title,
            area=b.area,
            protected=b.protected,
            status=b.status,
        )
        for b in rows
    ]


def record(
    session: Session,
    block_id: int,
    outcome: engine.Outcome,
    today: date,
    remaining_min: int | None = None,
) -> list[str]:
    """Marca un bloque. Lo no hecho (o lo que falta) se reparte en los días que quedan; si no
    cabe, se recorta lo de menos prioridad. Devuelve los cambios, ya en texto."""
    block = session.get(FocusBlock, block_id)
    if block is None:
        raise FocusError("Bloque no encontrado")
    if block.status != engine.PENDING:
        raise FocusError("Ese bloque ya está marcado")
    f = session.get(Focus, block.focus_id)
    assert f is not None
    if outcome == "done":
        block.status = "done"
        session.add(block)
        session.commit()
        return []

    if outcome == "partial":
        left = remaining_min if remaining_min is not None else block.minutes // 2
        left = max(0, min(left, block.minutes))
        block.status = "partial"
        title = f"{block.title} (lo que falta)"
    else:
        left = block.minutes
        block.status = "missed"
        title = block.title
    session.add(block)
    if left == 0:
        session.commit()
        return []

    rows = blocks(session, f.id or 0)
    plain = _plain(rows)
    for p in plain:  # el bloque marcado ya no ocupa su día
        if p.id == block.id:
            p.status = block.status
    # Lo pendiente va a días que no han pasado: desde mañana, o desde hoy si es de un día pasado.
    after = max(block.day, today - timedelta(days=1))
    target, cuts = engine.reschedule(plain, limits(f), title, left, block.area, after)
    by_id = {b.id: b for b in rows}
    for m in cuts:
        cut = by_id[m.block_id] if m.block_id is not None else None
        if cut is not None:
            cut.status = "cut"
            cut.note = f"Recortado para hacer sitio a: {block.title}"
            session.add(cut)
    changes = [m.text() for m in cuts]
    if target is None:
        changes.append(engine.Move(None, title, left, block.day, None).text())
        block.note = "No cabía en los días que quedan: recortado"
    else:
        session.add(
            FocusBlock(
                focus_id=f.id or 0,
                day=target,
                minutes=left,
                title=title,
                deliverable=block.deliverable,
                area=block.area,
                protected=block.protected,
                moved_from=block.day,
                position=99,
            )
        )
        changes.insert(0, engine.Move(None, title, left, block.day, target).text())
    session.commit()
    return changes


def summary(session: Session, day: date) -> dict[str, Any] | None:
    """Lo que enseñan Hoy y los emails: cuenta atrás, bloques del día y su nota."""
    f = current(session, day)
    if f is None:
        return None
    rows = [b for b in blocks(session, f.id or 0) if b.day == day]
    lim = limits(f)
    return {
        "focus_id": f.id,
        "title": f.title,
        "countdown": engine.countdown(day, f.target_date, f.target_label or f.title),
        "days_left": engine.days_left(day, f.target_date),
        "active": f.start <= day <= f.end,
        "cap": lim.cap(day) if f.start <= day <= f.end else None,
        "note": day_note(f, day),
        "blocks": [block_json(b) for b in rows if b.status != "cut"],
    }


def block_json(b: FocusBlock) -> dict[str, Any]:
    return b.model_dump(mode="json")


def focus_json(session: Session, f: Focus, day: date) -> dict[str, Any]:
    rows = blocks(session, f.id or 0)
    lim = limits(f)
    days = []
    d = f.start
    while d <= f.end:
        on = [b for b in rows if b.day == d]
        days.append(
            {
                "date": d.isoformat(),
                "cap": lim.cap(d),
                "used": sum(b.minutes for b in on if b.status not in ("cut", "missed")),
                "note": day_note(f, d),
                "blocks": [block_json(b) for b in on],
            }
        )
        d += timedelta(days=1)
    return {
        **f.model_dump(mode="json"),
        "countdown": engine.countdown(day, f.target_date, f.target_label or f.title),
        "calendar": days,
    }
