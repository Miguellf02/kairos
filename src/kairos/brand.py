"""Marca en un solo sitio. Cambiar de marca = cambiar este archivo (+ web/src/brand.ts y el logo).

"Kairos" es un nombre en clave: lo usan otras apps de fitness/hábitos, así que si esto se publica
cambiará. Nada del resto del código debe escribir el nombre a mano.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Brand:
    name: str
    slug: str
    tagline: str
    description: str
    accent: str  # color de acento (hex), igual que en web/src/brand.ts
    background: str


BRAND = Brand(
    name="Kairos",
    slug="kairos",
    tagline="Hoy toca.",
    description="Objetivos, entreno y nutrición: lo que toca hoy para llegar a lo que quieres.",
    accent="#E8A33D",
    background="#0A0A0A",
)

# Anti AI-slop: palabras y giros que no aparecen nunca en la UI, los emails ni los textos de IA
# (se comprueba en tests y en ai/guard.py). Patrones sin tildes, sobre texto normalizado.
BANNED_PATTERNS: tuple[str, ...] = (
    r"\bdesbloque\w*",
    r"\belev(a|as|an|ar|amos|ate)\b",
    r"\bpotenci(a|as|an|ar|amos)\b",
    r"\bviajes?\b",
    r"\bsin fisuras\b",
    r"\brevoluciona\w*",
    r"\bmagic[oa]s?\b",
    r"\bimpulsad[oa]s? por (la )?ia\b",
    r"\btu mejor version\b",
)
