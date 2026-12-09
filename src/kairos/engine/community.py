"""Comunidad: emparejar personas de la misma ciudad con objetivos parecidos. Puro, sin IO.

Diseño en docs/COMMUNITY.md. Principios que este módulo hace cumplir:
- Solo se empareja dentro de la misma ciudad (nunca coordenadas ni distancias).
- Con pocos perfiles visibles en una ciudad no se enseñan personas, solo un recuento: con dos o
  tres, alias + carrera + horario bastan para identificar a alguien.
- Ritmo en bandas de 30 s/km, nunca el ritmo exacto.
- Un bloqueo, en cualquier sentido, excluye a la pareja.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

MIN_PROFILES_PER_CITY = 10  # por debajo, solo recuento agregado
MAX_MATCHES = 5
SAME_DISTANCE_MAX_DAYS = 42  # misma distancia con fecha a menos de 6 semanas
INTROS_PER_WEEK = 5
MESSAGE_MAX_LEN = 1000
SAFE_MESSAGES_BEFORE_CONTACT = 3  # mensajes de cada parte antes de permitir enlaces o teléfonos

# Bandas de ritmo suave, en s/km: (límite superior exclusivo, etiqueta).
PACE_BANDS: tuple[tuple[int, str], ...] = (
    (270, "<4:30"),
    (300, "4:30-5:00"),
    (330, "5:00-5:30"),
    (360, "5:30-6:00"),
    (390, "6:00-6:30"),
    (420, "6:30-7:00"),
    (10**6, ">7:00"),
)

# Disponibilidad: {laborable, finde} × {mañana, mediodía, tarde}.
SLOTS: tuple[str, ...] = (
    "weekday_morning",
    "weekday_midday",
    "weekday_evening",
    "weekend_morning",
    "weekend_midday",
    "weekend_evening",
)
SLOT_LABEL = {
    "weekday_morning": "entre semana por la mañana",
    "weekday_midday": "entre semana a mediodía",
    "weekday_evening": "entre semana por la tarde",
    "weekend_morning": "el fin de semana por la mañana",
    "weekend_midday": "el fin de semana a mediodía",
    "weekend_evening": "el fin de semana por la tarde",
}

DISCIPLINES: tuple[str, ...] = ("carrera", "trail", "fuerza", "ciclismo", "natación")

# Puntos por motivo (más alto = más importante). Solo ordenan; no se enseñan.
SCORE_SAME_EVENT = 50
SCORE_SAME_DISTANCE = 30
SCORE_SAME_DISCIPLINE = 10
SCORE_SAME_PACE = 20
SCORE_ADJACENT_PACE = 10
SCORE_PER_SHARED_SLOT = 5


def pace_band(easy_s_per_km: int) -> int:
    """Índice de la banda de un ritmo suave (s/km)."""
    for i, (upper, _) in enumerate(PACE_BANDS):
        if easy_s_per_km < upper:
            return i
    return len(PACE_BANDS) - 1


def pace_band_label(band: int) -> str:
    return PACE_BANDS[max(0, min(band, len(PACE_BANDS) - 1))][1]


@dataclass(frozen=True)
class Goal:
    """Objetivo anunciado: una carrera (nombre normalizado, fecha y distancia)."""

    name: str
    on: date
    distance_km: float

    @property
    def key(self) -> str:
        return " ".join(self.name.lower().split())


@dataclass(frozen=True)
class CommunityCard:
    """Lo único que la comunidad sabe de alguien (docs/COMMUNITY.md, principio 4)."""

    profile_id: int
    alias: str
    city: str
    pace_band: int
    slots: frozenset[str]
    disciplines: frozenset[str]
    goal: Goal | None = None
    blocked: frozenset[int] = field(default_factory=frozenset)  # profile_id que ha bloqueado


@dataclass(frozen=True)
class Match:
    card: CommunityCard
    score: int
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class MatchResult:
    city: str
    visible_in_city: int  # incluyéndote
    threshold: int
    matches: tuple[Match, ...]  # vacío si no se llega al umbral

    @property
    def enough(self) -> bool:
        return self.visible_in_city >= self.threshold


def _goal_reason(a: Goal | None, b: Goal | None) -> tuple[int, str | None]:
    if a is None or b is None:
        return 0, None
    if a.key == b.key and a.on == b.on:
        return SCORE_SAME_EVENT, f"preparáis la misma carrera ({b.name})"
    if (
        abs(a.distance_km - b.distance_km) < 0.5
        and abs((a.on - b.on).days) <= SAME_DISTANCE_MAX_DAYS
    ):
        return SCORE_SAME_DISTANCE, "misma distancia en fechas cercanas"
    return 0, None


def score(me: CommunityCard, other: CommunityCard) -> Match | None:
    """Coincidencia de `other` para `me`, o None si no hay ninguna razón para presentaros."""
    if other.profile_id == me.profile_id or other.city != me.city:
        return None
    if other.profile_id in me.blocked or me.profile_id in other.blocked:
        return None
    points = 0
    reasons: list[str] = []
    goal_pts, goal_reason = _goal_reason(me.goal, other.goal)
    if goal_reason:
        points += goal_pts
        reasons.append(goal_reason)
    elif me.disciplines & other.disciplines:
        points += SCORE_SAME_DISCIPLINE
        reasons.append("misma disciplina: " + ", ".join(sorted(me.disciplines & other.disciplines)))
    gap = abs(me.pace_band - other.pace_band)
    if gap == 0:
        points += SCORE_SAME_PACE
        reasons.append("misma banda de ritmo suave")
    elif gap == 1:
        points += SCORE_ADJACENT_PACE
        reasons.append("ritmo suave parecido")
    shared = [s for s in SLOTS if s in me.slots and s in other.slots]
    if shared:
        points += SCORE_PER_SHARED_SLOT * len(shared)
        reasons.append("los dos podéis " + SLOT_LABEL[shared[0]])
    # Sin objetivo ni disciplina en común no hay motivo real para presentaros.
    if goal_reason is None and not (me.disciplines & other.disciplines):
        return None
    return Match(card=other, score=points, reasons=tuple(reasons))


def find_matches(
    me: CommunityCard,
    visible: list[CommunityCard],
    threshold: int = MIN_PROFILES_PER_CITY,
    limit: int = MAX_MATCHES,
) -> MatchResult:
    """Coincidencias de `me` entre los perfiles visibles. Orden estable: puntos, luego id."""
    in_city = [c for c in visible if c.city == me.city]
    count = len({c.profile_id for c in in_city} | {me.profile_id})
    if count < threshold:
        return MatchResult(me.city, count, threshold, ())
    found = [m for c in in_city if (m := score(me, c)) is not None]
    found.sort(key=lambda m: (-m.score, m.card.profile_id))
    return MatchResult(me.city, count, threshold, tuple(found[:limit]))


def contact_allowed(sent_by_me: int, sent_by_other: int) -> bool:
    """Enlaces, emails o teléfonos solo cuando las dos partes llevan un rato hablando."""
    return min(sent_by_me, sent_by_other) >= SAFE_MESSAGES_BEFORE_CONTACT


_URL = re.compile(r"(https?://|www\.|\b[\w-]+\.(com|es|net|org|io|me|app)\b)", re.IGNORECASE)
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")
_PHONE = re.compile(r"(\+?\d[\d\s.-]{7,}\d)")
_HANDLE = re.compile(r"(^|\s)@\w{3,}")


def contains_contact(text: str) -> bool:
    """Enlace, email, teléfono o @usuario: datos de contacto fuera de la app."""
    return any(p.search(text) for p in (_URL, _EMAIL, _PHONE, _HANDLE))


# Lista cerrada: capitales de provincia y ciudades grandes. La ciudad se elige, no se deduce.
def _fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


CITIES: tuple[str, ...] = tuple(
    sorted(
        {
            "A Coruña",
            "Albacete",
            "Alcalá de Henares",
            "Alcobendas",
            "Alicante",
            "Almería",
            "Ávila",
            "Badajoz",
            "Barcelona",
            "Bilbao",
            "Burgos",
            "Cáceres",
            "Cádiz",
            "Cartagena",
            "Castellón de la Plana",
            "Ceuta",
            "Ciudad Real",
            "Córdoba",
            "Cuenca",
            "Elche",
            "Getafe",
            "Gijón",
            "Girona",
            "Granada",
            "Guadalajara",
            "Huelva",
            "Huesca",
            "Jaén",
            "Jerez de la Frontera",
            "L'Hospitalet de Llobregat",
            "Las Palmas de Gran Canaria",
            "León",
            "Leganés",
            "Lleida",
            "Logroño",
            "Lugo",
            "Madrid",
            "Málaga",
            "Marbella",
            "Melilla",
            "Móstoles",
            "Murcia",
            "Ourense",
            "Oviedo",
            "Palencia",
            "Palma",
            "Pamplona",
            "Pontevedra",
            "Salamanca",
            "San Sebastián",
            "Santa Cruz de Tenerife",
            "Santander",
            "Segovia",
            "Sevilla",
            "Soria",
            "Tarragona",
            "Teruel",
            "Toledo",
            "Valencia",
            "Valladolid",
            "Vigo",
            "Vitoria-Gasteiz",
            "Zamora",
            "Zaragoza",
            "Alcorcón",
            "Fuenlabrada",
            "Badalona",
            "Sabadell",
            "Terrassa",
            "Dos Hermanas",
            "Torrejón de Ardoz",
            "Las Rozas de Madrid",
            "Pozuelo de Alarcón",
            "Majadahonda",
            "Rivas-Vaciamadrid",
            "San Sebastián de los Reyes",
            "Boadilla del Monte",
        },
        key=_fold,
    )
)
