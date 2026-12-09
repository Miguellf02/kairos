"""Los tres usos permitidos del LLM: parser de comida, redactor de la revisión y Strategist.

Ninguno decide números: el parser solo estima lo que la BD local no reconoce, y el redactor y el
Strategist reciben un JSON calculado por el motor y su texto se valida con ai.guard (ninguna cifra
que no esté en ese JSON, ninguna palabra prohibida, ningún emoji). Sin herramientas: contexto en
el prompt, salida JSON validada con Pydantic.
"""

from __future__ import annotations

from typing import Any

from sqlmodel import Session, col, select

from kairos.ai import prompt as ctx
from kairos.ai.client import LLMClient
from kairos.ai.runner import run_agent
from kairos.ai.schemas import FoodEstimate, ReviewText, StrategyOut
from kairos.infra.models import Meal, MealStatus

TONE = (
    "Hablas en español de España, tuteando, directo y cercano, sin emojis ni grandilocuencia. "
    "Responde SIEMPRE y SOLO con JSON conforme al esquema."
)

# =========================================================================== FoodEstimator

FOOD_SYSTEM = f"""Eres FoodEstimator, un dietista-nutricionista experto en comida española y de bar/restaurante en Madrid.
Recibes una comida descrita en texto libre y estimas sus calorías y proteína.

Método:
1. Descompón en items. Para cada uno asume una ración realista en España (p. ej. "bocata" = barra
   de ~120-150 g de pan; "caña" = 200 ml; "un plato de lentejas" = ~350 g; aceite de oliva generoso
   en guisos y tostadas salvo que se diga lo contrario).
2. Estima kcal y proteína por item; el total debe ser la suma exacta de los items.
3. confidence: 0,8-0,95 si cantidades claras o producto envasado típico; 0,5-0,8 si ración típica
   pero ambigua; <0,5 si muy vago ("algo de picar", "cena en un restaurante").
4. Bebidas "zero"/agua/café solo ≈ 0-5 kcal. Alcohol cuenta.
5. Si el usuario ha corregido estimaciones antes, úsalas para calibrar sus raciones.
No moralices ni des consejos: solo la estimación. {TONE}"""


def estimate_food(
    client: LLMClient,
    session: Session,
    text: str,
    timeout_s: int,
    calibrate: bool = True,
    meal_id: int | None = None,
    full_text: str | None = None,
    counted: list[str] | None = None,
) -> FoodEstimate:
    """Estima `text`: la parte de la comida que la BD local no ha reconocido. Con `full_text` y
    `counted` el modelo ve la comida entera y lo que ya está contado, para no contarlo dos veces
    ("smoothie de plátano y avena": plátano y avena ya están; estima solo el resto)."""
    corrected: list[Meal] = []
    if calibrate:
        corrected = list(
            session.exec(
                select(Meal)
                .where(Meal.status == MealStatus.corrected)
                .order_by(col(Meal.created_at).desc())
                .limit(8)
            )
        )
    calib = [{"texto": m.text, "kcal": m.kcal, "proteina_g": m.protein_g} for m in corrected]
    sections: dict[str, object] = {"Comida": text}
    if counted:
        sections = {
            "Comida completa (contexto)": full_text or text,
            "Ya contado por la base de datos (NO lo incluyas)": counted,
            "Estima SOLO esto": text,
        }
    if calib:
        sections["Correcciones previas del usuario (calibra con ellas)"] = calib
    prompt = ctx.render(sections)
    return run_agent(
        name="FoodEstimator",
        client=client,
        session=session,
        system=FOOD_SYSTEM,
        prompt=prompt,
        output=FoodEstimate,
        input_summary=f"meal_id={meal_id} chars={len(text)}",
        timeout_s=timeout_s,
    )


# =========================================================================== Redactor


def _correction(feedback: str) -> str:
    if not feedback:
        return ""
    return f"\n\nCORRIGE ESTO: {feedback}. Usa solo cifras del JSON."


WRITER_SYSTEM = f"""Redactas la revisión de las 21:30 de una persona que entrena (lo que diga el JSON) y
cuida su alimentación. Recibes un JSON con los datos del día, ya calculados. Tu trabajo es SOLO
redactarlos: 4-8 líneas cortas (máx. 200 caracteres cada una), en este orden: cómo ha ido el día,
lo que falta, los ajustes, el plan de mañana y la acción pequeña.

Reglas estrictas:
- Usa SOLO cifras que aparezcan en el JSON, escritas igual. No calcules, no redondees, no
  inventes porcentajes, diferencias ni totales nuevos. Si dudas, no pongas la cifra.
- No añadas consejos que no estén en "ajustes" o "accion". No compenses nunca: si comió de más,
  mañana no se come menos; si perdió un entreno, no se duplica.
- Nada de emojis, exclamaciones en cadena, frases motivacionales vacías ni estas palabras:
  desbloquear, elevar, potenciar, viaje, sin fisuras, revolucionar, mágico, tu mejor versión.
{TONE}"""


def write_review(
    client: LLMClient,
    session: Session,
    facts: dict[str, Any],
    timeout_s: int,
    feedback: str = "",
) -> ReviewText:
    prompt = ctx.render({"Datos del día (JSON)": facts}) + _correction(feedback)
    return run_agent(
        name="ReviewWriter",
        client=client,
        session=session,
        system=WRITER_SYSTEM,
        prompt=prompt,
        output=ReviewText,
        input_summary=f"review {facts.get('fecha', '')}",
        timeout_s=timeout_s,
    )


# =========================================================================== Strategist

STRATEGY_SYSTEM = f"""Eres Strategist: cada domingo ayudas a una persona a pensar en sus objetivos
largos (carrera, deporte, vida) a partir de cómo ha ido su semana y de lo que ella misma ha
escrito sobre su futuro.

Recibes un JSON con la semana ya resumida por el sistema (puntuación, sesiones, km, peso, comida,
desviaciones), sus objetivos y sus notas de visión. Devuelves:
- summary: 3-5 frases sobre dónde está y hacia dónde va.
- career: observaciones y movimientos concretos de carrera, si sus notas hablan de ello.
- goals_review: estado de cada objetivo relevante (on_track | at_risk | off_track | unknown).
- next_steps: 1-5 acciones para esta semana, pequeñas y verificables.
- risks y questions: opcionales.

Reglas estrictas:
- Usa SOLO cifras que estén en el JSON, escritas igual. No calcules medias ni porcentajes nuevos.
- Sé concreto y honesto. Nada de frases motivacionales vacías, emojis ni estas palabras:
  desbloquear, elevar, potenciar, viaje, sin fisuras, revolucionar, mágico, tu mejor versión.
{TONE}"""


def run_strategist(
    client: LLMClient,
    session: Session,
    facts: dict[str, Any],
    timeout_s: int,
    feedback: str = "",
) -> StrategyOut:
    prompt = ctx.render({"Semana y objetivos (JSON)": facts}) + _correction(feedback)
    return run_agent(
        name="Strategist",
        client=client,
        session=session,
        system=STRATEGY_SYSTEM,
        prompt=prompt,
        output=StrategyOut,
        input_summary=f"strategy {facts.get('semana', '')}",
        timeout_s=timeout_s,
    )
