"""Comunidad: ficha opt-in, coincidencias, propuestas con doble consentimiento, mensajes,
bloqueos y denuncias. Las reglas de emparejado están en `engine/community.py`; aquí, la
persistencia y los permisos. Diseño y motivos en docs/COMMUNITY.md.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import delete, update
from sqlmodel import Session, col, or_, select

from kairos.engine import community as eng
from kairos.infra.models import (
    CommunityBlock,
    CommunityIntro,
    CommunityMessage,
    CommunityProfile,
    CommunityReport,
    utcnow,
)
from kairos.services import state

ALIAS_RE = re.compile(r"^[\w.-]{3,24}$")
NOTE_MAX_LEN = 280
REPORT_REASONS = ("acoso", "spam", "suplantación", "contenido inapropiado", "otro")
# Tu carrera objetivo hoy (engine/calendar.py). Se ofrece como valor por defecto, editable.


class CommunityError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


# ---------------------------------------------------------------------------- ficha


def my_profile(session: Session, user_id: int) -> CommunityProfile | None:
    return session.exec(select(CommunityProfile).where(CommunityProfile.user_id == user_id)).first()


def _require_profile(session: Session, user_id: int) -> CommunityProfile:
    p = my_profile(session, user_id)
    if p is None or p.id is None:
        raise CommunityError(409, "Activa tu ficha de comunidad primero")
    return p


def current_pace_band(session: Session, today: date) -> int:
    """Banda del ritmo suave actual, calculada por el motor (no se escribe a mano)."""
    paces = state.paces_for(session, state.get_profile(session), today)
    return eng.pace_band(paces.easy_mid)


def defaults(session: Session, today: date) -> dict[str, Any]:
    band = current_pace_band(session, today)
    prog = state.program(session, today)
    goal = (
        eng.Goal(prog.race_name or "Carrera", prog.race_date, prog.race_km)
        if prog.race_date and prog.race_km and prog.race_date >= today
        else None
    )
    return {"pace_band": band, "pace_label": eng.pace_band_label(band), "goal": _goal_json(goal)}


@dataclass
class ProfileIn:
    alias: str
    city: str
    slots: list[str]
    disciplines: list[str]
    goal_name: str | None
    goal_date: date | None
    goal_distance_km: float | None
    visible: bool


def save_profile(session: Session, user_id: int, data: ProfileIn, today: date) -> CommunityProfile:
    alias = data.alias.strip()
    if not ALIAS_RE.match(alias):
        raise CommunityError(422, "El alias: de 3 a 24 letras, números, punto, guion o guion bajo")
    if data.city not in eng.CITIES:
        raise CommunityError(422, "Elige una ciudad de la lista")
    if not set(data.slots) <= set(eng.SLOTS):
        raise CommunityError(422, "Franja de disponibilidad no válida")
    if not set(data.disciplines) <= set(eng.DISCIPLINES):
        raise CommunityError(422, "Disciplina no válida")
    goal_name = (data.goal_name or "").strip() or None
    if goal_name and (data.goal_date is None or not data.goal_distance_km):
        raise CommunityError(422, "La carrera necesita fecha y distancia")
    taken = session.exec(
        select(CommunityProfile).where(
            CommunityProfile.alias == alias, CommunityProfile.user_id != user_id
        )
    ).first()
    if taken:
        raise CommunityError(409, "Ese alias ya está cogido")
    p = my_profile(session, user_id) or CommunityProfile(
        user_id=user_id, alias=alias, city=data.city, pace_band=0
    )
    p.alias = alias
    p.city = data.city
    p.slots = [s for s in eng.SLOTS if s in data.slots]
    p.disciplines = [d for d in eng.DISCIPLINES if d in data.disciplines]
    p.goal_name = goal_name
    p.goal_date = data.goal_date if goal_name else None
    p.goal_distance_km = data.goal_distance_km if goal_name else None
    p.visible = data.visible
    p.pace_band = current_pace_band(session, today)
    p.updated_at = utcnow()
    session.add(p)
    session.commit()
    session.refresh(p)
    return p


def leave(session: Session, user_id: int) -> None:
    """Salir del todo: borra ficha, coincidencias, propuestas, mensajes y bloqueos. Las
    denuncias se conservan anonimizadas para la revisión."""
    p = my_profile(session, user_id)
    if p is None or p.id is None:
        return
    pid = p.id
    # Sentencias explícitas y en orden: sin relaciones ORM, el flush no conoce las dependencias.
    intro_ids = select(CommunityIntro.id).where(
        or_(CommunityIntro.from_profile_id == pid, CommunityIntro.to_profile_id == pid)
    )
    session.exec(delete(CommunityMessage).where(col(CommunityMessage.intro_id).in_(intro_ids)))
    session.exec(
        delete(CommunityIntro).where(
            or_(CommunityIntro.from_profile_id == pid, CommunityIntro.to_profile_id == pid)
        )
    )
    session.exec(
        delete(CommunityBlock).where(
            or_(CommunityBlock.profile_id == pid, CommunityBlock.blocked_profile_id == pid)
        )
    )
    session.exec(
        update(CommunityReport)
        .where(col(CommunityReport.reporter_profile_id) == pid)
        .values(reporter_profile_id=None)
    )
    session.exec(
        update(CommunityReport)
        .where(col(CommunityReport.reported_profile_id) == pid)
        .values(reported_profile_id=None)
    )
    session.exec(delete(CommunityProfile).where(col(CommunityProfile.id) == pid))
    session.commit()


# ---------------------------------------------------------------------------- coincidencias


def _blocked_by(session: Session, pid: int) -> frozenset[int]:
    rows = session.exec(
        select(CommunityBlock.blocked_profile_id).where(CommunityBlock.profile_id == pid)
    ).all()
    return frozenset(rows)


def card(session: Session, p: CommunityProfile) -> eng.CommunityCard:
    assert p.id is not None
    goal = (
        eng.Goal(p.goal_name, p.goal_date, p.goal_distance_km)
        if p.goal_name and p.goal_date and p.goal_distance_km
        else None
    )
    return eng.CommunityCard(
        profile_id=p.id,
        alias=p.alias,
        city=p.city,
        pace_band=p.pace_band,
        slots=frozenset(p.slots),
        disciplines=frozenset(p.disciplines),
        goal=goal,
        blocked=_blocked_by(session, p.id),
    )


def find(session: Session, user_id: int) -> tuple[CommunityProfile, eng.MatchResult]:
    me = _require_profile(session, user_id)
    others = session.exec(
        select(CommunityProfile).where(
            CommunityProfile.visible == True,  # noqa: E712 - SQL
            CommunityProfile.city == me.city,
        )
    ).all()
    result = eng.find_matches(card(session, me), [card(session, o) for o in others])
    return me, result


def _intro_between(session: Session, a: int, b: int) -> CommunityIntro | None:
    return session.exec(
        select(CommunityIntro).where(
            or_(
                (CommunityIntro.from_profile_id == a) & (CommunityIntro.to_profile_id == b),
                (CommunityIntro.from_profile_id == b) & (CommunityIntro.to_profile_id == a),
            )
        )
    ).first()


def matches_json(session: Session, user_id: int) -> dict[str, Any]:
    me, r = find(session, user_id)
    assert me.id is not None
    items = []
    for m in r.matches:
        intro = _intro_between(session, me.id, m.card.profile_id)
        items.append(
            {
                "profile_id": m.card.profile_id,
                "alias": m.card.alias,
                "pace_label": eng.pace_band_label(m.card.pace_band),
                "goal": _goal_json(m.card.goal),
                "reasons": list(m.reasons),
                "intro_status": intro.status if intro else None,
            }
        )
    return {
        "city": r.city,
        "visible_in_city": r.visible_in_city,
        "threshold": r.threshold,
        "enough": r.enough,
        "visible": me.visible,
        "matches": items,
    }


def _goal_json(g: eng.Goal | None) -> dict[str, Any] | None:
    return {"name": g.name, "date": g.on.isoformat(), "distance_km": g.distance_km} if g else None


# ---------------------------------------------------------------------------- propuestas


def send_intro(session: Session, user_id: int, to_profile_id: int, note: str) -> CommunityIntro:
    me, result = find(session, user_id)
    assert me.id is not None
    if not me.visible:
        raise CommunityError(409, "Tu ficha está en pausa: actívala para proponer contacto")
    if to_profile_id not in {m.card.profile_id for m in result.matches}:
        raise CommunityError(403, "Solo puedes escribir a tus coincidencias")
    if _intro_between(session, me.id, to_profile_id):
        raise CommunityError(409, "Ya hay una propuesta entre vosotros")
    note = note.strip()
    if len(note) > NOTE_MAX_LEN:
        raise CommunityError(422, f"Como mucho {NOTE_MAX_LEN} caracteres")
    if eng.contains_contact(note):
        raise CommunityError(422, "Sin enlaces, emails ni teléfonos en la propuesta")
    since = utcnow() - timedelta(days=7)
    sent = session.exec(
        select(CommunityIntro).where(
            CommunityIntro.from_profile_id == me.id, col(CommunityIntro.created_at) >= since
        )
    ).all()
    if len(sent) >= eng.INTROS_PER_WEEK:
        raise CommunityError(429, f"Como mucho {eng.INTROS_PER_WEEK} propuestas por semana")
    intro = CommunityIntro(from_profile_id=me.id, to_profile_id=to_profile_id, note=note)
    session.add(intro)
    session.commit()
    session.refresh(intro)
    return intro


def _my_intro(session: Session, user_id: int, intro_id: int) -> tuple[int, CommunityIntro]:
    me = _require_profile(session, user_id)
    assert me.id is not None
    intro = session.get(CommunityIntro, intro_id)
    if intro is None or me.id not in (intro.from_profile_id, intro.to_profile_id):
        raise CommunityError(404, "Propuesta no encontrada")
    return me.id, intro


def respond(session: Session, user_id: int, intro_id: int, accept: bool) -> CommunityIntro:
    me, intro = _my_intro(session, user_id, intro_id)
    if intro.to_profile_id != me:
        raise CommunityError(403, "Solo responde quien recibe la propuesta")
    if intro.status != "pending":
        raise CommunityError(409, "Esta propuesta ya está respondida")
    intro.status = "accepted" if accept else "declined"
    intro.responded_at = utcnow()
    session.add(intro)
    session.commit()
    return intro


def close(session: Session, user_id: int, intro_id: int) -> CommunityIntro:
    _, intro = _my_intro(session, user_id, intro_id)
    intro.status = "closed"
    session.add(intro)
    session.commit()
    return intro


def intros_json(session: Session, user_id: int) -> dict[str, list[dict[str, Any]]]:
    me = _require_profile(session, user_id)
    rows = session.exec(
        select(CommunityIntro)
        .where(or_(CommunityIntro.from_profile_id == me.id, CommunityIntro.to_profile_id == me.id))
        .order_by(col(CommunityIntro.created_at).desc())
    ).all()
    out: dict[str, list[dict[str, Any]]] = {"received": [], "sent": []}
    for i in rows:
        mine = i.from_profile_id == me.id
        other = session.get(CommunityProfile, i.to_profile_id if mine else i.from_profile_id)
        out["sent" if mine else "received"].append(
            {
                "id": i.id,
                "other": {"profile_id": other.id, "alias": other.alias} if other else None,
                "note": i.note,
                "status": i.status,
                "created_at": i.created_at.isoformat(),
            }
        )
    return out


# ---------------------------------------------------------------------------- mensajes


def messages(session: Session, user_id: int, intro_id: int) -> list[dict[str, Any]]:
    me, intro = _my_intro(session, user_id, intro_id)
    if intro.status not in ("accepted", "closed"):
        raise CommunityError(409, "Los mensajes se abren cuando se acepta la propuesta")
    rows = session.exec(
        select(CommunityMessage)
        .where(CommunityMessage.intro_id == intro_id)
        .order_by(col(CommunityMessage.created_at))
    ).all()
    return [
        {
            "id": m.id,
            "mine": m.from_profile_id == me,
            "text": m.text,
            "created_at": m.created_at.isoformat(),
        }
        for m in rows
    ]


def post_message(session: Session, user_id: int, intro_id: int, text: str) -> CommunityMessage:
    me, intro = _my_intro(session, user_id, intro_id)
    if intro.status != "accepted":
        raise CommunityError(409, "Esta conversación no está abierta")
    text = text.strip()
    if not text or len(text) > eng.MESSAGE_MAX_LEN:
        raise CommunityError(422, f"Entre 1 y {eng.MESSAGE_MAX_LEN} caracteres")
    rows = session.exec(
        select(CommunityMessage.from_profile_id).where(CommunityMessage.intro_id == intro_id)
    ).all()
    by_me = sum(1 for r in rows if r == me)
    if eng.contains_contact(text) and not eng.contact_allowed(by_me, len(rows) - by_me):
        raise CommunityError(
            422,
            f"Enlaces, emails y teléfonos, cuando los dos llevéis {eng.SAFE_MESSAGES_BEFORE_CONTACT} mensajes",
        )
    msg = CommunityMessage(intro_id=intro_id, from_profile_id=me, text=text)
    session.add(msg)
    session.commit()
    session.refresh(msg)
    return msg


# ---------------------------------------------------------------------------- seguridad


def block(session: Session, user_id: int, profile_id: int) -> None:
    """Bloqueo silencioso: deja de verte y de poder escribirte; las conversaciones se cierran."""
    me = _require_profile(session, user_id)
    assert me.id is not None
    if profile_id == me.id or session.get(CommunityProfile, profile_id) is None:
        raise CommunityError(404, "Perfil no encontrado")
    exists = session.exec(
        select(CommunityBlock).where(
            CommunityBlock.profile_id == me.id, CommunityBlock.blocked_profile_id == profile_id
        )
    ).first()
    if not exists:
        session.add(CommunityBlock(profile_id=me.id, blocked_profile_id=profile_id))
    intro = _intro_between(session, me.id, profile_id)
    if intro and intro.status in ("pending", "accepted"):
        intro.status = "closed"
        session.add(intro)
    session.commit()


def unblock(session: Session, user_id: int, profile_id: int) -> None:
    me = _require_profile(session, user_id)
    row = session.exec(
        select(CommunityBlock).where(
            CommunityBlock.profile_id == me.id, CommunityBlock.blocked_profile_id == profile_id
        )
    ).first()
    if row:
        session.delete(row)
        session.commit()


def blocks_json(session: Session, user_id: int) -> list[dict[str, Any]]:
    me = _require_profile(session, user_id)
    rows = session.exec(select(CommunityBlock).where(CommunityBlock.profile_id == me.id)).all()
    out = []
    for b in rows:
        other = session.get(CommunityProfile, b.blocked_profile_id)
        if other:
            out.append({"profile_id": other.id, "alias": other.alias})
    return out


def report(session: Session, user_id: int, profile_id: int, reason: str, details: str) -> None:
    me = _require_profile(session, user_id)
    if reason not in REPORT_REASONS:
        raise CommunityError(422, "Motivo no válido")
    if session.get(CommunityProfile, profile_id) is None:
        raise CommunityError(404, "Perfil no encontrado")
    session.add(
        CommunityReport(
            reporter_profile_id=me.id,
            reported_profile_id=profile_id,
            reason=reason,
            details=details.strip()[:1000],
        )
    )
    session.commit()


def profile_json(p: CommunityProfile | None) -> dict[str, Any] | None:
    if p is None:
        return None
    return {
        "id": p.id,
        "alias": p.alias,
        "city": p.city,
        "pace_band": p.pace_band,
        "pace_label": eng.pace_band_label(p.pace_band),
        "slots": p.slots,
        "disciplines": p.disciplines,
        "goal_name": p.goal_name,
        "goal_date": p.goal_date.isoformat() if p.goal_date else None,
        "goal_distance_km": p.goal_distance_km,
        "visible": p.visible,
    }
