"""Tablas de la base de datos (SQLModel sobre SQLAlchemy 2 + SQLite)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import JSON, Column, Text, UniqueConstraint
from sqlmodel import Field, SQLModel

from kairos.domain.enums import (
    ChecklistKind,
    EventKind,
    Horizon,
    MealStatus,
    SessionKind,
    SessionStatus,
)

__all__ = [
    "ChecklistKind",
    "EventKind",
    "Horizon",
    "MealStatus",
    "SessionKind",
    "SessionStatus",
]


def utcnow() -> datetime:
    return datetime.now(UTC)


# Multiusuario: todas las tablas de datos personales llevan user_id. La sesión de BD sabe de qué
# usuario es (infra/db.py) y filtra y rellena user_id sola (docs/adr/0005-cuentas.md).
DEFAULT_USER_ID = 1  # la cuenta original (admin), con todos los datos de antes de las cuentas


class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str = ""
    username: str | None = Field(default=None, unique=True, index=True)
    password_hash: str = ""
    is_admin: bool = False
    email: str = ""  # emails de las 07:30 y 21:30; vacío = sin emails
    created_at: datetime = Field(default_factory=utcnow)
    last_login_at: datetime | None = None
    # Automatizaciones, editables en Ajustes: qué emails recibe y a qué hora (Europe/Madrid).
    morning_email: bool = True
    morning_time: str = "07:30"
    evening_email: bool = True
    evening_time: str = "21:30"


class Invite(SQLModel, table=True):
    """Invitación de un solo uso para crear una cuenta. Solo se guarda el hash del token."""

    id: int | None = Field(default=None, primary_key=True)
    token_hash: str = Field(unique=True, index=True)
    created_by: int = Field(foreign_key="user.id")
    created_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime
    used_at: datetime | None = None
    used_by: int | None = Field(default=None, foreign_key="user.id")


def user_fk() -> Any:
    return Field(default=DEFAULT_USER_ID, foreign_key="user.id", index=True)


class CalendarEvent(SQLModel, table=True):
    """Lo que el usuario apunta en el calendario: recordatorios, exámenes, entregas, eventos."""

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = user_fk()
    title: str
    kind: EventKind = EventKind.reminder
    day: date = Field(index=True)
    end_day: date | None = None  # eventos de varios días (inclusive)
    time: str | None = None  # "HH:MM" Europe/Madrid; None = todo el día
    notes: str = Field(default="", sa_column=Column(Text, nullable=False, default=""))
    done: bool = False
    created_at: datetime = Field(default_factory=utcnow)


class Profile(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = user_fk()
    name: str = ""
    birth_date: date | None = None
    sex: str = "male"
    height_cm: float = 178
    city: str = ""
    occupation: str = ""
    start_weight_kg: float = 78
    target_weight_kg: float = 70
    target_date: date | None = None
    training_stopped_since: date | None = None
    notes: str = Field(default="", sa_column=Column(Text, nullable=False, default=""))
    work_schedule: list[dict[str, Any]] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    vision: str = Field(default="", sa_column=Column(Text, nullable=False, default=""))
    # Marca de referencia para los ritmos (engine.paces)
    ref_race_km: float | None = None
    ref_race_time_s: int | None = None
    ref_race_date: date | None = None
    # Programa del plan: "maraton2027" = el plan hecho a medida de la cuenta original;
    # "general" = el que se construye con las preferencias de abajo (engine/general.py).
    program: str = "general"
    goal_type: str = "fitness"  # fat_loss | muscle | fitness | race
    days_per_week: int = 3
    activities: list[str] = Field(
        default_factory=lambda: ["run", "strength"], sa_column=Column(JSON, nullable=False)
    )
    level: str = "new"  # new | regular
    train_time: str = "18:30"  # hora a la que suele entrenar entre semana
    race_name: str = ""
    race_date: date | None = None
    race_km: float | None = None
    plan_start: date | None = None  # lunes en que empezó su plan
    updated_at: datetime = Field(default_factory=utcnow)


class Goal(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = user_fk()
    title: str
    description: str = Field(default="", sa_column=Column(Text, nullable=False, default=""))
    horizon: Horizon = Horizon.main
    deadline: date | None = None
    metric_name: str | None = None
    metric_unit: str | None = None
    metric_start: float | None = None
    metric_target: float | None = None
    metric_current: float | None = None
    position: int = 0
    archived: bool = False
    created_at: datetime = Field(default_factory=utcnow)


class ChecklistItem(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = user_fk()
    label: str
    kind: ChecklistKind = ChecklistKind.manual
    position: int = 0
    active: bool = True
    active_until: date | None = None  # p. ej. "estudio de la cert" hasta el 18 dic
    weight: float | None = None  # peso en la puntuación; None = por defecto del tipo


class CheckEntry(SQLModel, table=True):
    __table_args__ = (
        UniqueConstraint("user_id", "day", "item_id", name="uq_checkentry_user_day_item"),
    )
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = user_fk()
    day: date = Field(index=True)
    item_id: int = Field(foreign_key="checklistitem.id", index=True)
    done: bool
    updated_at: datetime = Field(default_factory=utcnow)


class Meal(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = user_fk()
    day: date = Field(index=True)
    text: str
    items: list[dict[str, Any]] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    kcal: float | None = None
    protein_g: float | None = None
    confidence: float | None = None
    status: MealStatus = MealStatus.pending
    notes: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class Workout(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = user_fk()
    day: date = Field(index=True)
    text: str
    kind: SessionKind = SessionKind.other
    duration_min: int | None = None
    distance_km: float | None = None
    created_at: datetime = Field(default_factory=utcnow)


class WeightEntry(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("user_id", "day", name="uq_weightentry_user_day"),)
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = user_fk()
    day: date = Field(index=True)
    kg: float
    created_at: datetime = Field(default_factory=utcnow)


class DayPlan(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("user_id", "day", name="uq_dayplan_user_day"),)
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = user_fk()
    day: date = Field(index=True)
    kcal_target: int
    protein_target_g: int
    fat_min_g: int | None = None
    carbs_g: int | None = None
    why: str = ""  # una línea, por plantilla del motor (nunca LLM)
    focus: str = ""
    notes: str = ""
    source: str = "engine"  # engine | replan | manual (v1: coach | fallback)
    updated_at: datetime = Field(default_factory=utcnow)


class PlannedSession(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = user_fk()
    day: date = Field(index=True)
    time: str  # "HH:MM" Europe/Madrid
    kind: SessionKind
    title: str
    description: str = ""
    duration_min: int = 45
    distance_km: float | None = None
    intensity: str | None = None  # easy | quality | long | race | heavy | light
    status: SessionStatus = SessionStatus.planned
    source: str = "fallback"
    created_at: datetime = Field(default_factory=utcnow)


class DailyReview(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("user_id", "day", name="uq_dailyreview_user_day"),)
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = user_fk()
    day: date = Field(index=True)
    content: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    ai: bool = False
    created_at: datetime = Field(default_factory=utcnow)


class StrategyReview(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = user_fk()
    week_start: date = Field(index=True)
    content: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utcnow)


class AgentRun(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = user_fk()
    agent: str = Field(index=True)
    started_at: datetime = Field(default_factory=utcnow, index=True)
    duration_ms: int = 0
    ok: bool = False
    attempts: int = 0
    input_summary: str = Field(default="", sa_column=Column(Text, nullable=False, default=""))
    output: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    error: str | None = Field(default=None, sa_column=Column(Text, nullable=True))
    cost_usd: float | None = None  # coste informado por el proveedor (suma de intentos)


class EmailLog(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = user_fk()
    kind: str = Field(index=True)  # morning | evening
    day: date = Field(index=True)
    sent_at: datetime = Field(default_factory=utcnow)
    ok: bool = False
    forced: bool = False
    error: str | None = None


class PlanChange(SQLModel, table=True):
    """Cada cambio automático del plan, con su motivo (replanificación determinista)."""

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = user_fk()
    day: date = Field(index=True)  # día en que se decide
    title: str
    from_day: date
    to_day: date | None = None  # None = descartada
    to_time: str | None = None
    reason: str
    created_at: datetime = Field(default_factory=utcnow)


class Focus(SQLModel, table=True):
    """Un foco: unos días con un plan diario de bloques (tiempo + entregable) hacia una fecha.

    Ejemplo: preparar la entrada en un trabajo nuevo, un examen, un lanzamiento. Lo que no se hace
    se reparte en los días que quedan sin pasar de los límites; si no cabe, se recorta lo de menos
    prioridad (engine/focus.py).
    """

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = user_fk()
    title: str  # "Entrada en un trabajo nuevo"
    target_label: str = ""  # cuenta atrás: "Faltan N días para <target_label>"
    target_date: date
    start: date
    end: date  # último día con bloques (inclusive)
    weekday_cap_min: int = 90
    weekend_cap_min: int = 240
    # Días con otro límite (0 = sin plan) y una nota: {"2026-12-17": {"cap": 0, "note": "Examen"}}
    days: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    areas: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    rules: str = Field(default="", sa_column=Column(Text, nullable=False, default=""))
    archived: bool = False
    created_at: datetime = Field(default_factory=utcnow)


class FocusBlock(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    user_id: int = user_fk()
    focus_id: int = Field(foreign_key="focus.id", index=True)
    day: date = Field(index=True)
    minutes: int
    title: str
    deliverable: str = Field(default="", sa_column=Column(Text, nullable=False, default=""))
    area: str = ""  # una de Focus.areas: decide qué se recorta antes
    protected: bool = False  # no se mueve ni se recorta
    status: str = "pending"  # pending | done | partial | missed | cut
    moved_from: date | None = None
    note: str = ""
    position: int = 0


class Food(SQLModel, table=True):
    """BD local de alimentos. `owner_id` None = común (semilla); con dueño = alimento personal
    (sale de corregir una estimación)."""

    __tablename__ = "foods"
    __table_args__ = (UniqueConstraint("owner_id", "name", name="uq_foods_owner_name"),)

    id: int | None = Field(default=None, primary_key=True)
    owner_id: int | None = Field(default=None, foreign_key="user.id", index=True)
    name: str
    aliases: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    portion: str
    portion_g: float | None = None
    kcal: float
    protein_g: float
    category: str = "otros"
    source: str = "estimate"  # estimate | bedca | usda | personal
    created_at: datetime = Field(default_factory=utcnow)


class FoodCache(SQLModel, table=True):
    """Resultado del pipeline de comida por texto normalizado (para no volver a llamar al LLM)."""

    __tablename__ = "food_cache"
    __table_args__ = (UniqueConstraint("user_id", "key", name="uq_food_cache_user_key"),)

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = user_fk()
    key: str = Field(index=True)
    result: dict[str, Any] = Field(sa_column=Column(JSON, nullable=False))
    hits: int = 0
    created_at: datetime = Field(default_factory=utcnow)


# ------------------------------------------------------------------ comunidad (docs/COMMUNITY.md)
# Tablas aparte de las de salud: aquí no hay peso, comidas ni puntuaciones.


class CommunityProfile(SQLModel, table=True):
    """Ficha de comunidad: solo existe si la persona la activa (opt-in)."""

    __tablename__ = "community_profile"

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", unique=True, index=True)
    alias: str = Field(unique=True, index=True)
    city: str = Field(index=True)
    pace_band: int
    slots: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    disciplines: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    goal_name: str | None = None
    goal_date: date | None = None
    goal_distance_km: float | None = None
    visible: bool = True
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class CommunityIntro(SQLModel, table=True):
    """Propuesta de contacto. Solo si se acepta se pueden escribir mensajes."""

    __tablename__ = "community_intro"
    __table_args__ = (UniqueConstraint("from_profile_id", "to_profile_id", name="uq_intro_pair"),)

    id: int | None = Field(default=None, primary_key=True)
    from_profile_id: int = Field(foreign_key="community_profile.id", index=True)
    to_profile_id: int = Field(foreign_key="community_profile.id", index=True)
    note: str = ""
    status: str = "pending"  # pending | accepted | declined | closed
    created_at: datetime = Field(default_factory=utcnow)
    responded_at: datetime | None = None


class CommunityMessage(SQLModel, table=True):
    __tablename__ = "community_message"

    id: int | None = Field(default=None, primary_key=True)
    intro_id: int = Field(foreign_key="community_intro.id", index=True)
    from_profile_id: int = Field(foreign_key="community_profile.id")
    text: str
    created_at: datetime = Field(default_factory=utcnow)


class CommunityBlock(SQLModel, table=True):
    __tablename__ = "community_block"
    __table_args__ = (UniqueConstraint("profile_id", "blocked_profile_id", name="uq_block_pair"),)

    id: int | None = Field(default=None, primary_key=True)
    profile_id: int = Field(foreign_key="community_profile.id", index=True)
    blocked_profile_id: int = Field(foreign_key="community_profile.id")
    created_at: datetime = Field(default_factory=utcnow)


class CommunityReport(SQLModel, table=True):
    """Denuncia para revisión humana. Sobrevive a la baja de las partes, anonimizada."""

    __tablename__ = "community_report"

    id: int | None = Field(default=None, primary_key=True)
    reporter_profile_id: int | None = Field(default=None, foreign_key="community_profile.id")
    reported_profile_id: int | None = Field(default=None, foreign_key="community_profile.id")
    reason: str
    details: str = ""
    status: str = "open"  # open | reviewed
    created_at: datetime = Field(default_factory=utcnow)
