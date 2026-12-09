"""Construcción de los emails: datos → (asunto, HTML, texto plano, imágenes en línea).

Todas las cifras salen del motor (plan, puntuación, desviaciones). El único texto redactado por
la IA son las `lines` de la revisión, ya validadas por `ai/guard.py` antes de guardarse.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlmodel import Session

from kairos.brand import BRAND
from kairos.domain.email import RenderedEmail
from kairos.engine.calendar import MONTH_NAMES, human_date
from kairos.engine.calendar import WEEKDAY_NAMES as WEEKDAYS
from kairos.infra.models import DailyReview, EventKind
from kairos.services import calendar as cal
from kairos.services import focus as focus_svc
from kairos.services import state

_env = Environment(
    loader=FileSystemLoader(Path(__file__).parent / "templates"),
    autoescape=select_autoescape(["html", "j2"]),
    trim_blocks=True,
    lstrip_blocks=True,
)

ASSETS = Path(__file__).parent / "assets"
LOGO_CID = f"logo@{BRAND.slug}"
HEADER_CID = f"header@{BRAND.slug}"
DONE_SCORE = 80  # engine/compliance: desde aquí el día cuenta como hecho

KIND_LABEL = {
    EventKind.reminder: "Recordatorio",
    EventKind.exam: "Examen",
    EventKind.deadline: "Entrega",
    EventKind.event: "Evento",
}


def _images(day: date) -> dict[str, Path]:
    """Logo + cabecera de contornos del día de la semana (generados por web/scripts/brand.ts)."""
    return {LOGO_CID: ASSETS / "logo.png", HEADER_CID: ASSETS / f"header-{day.weekday()}.png"}


def _base(day: date, app_url: str) -> dict[str, Any]:
    return {
        "brand": BRAND.name,
        "logo_cid": LOGO_CID,
        "header_cid": HEADER_CID,
        "logo_w": 78,  # logo.png es 312x80 (4x)
        "logo_h": 20,
        "app_url": app_url,
    }


def _num(v: float | None, digits: int = 0) -> str:
    if v is None:
        return "—"
    return f"{v:.{digits}f}".replace(".", ",")  # sin separador de miles: 2250 kcal


def _meta(duration_min: int, distance_km: float | None, kind: str) -> str:
    parts = [f"{duration_min} min"]
    if distance_km:
        parts.append(f"{_num(distance_km, 1).removesuffix(',0')} km")
        if kind in ("run", "long_run"):
            pace = round(duration_min * 60 / distance_km)
            parts.append(f"≈{pace // 60}:{pace % 60:02d}/km")
    return " · ".join(parts)


def _sessions(session: Session, d: date) -> list[dict[str, Any]]:
    return [
        {
            "time": s.time,
            "title": s.title,
            "meta": _meta(s.duration_min, s.distance_km, s.kind),
            "description": s.description,
        }
        for s in state.sessions_between(session, d, d)
    ]


def _sessions_text(sessions: list[dict[str, Any]]) -> list[str]:
    if not sessions:
        return ["  Descanso."]
    return [f"  {s['time']}  {s['title']} ({s['meta']})" for s in sessions]


def _agenda(session: Session, d: date) -> list[str]:
    """Eventos del calendario de ese día, ya formateados ("10:00 · Examen: Cálculo")."""
    return [
        f"{e.time or 'Todo el día'} · {KIND_LABEL[e.kind]}: {e.title}"
        + (" (hecho)" if e.done else "")
        for e in cal.events_on(session, d)
    ]


def _upcoming(session: Session, d: date, days: int = 7) -> list[str]:
    """Exámenes y entregas de los próximos días (sin contar `d`)."""
    out = []
    for e in cal.upcoming_deadlines(session, d + timedelta(days=1), days - 1):
        left = (e.day - d).days
        when = "mañana" if left == 1 else f"en {left} días"
        out.append(
            f"{WEEKDAYS[e.day.weekday()][:3]} {e.day.day} {MONTH_NAMES[e.day.month - 1][:3]}"
            f" · {KIND_LABEL[e.kind]}: {e.title} ({when})"
        )
    return out


STATUS_LABEL = {
    "done": "Hecho",
    "partial": "A medias",
    "missed": "No hecho",
    "cut": "Recortado",
    "pending": "",
}


def _focus(session: Session, d: date, base_url: str) -> dict[str, Any] | None:
    """Bloque del foco del día (si hay foco), con los links para marcarlo desde el email."""
    f = focus_svc.summary(session, d)
    if f is None or not (f["active"] or f["countdown"]):
        return None
    root = base_url.rstrip("/")
    for b in f["blocks"]:
        b["status_label"] = STATUS_LABEL.get(b["status"], "")
        b["links"] = {r: f"{root}/foco/marcar/{b['id']}/{r}" for r in ("done", "partial", "missed")}
    f["cap_label"] = f"{f['cap']} min" if f["active"] and f["cap"] else ""
    if f["active"] and not f["blocks"] and not f["note"]:
        f["note"] = "Hoy no hay bloque."
    return f


def _focus_text(f: dict[str, Any] | None, links: bool = False) -> list[str]:
    if f is None:
        return []
    out = [f["countdown"] or f["title"].upper()]
    if f["note"]:
        out.append(f"  {f['note']}")
    for b in f["blocks"]:
        out.append(f"  {b['minutes']}' {b['title']}")
        if b["deliverable"]:
            out.append(f"     {b['deliverable']}")
        if links and b["status"] == "pending":
            out.append(f"     Hecho: {b['links']['done']}")
            out.append(f"     A medias: {b['links']['partial']}")
            out.append(f"     No: {b['links']['missed']}")
    return [*out, ""]


def render_morning(session: Session, day: date, base_url: str) -> RenderedEmail:
    plan = state.day_plans_between(session, day, day).get(day)
    sessions = _sessions(session, day)
    comp = state.compliance_between(session, day, day, day)[day]
    checklist = [i.label for i in comp.items]
    prog = state.program(session, day)
    days_left = prog.days_to_race(day)
    subtitle = prog.phase(day).label
    if days_left is not None and prog.race_name:
        race = "al maratón" if prog.custom else f"a {prog.race_name}"
        subtitle += f" · {days_left} días {race}"
    first = sessions[0] if sessions else None
    agenda, upcoming = _agenda(session, day), _upcoming(session, day)
    app_url = base_url.rstrip("/") + "/"
    subject = "Hoy toca: " + (f"{first['title']} a las {first['time']}" if first else "descanso")
    focus = _focus(session, day, base_url)
    if focus and focus["blocks"]:
        subject = f"Hoy toca: {focus['blocks'][0]['title']}" + (
            f" y {first['title']} a las {first['time']}" if first else ""
        )
    ctx = _base(day, app_url) | {
        "subject": subject,
        "preheader": (focus["countdown"] if focus else "") or (plan.focus if plan else ""),
        "focus": focus,
        "eyebrow": "Hoy toca",
        "title": human_date(day),
        "subtitle": subtitle,
        "day_focus": plan.focus if plan else "",
        "why": plan.why if plan else "",
        "sessions": sessions,
        "kcal_target": _num(plan.kcal_target) if plan else "—",
        "protein_target_g": _num(plan.protein_target_g) if plan else "—",
        "checklist": checklist,
        "agenda": agenda,
        "upcoming": upcoming,
        "cta": f"Abrir {BRAND.name.lower()}",
        "footer": f"Enviado por {BRAND.name.lower()} a las 07:30. Registra comidas y entrenos en "
        "texto libre desde la app.",
    }
    text = "\n".join(
        [
            f"HOY TOCA — {human_date(day)}",
            ctx["subtitle"],
            "",
            *_focus_text(focus),
            *([f"Foco: {ctx['day_focus']}", ""] if ctx["day_focus"] else []),
            "ENTRENO",
            *_sessions_text(sessions),
            "",
            f"NUTRICIÓN: {ctx['kcal_target']} kcal · {ctx['protein_target_g']} g de proteína",
            *([f"  {ctx['why']}"] if ctx["why"] else []),
            "",
            *(["AGENDA DE HOY", *[f"  {x}" for x in agenda], ""] if agenda else []),
            *(["PRÓXIMAS FECHAS", *[f"  {x}" for x in upcoming], ""] if upcoming else []),
            "CHECKLIST",
            *[f"  [ ] {c}" for c in checklist],
            "",
            f"{ctx['cta']}: {app_url}",
        ]
    )
    html = _env.get_template("morning.html.j2").render(**ctx)
    return RenderedEmail(subject, html, text, _images(day))


def _score(c: dict[str, Any]) -> int:
    """Puntuación del motor. Revisiones de la v1 (sin `score`): proporción de ítems hechos."""
    if c.get("score") is not None:
        return int(c["score"])
    total = len(c.get("done", [])) + len(c.get("missed", [])) + len(c.get("pending", []))
    return round(100 * len(c.get("done", [])) / total) if total else 0


def render_evening(session: Session, review: DailyReview, base_url: str) -> RenderedEmail:
    day = review.day
    c = review.content
    tomorrow = day + timedelta(days=1)
    t_plan = state.day_plans_between(session, tomorrow, tomorrow).get(tomorrow)
    t_sessions = _sessions(session, tomorrow)
    done, missed, pending = c.get("done", []), c.get("missed", []), c.get("pending", [])
    score = _score(c)
    lines: list[str] = c.get("lines") or ([c["summary"]] if c.get("summary") else [])
    check_url = f"{base_url.rstrip('/')}/dia/{day.isoformat()}"
    verdict = "día hecho" if score >= DONE_SCORE else "por debajo de 80"
    subject = f"Revisión del día: {score}/100, {verdict}"
    author_note = "redactada con IA · cifras verificadas" if review.ai else "plantilla, sin IA"
    focus = _focus(session, day, base_url)
    if focus is not None and not focus["blocks"]:
        focus = None  # por la noche solo se pregunta si había algo que hacer
    ctx = _base(day, check_url) | {
        "focus": focus,
        "subject": subject,
        "preheader": (lines[0] if lines else "")[:140],
        "eyebrow": "Revisión del día",
        "title": human_date(day),
        "subtitle": f"{len(done)} de {len(done) + len(missed) + len(pending)} hábitos hechos",
        "score": score,
        "author_note": author_note,
        "lines": lines,
        "done": done,
        "missed": missed,
        "pending": pending,
        "check_url": check_url,
        "deviations": c.get("deviations", []),
        "replan_changes": c.get("replan_changes", []),
        "tomorrow_date": human_date(tomorrow),
        "tomorrow_sessions": t_sessions,
        "tomorrow_agenda": _agenda(session, tomorrow),
        "tomorrow_kcal": _num(t_plan.kcal_target) if t_plan else "—",
        "tomorrow_protein": _num(t_plan.protein_target_g) if t_plan else "—",
        "focus_tomorrow": c.get("focus_tomorrow", ""),
        "cta": "Marcar lo que falta" if pending else "Ver el día",
        "footer": f"Enviado por {BRAND.name.lower()} a las 21:30. Un mal día no se compensa con "
        "extremos: mañana, el plan normal.",
    }
    text_lines = [
        f"REVISIÓN DEL DÍA — {human_date(day)}",
        f"Puntuación: {score}/100 ({verdict}) · {author_note}",
        "",
        *(["¿HECHO?", *_focus_text(focus, links=True)] if focus else []),
        *lines,
        "",
        "CHECKLIST",
        *[f"  [x] {x}" for x in done],
        *[f"  [ ] {x} (no)" for x in missed],
    ]
    if pending:
        text_lines += ["", "SIN MARCAR", *[f"  [ ] {x}" for x in pending], f"  {check_url}"]
    if ctx["deviations"]:
        text_lines += ["", "DESVIACIONES", *[f"  - {x}" for x in ctx["deviations"]]]
    if ctx["replan_changes"]:
        text_lines += ["", "CAMBIOS EN EL PLAN", *[f"  - {x}" for x in ctx["replan_changes"]]]
    text_lines += [
        "",
        f"MAÑANA — {human_date(tomorrow)}",
        *_sessions_text(t_sessions),
        f"  {ctx['tomorrow_kcal']} kcal · {ctx['tomorrow_protein']} g de proteína",
        *[f"  {x}" for x in ctx["tomorrow_agenda"]],
    ]
    html = _env.get_template("evening.html.j2").render(**ctx)
    return RenderedEmail(subject, html, "\n".join(text_lines), _images(day))
