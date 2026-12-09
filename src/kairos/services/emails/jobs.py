"""Jobs de email: "Hoy toca" (07:30) y "Revisión del día" (21:30), a la hora de cada cuenta.
Idempotentes por día."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlmodel import Session, col, select

from kairos.domain.email import RenderedEmail
from kairos.engine.calendar import week_start
from kairos.infra.db import session_uid
from kairos.infra.email import sender
from kairos.infra.log import get_logger
from kairos.infra.models import DEFAULT_USER_ID, EmailLog, User
from kairos.infra.settings import get_settings
from kairos.services import ai
from kairos.services import plan as plan_svc
from kairos.services.emails.render import render_evening, render_morning

log = get_logger(__name__)


def already_sent(session: Session, kind: str, day: date) -> bool:
    """¿Ya salió el envío programado? Los envíos forzados (pruebas, botón de Ajustes) no cuentan:
    si no, probar el email por la tarde se comería el de las 21:30."""
    q = select(EmailLog).where(
        EmailLog.kind == kind, EmailLog.day == day, EmailLog.ok, col(EmailLog.forced).is_(False)
    )
    return session.exec(q).first() is not None


def attempted(session: Session, kind: str, day: date) -> bool:
    """¿Ya se intentó hoy el envío programado, saliera bien o no? El scheduler pasa cada minuto:
    un fallo de SMTP no debe repetir el cierre del día (ni la IA) cada minuto."""
    q = select(EmailLog).where(
        EmailLog.kind == kind, EmailLog.day == day, col(EmailLog.forced).is_(False)
    )
    return session.exec(q).first() is not None


def mark_done(session: Session, kind: str, day: date, ok: bool = True) -> None:
    """Deja constancia de un trabajo del día sin email (p. ej. el cierre con el email apagado)."""
    session.add(EmailLog(kind=kind, day=day, ok=ok))
    session.commit()


def recipient(session: Session) -> str:
    """A quién van los emails de esta cuenta: su email; la cuenta original, si no tiene, el del
    .env (como siempre)."""
    uid = session_uid(session)
    user = session.get(User, uid)
    email = user.email if user else ""
    if not email and uid == DEFAULT_USER_ID:
        email = get_settings().email_to
    return email


def _deliver(
    session: Session, kind: str, day: date, email: RenderedEmail, force: bool
) -> dict[str, Any]:
    settings = get_settings()
    entry = EmailLog(kind=kind, day=day, forced=force)
    try:
        sender.send(settings, email, recipient(session))
        entry.ok = True
    except Exception as exc:
        entry.error = f"{type(exc).__name__}: {str(exc)[:300]}"
        log.error("email.failed", kind=kind, error=type(exc).__name__)
        session.add(entry)
        session.commit()
        raise RuntimeError(f"No se pudo enviar el email: {entry.error}") from exc
    session.add(entry)
    session.commit()
    return {"ok": True, "kind": kind, "day": day.isoformat(), "subject": email.subject}


def build_morning(session: Session, day: date) -> RenderedEmail:
    plan_svc.ensure_plan(session, week_start(day), 14)
    return render_morning(session, day, get_settings().base_url)


def build_evening(session: Session, day: date, use_ai: bool = True) -> RenderedEmail:
    review = ai.run_daily_review(session, day, use_ai=use_ai)
    return render_evening(session, review, get_settings().base_url)


def send_morning(session: Session, day: date, force: bool = False) -> dict[str, Any]:
    if not force and already_sent(session, "morning", day):
        return {"ok": True, "skipped": "ya enviado"}
    return _deliver(session, "morning", day, build_morning(session, day), force)


def send_evening(session: Session, day: date, force: bool = False) -> dict[str, Any]:
    if not force and already_sent(session, "evening", day):
        return {"ok": True, "skipped": "ya enviado"}
    email = build_evening(session, day)
    result = _deliver(session, "evening", day, email, force)
    return result
