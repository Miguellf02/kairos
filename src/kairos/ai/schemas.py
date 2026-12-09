"""Salidas de los agentes, validadas con Pydantic v2."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

# --------------------------------------------------------------------------- FoodEstimator


class FoodItem(BaseModel):
    name: str = Field(max_length=120)
    quantity: str = Field(
        default="", max_length=80, description="Ración estimada, p. ej. '1 bocadillo (~200 g)'"
    )
    kcal: float = Field(ge=0, le=4000)
    protein_g: float = Field(ge=0, le=300)


class FoodEstimate(BaseModel):
    items: list[FoodItem] = Field(min_length=1, max_length=20)
    kcal: float = Field(ge=0, le=6000, description="Total de kcal (= suma de items)")
    protein_g: float = Field(ge=0, le=400, description="Total de proteína en g (= suma de items)")
    confidence: float = Field(ge=0, le=1, description="0-1: lo seguro que estás de la estimación")
    notes: str = Field(
        default="", max_length=300, description="Supuestos clave (raciones, salsas...)"
    )

    @model_validator(mode="after")
    def _totals_match_items(self) -> FoodEstimate:
        kcal_sum = sum(i.kcal for i in self.items)
        prot_sum = sum(i.protein_g for i in self.items)
        if abs(kcal_sum - self.kcal) > max(30.0, 0.1 * kcal_sum):
            raise ValueError(
                f"kcal total ({self.kcal}) no cuadra con la suma de items ({kcal_sum})"
            )
        if abs(prot_sum - self.protein_g) > max(5.0, 0.1 * prot_sum):
            raise ValueError(
                f"protein_g total ({self.protein_g}) no cuadra con la suma de items ({prot_sum})"
            )
        return self


# --------------------------------------------------------------------------- Redactor


class ReviewText(BaseModel):
    lines: list[str] = Field(
        min_length=4, max_length=8, description="4-8 líneas cortas, en orden, sin cifras nuevas"
    )

    @model_validator(mode="after")
    def _short_lines(self) -> ReviewText:
        if any(len(x) > 220 or not x.strip() for x in self.lines):
            raise ValueError("cada línea: entre 1 y 220 caracteres")
        return self


# --------------------------------------------------------------------------- Strategist


class GoalReview(BaseModel):
    goal: str = Field(max_length=160)
    status: Literal["on_track", "at_risk", "off_track", "unknown"]
    comment: str = Field(max_length=400)


class StrategyOut(BaseModel):
    summary: str = Field(max_length=800)
    career: list[str] = Field(max_length=6, description="Observaciones y movimientos de carrera")
    goals_review: list[GoalReview] = Field(max_length=12)
    next_steps: list[str] = Field(
        min_length=1, max_length=5, description="Acciones concretas para la semana"
    )
    risks: list[str] = Field(default_factory=list, max_length=5)
    questions: list[str] = Field(
        default_factory=list, max_length=3, description="Preguntas para que el usuario reflexione"
    )


__all__ = [
    "FoodEstimate",
    "FoodItem",
    "GoalReview",
    "ReviewText",
    "StrategyOut",
]
