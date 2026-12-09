"""Scheduler en el mismo proceso (APScheduler 3, hilo en segundo plano, Europe/Madrid).

Jobs:
- cada minuto, por cuenta y a la hora que tenga en Ajustes (07:30 y 21:30 por defecto):
  "Hoy toca" (email) y "Revisión del día" (cierre del día + replan por reglas + redactor + email;
  el cierre corre aunque el email esté apagado)
- domingo 19:00 Strategist (revisión semanal, se ve en la pestaña Futuro)
- 04:00 mantenimiento del plan (el motor rellena los 14 días siguientes)

Cada job corre una vez por cuenta, con su sesión de BD atada a esa cuenta. Los jobs son
idempotentes (EmailLog) y tolerantes a fallos: el error de una cuenta se registra y no para las demás.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from typing import Any

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from kairos.engine.calendar import parse_hhmm, today_local, week_start
from kairos.infra.db import session_scope
from kairos.infra.log import get_logger
from kairos.infra.settings import Settings

log = get_logger(__name__)

_scheduler: BackgroundScheduler | None = None


def user_ids() -> list[int]:
    from sqlmodel import col, select

    from kairos.infra.models import User

    with session_scope(uid=None) as s:
        return [u for u in s.exec(select(User.id).order_by(col(User.id))) if u is not None]


def _safe(name: str, settings: Settings, fn: Callable[[Any, date], Any]) -> Callable[[], None]:
    def job() -> None:
        day = today_local(settings.tz)
        log.info("job.start", job=name)
        for uid in user_ids():
            try:
                with session_scope(uid=uid) as session:
                    fn(session, day)
                log.info("job.done", job=name, user_id=uid)
            except Exception as exc:
                log.exception("job.failed", job=name, user_id=uid, error=type(exc).__name__)

    return job


WINDOW_MIN = 60  # si la app estaba parada a la hora, se recupera dentro de esta ventana


def due(now: datetime, hhmm: str) -> bool:
    """¿Toca ya? Desde la hora hasta WINDOW_MIN minutos después."""
    t = parse_hhmm(hhmm)
    minutes = now.hour * 60 + now.minute - (t.hour * 60 + t.minute)
    return 0 <= minutes < WINDOW_MIN


def dispatch(session: Any, now: datetime) -> list[str]:
    """Lo que toca a esta cuenta en este minuto según sus automatizaciones. Idempotente por día
    (EmailLog): se puede llamar cada minuto."""
    from kairos.infra.db import session_uid
    from kairos.infra.models import User
    from kairos.services.emails.jobs import (
        attempted,
        mark_done,
        recipient,
        send_evening,
        send_morning,
    )

    user = session.get(User, session_uid(session))
    if user is None:
        return []
    day, ran = now.date(), []

    def once(kind: str, fn: Callable[[], Any]) -> None:
        if attempted(session, kind, day):
            return
        try:
            fn()
        except Exception:
            # Que conste el intento (si el envío no lo dejó ya): no se repite cada minuto.
            session.rollback()
            if not attempted(session, kind, day):
                mark_done(session, kind, day, ok=False)
            raise
        ran.append(kind)

    if user.morning_email and due(now, user.morning_time) and recipient(session):
        once("morning", lambda: send_morning(session, day))
    if due(now, user.evening_time):
        if user.evening_email and recipient(session):
            once("evening", lambda: send_evening(session, day))
        else:  # el cierre del día corre aunque no haya email
            once("review", lambda: _close_day(session, day))
    return ran


def _close_day(session: Any, day: date) -> None:
    from kairos.services import ai
    from kairos.services.emails.jobs import mark_done

    ai.run_daily_review(session, day)
    mark_done(session, "review", day)


def _dispatch_job(settings: Settings) -> Callable[[], None]:
    def job() -> None:
        now = datetime.now(settings.tz).replace(tzinfo=None)
        for uid in user_ids():
            try:
                with session_scope(uid=uid) as session:
                    ran = dispatch(session, now)
                if ran:
                    log.info("job.done", job=",".join(ran), user_id=uid)
            except Exception as exc:
                log.exception("job.failed", job="emails", user_id=uid, error=type(exc).__name__)

    return job


def _strategist(session: Any, day: date) -> None:
    from kairos.services.ai import run_strategy

    run_strategy(session, day)


def _plan_maintenance(session: Any, day: date) -> None:
    from kairos.services import plan as plan_svc

    plan_svc.ensure_plan(session, week_start(day), 14)


def _cron(hhmm: str, settings: Settings, **kw: Any) -> CronTrigger:
    t = parse_hhmm(hhmm)
    return CronTrigger(hour=t.hour, minute=t.minute, timezone=settings.tz, **kw)


def start_scheduler(settings: Settings) -> BackgroundScheduler:
    global _scheduler
    sched = BackgroundScheduler(
        timezone=settings.tz,
        job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 3600},
    )
    sched.add_job(
        _dispatch_job(settings),
        CronTrigger(minute="*", timezone=settings.tz),
        id="emails",
        name="Emails y cierre del día (hora de cada cuenta)",
    )
    sched.add_job(
        _safe("strategist", settings, _strategist),
        _cron(settings.strategist_time, settings, day_of_week="sun"),
        id="strategist_semanal",
        name="Domingo Strategist",
    )
    sched.add_job(
        _safe("plan", settings, _plan_maintenance),
        _cron("04:00", settings),
        id="mantenimiento_plan",
        name="04:00 Plan",
    )
    sched.start()
    _scheduler = sched
    log.info("scheduler.started", jobs=[j.id for j in sched.get_jobs()])
    return sched


def jobs_status() -> list[dict[str, Any]]:
    if _scheduler is None:
        return []
    return [
        {"id": j.name, "next_run": j.next_run_time.isoformat() if j.next_run_time else None}
        for j in _scheduler.get_jobs()
    ]
