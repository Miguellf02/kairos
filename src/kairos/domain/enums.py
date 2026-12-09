"""Enumerados del dominio (sin IO). Las tablas de infra/models.py los reutilizan."""

from __future__ import annotations

import enum


class Horizon(enum.StrEnum):
    main = "main"
    long = "long"
    short = "short"


class ChecklistKind(enum.StrEnum):
    manual = "manual"
    training = "training"
    kcal = "kcal"
    protein = "protein"
    sleep = "sleep"  # se marca a mano; alimenta la desviación de sueño
    alcohol = "alcohol"  # "0 alcohol": marcado como no hecho = hubo alcohol


class MealStatus(enum.StrEnum):
    pending = "pending"  # esperando al FoodEstimator
    estimated = "estimated"
    corrected = "corrected"  # corregida a mano por el usuario
    failed = "failed"  # IA no disponible o error: sin estimar


class SessionKind(enum.StrEnum):
    run = "run"
    long_run = "long_run"
    strength = "strength"
    mma = "mma"  # clase de MMA (técnica hasta el maratón)
    mobility = "mobility"
    other = "other"


class SessionStatus(enum.StrEnum):
    planned = "planned"
    done = "done"
    skipped = "skipped"


class EventKind(enum.StrEnum):
    reminder = "reminder"  # recordatorio
    exam = "exam"  # examen
    deadline = "deadline"  # entrega clave
    event = "event"  # cita / evento
