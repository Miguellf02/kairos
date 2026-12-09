"""Crea una BD DEMO (persona ficticia) con ~6 semanas de datos, para capturas y pruebas.

Uso: uv run python scripts/seed_demo.py <data_dir> [--today YYYY-MM-DD]
Nunca toca la BD real: escribe en <data_dir>/demo.db (se borra si ya existe).
"""

from __future__ import annotations

import argparse
import random
import shutil
from datetime import date, timedelta
from pathlib import Path

from sqlmodel import Session, select

ROOT = Path(__file__).resolve().parents[1]

MEALS = [
    ("Tostada con tomate y aceite, café con leche", 340, 10),
    ("Yogur griego con avena y plátano", 380, 22),
    ("Menú del día: lentejas, pollo a la plancha con ensalada, fruta", 850, 52),
    ("Bocadillo de pavo y queso con un zumo", 560, 32),
    ("Ensalada de garbanzos con atún y huevo", 610, 41),
    ("Salmón al horno con patata y verduras", 690, 44),
    ("Tortilla francesa de 3 huevos con pan", 450, 26),
    ("Batido de proteína con leche", 260, 32),
    ("Pasta boloñesa (plato grande)", 780, 38),
    ("Arroz con pollo y verduras", 650, 45),
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("data_dir", type=Path)
    ap.add_argument("--today", type=date.fromisoformat, default=None)
    args = ap.parse_args()

    import os

    data_dir: Path = args.data_dir.resolve()
    if data_dir == (ROOT / "data").resolve():
        raise SystemExit("No uses data/ para la demo: elige otro directorio.")
    shutil.rmtree(data_dir, ignore_errors=True)
    data_dir.mkdir(parents=True)
    shutil.copy(ROOT / "demo" / "profile.demo.yaml", data_dir / "profile.yaml")
    os.environ["KAIROS_DATA_DIR"] = str(data_dir)
    os.environ["KAIROS_DB_FILE"] = "demo.db"
    os.environ["KAIROS_LLM_ENABLED"] = "false"

    from kairos.api.app import bootstrap
    from kairos.engine.calendar import today_local
    from kairos.infra.db import UID_KEY, get_engine
    from kairos.infra.models import (
        CheckEntry,
        ChecklistItem,
        ChecklistKind,
        Meal,
        MealStatus,
        SessionStatus,
        WeightEntry,
    )
    from kairos.infra.settings import get_settings
    from kairos.services import plan as plan_svc
    from kairos.services import state

    settings = get_settings()
    bootstrap(settings)
    today = args.today or today_local(settings.tz)
    rng = random.Random(7)  # noqa: S311 - datos demo, no cripto
    start = today - timedelta(days=41)
    with Session(get_engine(), info={UID_KEY: 1}) as s:
        plan_svc.ensure_plan(s, start - timedelta(days=start.weekday()), 56)
        manual = s.exec(
            select(ChecklistItem).where(ChecklistItem.kind == ChecklistKind.manual)
        ).all()
        kg = 84.0
        for i in range(42):
            d = start + timedelta(days=i)
            kg += -0.07 + rng.uniform(-0.25, 0.25) * 0.6
            if d.weekday() in (0, 3, 6) or rng.random() < 0.3:
                s.add(WeightEntry(day=d, kg=round(kg + rng.uniform(-0.3, 0.3), 1)))
            if d == today:
                picks = rng.sample(MEALS, 2)
            else:
                picks = rng.sample(MEALS, 3 + (rng.random() < 0.4))
            for text, kcal, prot in picks:
                s.add(
                    Meal(
                        day=d,
                        text=text,
                        kcal=kcal * rng.uniform(0.9, 1.1),
                        protein_g=prot * rng.uniform(0.9, 1.1),
                        confidence=0.8,
                        status=MealStatus.estimated,
                    )
                )
            if d < today:
                for sess in state.sessions_between(s, d, d):
                    if rng.random() < 0.8:
                        plan_svc.log_workout(
                            s,
                            d,
                            f"{sess.title} {sess.duration_min} min"
                            + (f" {sess.distance_km} km" if sess.distance_km else ""),
                        )
                plan_svc.close_day(s, d)
            for item in manual:
                if d < today or rng.random() < 0.5:
                    s.add(CheckEntry(day=d, item_id=item.id or 0, done=rng.random() < 0.75))
        s.commit()
        done = sum(
            1 for x in state.sessions_between(s, start, today) if x.status == SessionStatus.done
        )
    print(f"demo.db creada en {data_dir} ({done} sesiones hechas, hoy={today})")


if __name__ == "__main__":
    main()
