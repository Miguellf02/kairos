"""Validación de los textos que escribe el LLM. Puro, sin IO.

Principio: todo número que ve el usuario sale del código. El redactor recibe un JSON con los datos
y su texto solo puede contener cifras que estén en ese JSON. Además: nada de palabras prohibidas
(brand.BANNED_PATTERNS) ni emojis.
"""

from __future__ import annotations

import json
import re
import unicodedata
from typing import Any

from kairos.brand import BANNED_PATTERNS

_NUM = re.compile(r"\d+(?:[.,:]\d+)*")
_EMOJI = re.compile("[\U0001f000-\U0001faff\U00002600-\U000027bf\U0001f900-\U0001f9ff✨⭐✅❌]")
# Cifras que se permiten siempre: "1 acción", "0 alcohol".
ALWAYS_OK = frozenset({"0", "1"})


def _plain(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _norm_number(tok: str) -> set[str]:
    """Formas equivalentes de una cifra: '2.150' = '2150'; '1,5' = '1.5'; '07:45' = '7:45'."""
    out = {tok}
    if ":" in tok:
        h, _, m = tok.partition(":")
        out.add(f"{int(h)}:{m}")
        return out
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", tok):  # separador de miles
        out.add(tok.replace(".", ""))
    t = tok.replace(",", ".")
    try:
        v = float(t) if t.count(".") <= 1 else None
    except ValueError:
        v = None
    if v is not None:
        out.add(f"{v:g}")
        out.add(str(int(v)) if v == int(v) else f"{v:g}")
    return out


def numbers(text: str) -> list[str]:
    return _NUM.findall(text)


def allowed_numbers(facts: Any) -> set[str]:
    raw = json.dumps(facts, ensure_ascii=False, default=str)
    out: set[str] = set(ALWAYS_OK)
    for tok in numbers(raw):
        out |= _norm_number(tok)
        for part in re.split(r"[-/]", tok):  # fechas ISO: 2026-12-03 → 2026, 12, 3
            out |= _norm_number(part)
    for tok in re.findall(r"\d+", raw):
        out |= _norm_number(tok)
    return out


def invented_numbers(text: str, allowed: set[str]) -> list[str]:
    return [tok for tok in numbers(text) if not (_norm_number(tok) & allowed)]


def banned_words(text: str) -> list[str]:
    plain = _plain(text)
    return [m.group(0) for p in BANNED_PATTERNS for m in re.finditer(p, plain)]


def emojis(text: str) -> list[str]:
    return _EMOJI.findall(text)


def problems(texts: list[str], facts: Any) -> list[str]:
    """Lista de problemas (vacía = el texto se puede enseñar)."""
    allowed = allowed_numbers(facts)
    out: list[str] = []
    for t in texts:
        out += [f"cifra que no está en los datos: {n}" for n in invented_numbers(t, allowed)]
        out += [f"palabra prohibida: {w}" for w in banned_words(t)]
        out += [f"emoji: {e}" for e in emojis(t)]
    return out


__all__ = ["allowed_numbers", "banned_words", "emojis", "invented_numbers", "problems"]
