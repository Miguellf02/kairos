"""Comida: BD local de alimentos + pipeline de registro (determinista primero).

1. Caché por texto normalizado (si ya se resolvió ese texto, no se vuelve a calcular).
2. Emparejado contra la BD local (engine.food): alimentos comunes y personales.
3. Lo que no se reconoce lo estima el LLM (JSON validado). Sin LLM, la comida queda con lo
   reconocido y una nota de qué falta; si no se reconoce nada, queda "sin estimar".
4. Corregir una estimación crea un alimento personal con ese texto: la próxima vez sale de la BD.
"""

from __future__ import annotations

import csv
from functools import cache
from pathlib import Path
from typing import Any

from sqlmodel import Session, col, select

from kairos.ai import agents
from kairos.ai.client import LLMClient
from kairos.ai.runner import AgentFailed
from kairos.engine import food as engine
from kairos.infra.db import session_uid
from kairos.infra.log import get_logger
from kairos.infra.models import Food, FoodCache, Meal, MealStatus

log = get_logger(__name__)

SEED_CSV = Path(__file__).resolve().parents[1] / "data" / "foods_es.csv"
AI_CONFIDENCE_CAP = 0.75  # lo estimado por IA nunca se presenta como más fiable que la BD


@cache
def seed_rows() -> tuple[dict[str, str], ...]:
    with SEED_CSV.open(encoding="utf-8", newline="") as f:
        return tuple(csv.DictReader(f, delimiter="|"))


def sync_seed(session: Session) -> int:
    """Inserta o actualiza los alimentos comunes desde el CSV. Idempotente."""
    existing = {f.name: f for f in session.exec(select(Food).where(col(Food.owner_id).is_(None)))}
    changed = 0
    for r in seed_rows():
        values: dict[str, Any] = {
            "aliases": [a.strip() for a in r["aliases"].split(";") if a.strip()],
            "portion": r["portion"],
            "portion_g": float(r["portion_g"]) if r["portion_g"] else None,
            "kcal": float(r["kcal"]),
            "protein_g": float(r["protein_g"]),
            "category": r["category"],
            "source": r["source"],
        }
        f = existing.get(r["name"])
        if f is None:
            session.add(Food(name=r["name"], owner_id=None, **values))
            changed += 1
        elif any(getattr(f, k) != v for k, v in values.items()):
            for k, v in values.items():
                setattr(f, k, v)
            session.add(f)
            changed += 1
    if changed:
        session.commit()
    return changed


def _ref(f: Food) -> engine.FoodRef:
    return engine.FoodRef(
        id=f.id or 0,
        name=f.name,
        aliases=tuple(f.aliases),
        portion=f.portion,
        portion_g=f.portion_g,
        kcal=f.kcal,
        protein_g=f.protein_g,
        category=f.category,
        source="personal" if f.owner_id is not None else f.source,
    )


def foods(session: Session) -> list[Food]:
    """Comunes + los personales de la cuenta de la sesión (el filtro lo pone infra/db.py)."""
    q = select(Food)
    rows = list(session.exec(q))
    if not any(f.owner_id is None for f in rows):
        sync_seed(session)
        rows = list(session.exec(q))
    return rows


def index(session: Session) -> list[Any]:
    return engine.build_index([_ref(f) for f in foods(session)])


def parse_local(session: Session, text: str) -> engine.MealParse:
    return engine.parse(text, index(session))


def search(session: Session, q: str, limit: int = 20) -> list[Food]:
    key = engine.cache_key(q)
    rows = foods(session)
    if not key:
        return sorted(rows, key=lambda f: (f.owner_id is None, f.name))[:limit]
    hits = [
        f
        for f in rows
        if key in engine.cache_key(f.name) or any(key in engine.cache_key(a) for a in f.aliases)
    ]
    return sorted(hits, key=lambda f: (f.owner_id is None, len(f.name)))[:limit]


# ----------------------------------------------------------------------------- pipeline


def _cached(session: Session, key: str) -> FoodCache | None:
    return session.exec(select(FoodCache).where(FoodCache.key == key)).first()


def _apply(meal: Meal, result: dict[str, Any]) -> None:
    meal.items = result["items"]
    meal.kcal = round(sum(float(i["kcal"]) for i in meal.items))
    meal.protein_g = round(sum(float(i["protein_g"]) for i in meal.items), 1)
    meal.confidence = result["confidence"]
    meal.notes = result.get("notes", "")
    meal.status = MealStatus.estimated


def _store(session: Session, key: str, result: dict[str, Any]) -> None:
    hit = _cached(session, key)
    if hit is None:
        session.add(FoodCache(key=key, result=result))
    else:
        hit.result = result
        session.add(hit)


def _from_parse(p: engine.MealParse) -> dict[str, Any]:
    return {"items": [i.as_item() for i in p.items], "confidence": p.confidence, "notes": ""}


def resolve_local(session: Session, meal: Meal) -> bool:
    """Intenta resolver la comida sin IA (caché o BD). True si queda estimada del todo."""
    key = engine.cache_key(meal.text)
    hit = _cached(session, key)
    if hit is not None:
        hit.hits += 1
        session.add(hit)
        _apply(meal, hit.result)
        session.add(meal)
        session.commit()
        return True
    parsed = parse_local(session, meal.text)
    if not parsed.complete:
        return False
    result = _from_parse(parsed)
    _apply(meal, result)
    _store(session, key, result)
    session.add(meal)
    session.commit()
    log.info("food.local", meal_id=meal.id, items=len(parsed.items))
    return True


def resolve_with_ai(session: Session, meal: Meal, client: LLMClient, timeout_s: int) -> None:
    """BD para lo reconocido + LLM para el resto. Nunca lanza."""
    parsed = parse_local(session, meal.text)
    items = [i.as_item() for i in parsed.items]
    confidence = parsed.confidence
    rest = ", ".join(parsed.unmatched) if parsed.items else meal.text
    notes = ""
    try:
        est = agents.estimate_food(
            client,
            session,
            rest,
            timeout_s,
            meal_id=meal.id,
            full_text=meal.text,
            counted=[f"{i.food.name} ({i.quantity})" for i in parsed.items],
        )
    except AgentFailed as exc:
        if not items:
            meal.status = MealStatus.failed
            meal.notes = (
                "IA no disponible: corrígela a mano o reintenta."
                if exc.unavailable
                else "No se pudo estimar: reintenta o corrígela a mano."
            )
            session.add(meal)
            session.commit()
            return
        notes = "Sin estimar: " + rest + ". Corrígela si quieres el total exacto."
        confidence = min(confidence, 0.5)
    else:
        ai_items = [{**i.model_dump(), "source": "ai"} for i in est.items]
        items += ai_items
        ai_conf = min(est.confidence, AI_CONFIDENCE_CAP)
        db_kcal = parsed.kcal
        ai_kcal = est.kcal
        total = db_kcal + ai_kcal
        confidence = (
            round((confidence * db_kcal + ai_conf * ai_kcal) / total, 2) if total else ai_conf
        )
        notes = est.notes
    fresh = session.get(Meal, meal.id)
    if fresh is None or fresh.status == MealStatus.corrected:
        return  # borrada o corregida a mano mientras se estimaba
    result = {"items": items, "confidence": confidence, "notes": notes}
    _apply(fresh, result)
    if not notes.startswith("Sin estimar"):
        _store(session, engine.cache_key(fresh.text), result)
    session.add(fresh)
    session.commit()


def learn_correction(session: Session, meal: Meal) -> Food | None:
    """La corrección pasa a la BD como alimento personal (el texto entero es el alias)."""
    if meal.kcal is None or meal.protein_g is None:
        return None
    key = engine.cache_key(meal.text)
    if not key:
        return None
    name = meal.text.strip()[:120]
    food = session.exec(
        select(Food).where(col(Food.owner_id).is_not(None), Food.name == name)
    ).first()
    if food is None:
        food = Food(
            owner_id=session_uid(session),
            name=name,
            portion="lo que registraste",
            kcal=float(meal.kcal),
            protein_g=float(meal.protein_g),
        )
    food.aliases = [engine.normalize(meal.text)]
    food.kcal, food.protein_g = float(meal.kcal), float(meal.protein_g)
    food.category = "personal"
    food.source = "personal"
    session.add(food)
    cached = _cached(session, key)
    if cached is not None:
        session.delete(cached)
    session.commit()
    session.refresh(food)
    return food


def food_json(f: Food) -> dict[str, Any]:
    return {
        "id": f.id,
        "name": f.name,
        "portion": f.portion,
        "kcal": f.kcal,
        "protein_g": f.protein_g,
        "category": f.category,
        "source": f.source,
        "personal": f.owner_id is not None,
    }


__all__ = [
    "food_json",
    "foods",
    "learn_correction",
    "parse_local",
    "resolve_local",
    "resolve_with_ai",
    "search",
    "sync_seed",
]
