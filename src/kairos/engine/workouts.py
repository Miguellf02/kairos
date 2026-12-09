"""Parseo de entrenos en texto libre ("6 km suaves", "fuerza pierna 45 min")."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from kairos.domain.enums import SessionKind

_KM = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:km|k|kms|kilómetros|kilometros)\b")
_MIN = re.compile(r"(\d+)\s*(?:min|mins|minutos|m\b|')")
_HOURS = re.compile(r"(\d+(?:[.,]\d+)?)\s*h(?:oras?)?\s*(\d+)?")

_RUN_WORDS = (
    "correr",
    "carrera",
    "rodaje",
    "run",
    "trote",
    "series",
    "tempo",
    "fartlek",
    "tirada",
    "suaves",
    "suave",
    "corrido",
)
_STRENGTH_WORDS = (
    "fuerza",
    "pecho",
    "triceps",
    "hombro",
    "espalda",
    "biceps",
    "pierna",
    "gym",
    "gimnasio",
    "pesas",
    "core",
    "dominadas",
    "sentadilla",
    "torso",
    "pull",
    "push",
    "legs",
)
_MMA_WORDS = (
    "mma",
    "bjj",
    "jiu",
    "grappling",
    "boxeo",
    "muay",
    "kick",
    "sparring",
    "lucha",
)
_MOBILITY_WORDS = ("movilidad", "yoga", "estiramientos", "sauna", "pilates", "foam")


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in text if not unicodedata.combining(c))


@dataclass(frozen=True)
class ParsedWorkout:
    kind: SessionKind
    duration_min: int | None
    distance_km: float | None


def parse_workout(text: str) -> ParsedWorkout:
    t = _norm(text)
    km_match = _KM.search(t)
    distance = float(km_match.group(1).replace(",", ".")) if km_match else None

    duration: int | None = None
    if m := _MIN.search(t):
        duration = int(m.group(1))
    elif m := _HOURS.search(t):
        hours = float(m.group(1).replace(",", "."))
        duration = int(hours * 60) + (int(m.group(2)) if m.group(2) else 0)

    if distance is not None or any(w in t for w in _RUN_WORDS):
        long_run = (distance is not None and distance >= 12) or "larga" in t or "tirada" in t
        kind = SessionKind.long_run if long_run else SessionKind.run
    elif any(re.search(r"\b" + w, t) for w in _MMA_WORDS):
        kind = SessionKind.mma
    elif any(w in t for w in _STRENGTH_WORDS):
        kind = SessionKind.strength
    elif any(w in t for w in _MOBILITY_WORDS):
        kind = SessionKind.mobility
    else:
        kind = SessionKind.other
    return ParsedWorkout(kind, duration, distance)


def same_family(a: SessionKind, b: SessionKind) -> bool:
    runs = {SessionKind.run, SessionKind.long_run}
    return a == b or (a in runs and b in runs)
