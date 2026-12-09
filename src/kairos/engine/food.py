"""Emparejado de texto libre de comida contra la BD local de alimentos. Puro, sin IO.

Pipeline (determinista primero):
1. `normalize`: minúsculas, sin tildes ni signos, plurales simples fuera (tokens con raíz).
2. `parse`: busca alias de la BD en el texto, del más largo al más corto, sin solaparse
   ("café con leche" gana a "café" y a "leche"). Lee la cantidad justo antes de cada alias
   ("media", "2", "200 g", "2 cucharadas de"). "sin X" no cuenta X.
3. Lo que queda sin emparejar se intenta con coincidencia aproximada (erratas); si aun así no
   empareja, se devuelve en `unmatched` para que lo estime el LLM.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher

NUMBER_WORDS = {
    "un": 1.0,
    "una": 1.0,
    "uno": 1.0,
    "unos": 1.0,
    "unas": 1.0,
    "dos": 2.0,
    "tres": 3.0,
    "cuatro": 4.0,
    "cinco": 5.0,
    "seis": 6.0,
    "siete": 7.0,
    "ocho": 8.0,
    "nueve": 9.0,
    "diez": 10.0,
    "media": 0.5,
    "medio": 0.5,
    "par": 2.0,
    "doble": 2.0,
}
GRAM_UNITS = {"g", "gr", "grs", "gramo", "gramos", "ml"}
# Palabras de recipiente/medida que no cambian el alimento: "2 platos de lentejas".
CONTAINERS = {
    "plato", "racion", "vaso", "taza", "bol", "cuenco", "trozo", "porcion", "pieza", "unidad",
    "cucharada", "cucharadita", "cazo", "lata", "bolsa", "tarrina", "loncha", "rebanada",
    "punado", "copa", "botella", "filete", "tazon", "cacito", "scoop", "chorro",
}  # fmt: skip
CONNECTORS = {"y", "con", "mas", "luego", "tambien", "e", "+", ","}
STOPWORDS = {
    "hoy", "he", "has", "ha", "comido", "desayunado", "cenado", "almorzado", "merendado",
    "tomado", "bebido", "tome", "comi", "cene", "desayune", "para", "de", "del", "el", "la",
    "los", "las", "al", "en", "mi", "por", "poco", "algo", "comer", "cenar", "desayuno",
    "comida", "cena", "merienda", "almuerzo", "postre", "me", "a", "lo", "que", "completa",
    "completo", "entera", "entero", "grande", "pequena", "pequeno", "mediana", "mediano",
    "casera", "casero", "despues", "antes", "primero", "segundo", "tambien", "otra", "otro",
    "aprox", "aproximadamente", "unos", "unas", "como", "mas", "o", "x", "natural", "normal",
    "solo", "sola", "caliente", "frio", "fria", "templado", "bien", "rico", "rica", "racion",
}  # fmt: skip
FUZZY_MIN = 0.86
MENU = "menu"  # categoría de los alimentos genéricos tipo "menú del día"


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def stem(tok: str) -> str:
    """Plural simple fuera: 'tostadas' → 'tostada', 'huevos' → 'huevo'."""
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def normalize(text: str) -> str:
    t = strip_accents(text.lower())
    t = re.sub(r"\([^)]*\)", " ", t)  # lo que va entre paréntesis aclara, no suma
    t = re.sub(r"(\d),(\d)", r"\1.\2", t)  # 1,5 → 1.5
    t = re.sub(r"(\d)\s*(g|gr|grs|ml)\b", r"\1 \2", t)  # 200g → 200 g
    t = re.sub(r"[^a-z0-9.+,\s]", " ", t)
    t = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", t)  # puntos que no son decimales
    t = re.sub(r"\s*,\s*", " , ", t)
    t = re.sub(r"\s*\+\s*", " + ", t)
    return re.sub(r"\s+", " ", t).strip()


def tokens(text: str) -> list[str]:
    return [stem(x) for x in normalize(text).split()]


def cache_key(text: str) -> str:
    return " ".join(tokens(text))


@dataclass(frozen=True)
class FoodRef:
    id: int
    name: str
    aliases: tuple[str, ...]
    portion: str
    portion_g: float | None
    kcal: float
    protein_g: float
    category: str
    source: str  # estimate | bedca | usda | personal

    @property
    def personal(self) -> bool:
        return self.source == "personal"

    @property
    def portion_count(self) -> tuple[float, str] | None:
        """(n, unidad) si la ración se cuenta en unidades: '8 piezas' → (8, 'pieza')."""
        toks = tokens(self.portion)
        if len(toks) >= 2:
            n = _number(toks[0])
            if n is not None and n > 1:
                return n, toks[1]
        return None


@dataclass(frozen=True)
class ParsedItem:
    food: FoodRef
    factor: float  # raciones de la BD (0,5 = media)
    matched: str  # texto emparejado
    fuzzy: bool = False

    @property
    def kcal(self) -> float:
        return round(self.food.kcal * self.factor)

    @property
    def protein_g(self) -> float:
        return round(self.food.protein_g * self.factor, 1)

    @property
    def quantity(self) -> str:
        if self.factor == 1:
            return self.food.portion
        f = f"{self.factor:g}".replace(".", ",")
        return f"{f} × {self.food.portion}"

    def as_item(self) -> dict[str, object]:
        return {
            "name": self.food.name,
            "quantity": self.quantity,
            "kcal": self.kcal,
            "protein_g": self.protein_g,
            "source": "personal" if self.food.personal else "db",
            "food_id": self.food.id,
            "category": self.food.category,
        }


@dataclass
class MealParse:
    items: list[ParsedItem] = field(default_factory=list)
    unmatched: list[str] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return bool(self.items) and not self.unmatched

    @property
    def kcal(self) -> float:
        return sum(i.kcal for i in self.items)

    @property
    def protein_g(self) -> float:
        return round(sum(i.protein_g for i in self.items), 1)

    @property
    def confidence(self) -> float:
        """Media ponderada por kcal: alimento personal 0,95; BD 0,8; aproximado 0,65."""
        if not self.items:
            return 0.0
        total = sum(max(i.kcal, 1) for i in self.items)

        def conf(i: ParsedItem) -> float:
            return 0.95 if i.food.personal else (0.65 if i.fuzzy else 0.8)

        return round(sum(conf(i) * max(i.kcal, 1) for i in self.items) / total, 2)


@dataclass(frozen=True)
class _Alias:
    toks: tuple[str, ...]
    food: FoodRef


def build_index(foods: list[FoodRef]) -> list[_Alias]:
    """Alias tokenizados, más largos primero; a igual longitud, los personales primero."""
    out: list[_Alias] = []
    for f in foods:
        for a in {f.name, *f.aliases}:
            toks = tuple(tokens(a))
            if toks:
                out.append(_Alias(toks, f))
    return sorted(out, key=lambda a: (-len(a.toks), not a.food.personal, a.food.id))


def _number(tok: str) -> float | None:
    if tok in NUMBER_WORDS:
        return NUMBER_WORDS[tok]
    try:
        v = float(tok)
    except ValueError:
        return None
    return v if 0 < v < 5000 else None


@dataclass(frozen=True)
class _Qty:
    value: float
    start: int  # índice donde empieza la cantidad
    grams: bool = False
    explicit: bool = False  # número dicho ("2", "dos"), no "un" / "unas"
    units: tuple[str, ...] = ()  # recipientes / unidades nombrados ("pieza", "plato")


VAGUE = {"un", "una", "uno", "unos", "unas"}


def _quantity_before(toks: list[str], used: list[bool], start: int) -> _Qty:
    """Cantidad leída hacia atrás desde `start`. Los recipientes ("plato de", "vaso de") se
    consumen aunque no haya número."""
    i = start - 1
    first = start
    units: list[str] = []
    if i >= 0 and toks[i] == "de" and not used[i]:
        i -= 1
    while i >= 0 and toks[i] in CONTAINERS and not used[i]:
        units.append(toks[i])
        first = i
        i -= 1
        if i >= 0 and toks[i] == "de" and not used[i]:
            i -= 1
    if i >= 0 and toks[i] in GRAM_UNITS and i - 1 >= 0 and not used[i - 1]:
        n = _number(toks[i - 1])
        if n is not None:
            return _Qty(n, i - 1, grams=True, explicit=True)
    if i >= 0 and not used[i]:
        n = _number(toks[i])
        if n is not None:
            j = i - 1 if (i >= 1 and toks[i] == "par" and toks[i - 1] in ("un", "una")) else i
            return _Qty(n, j, explicit=toks[i] not in VAGUE, units=tuple(units))
    return _Qty(1.0, first, units=tuple(units))


def _factor(q: _Qty, food: FoodRef, alias: tuple[str, ...]) -> float:
    """Raciones de la BD. '8 piezas de sushi' con ración '8 piezas' = 1 ración, no 8."""
    if q.grams:
        # Sin gramos de referencia no se pueden convertir: cuenta como una ración, no como
        # "200 raciones" por "200 g".
        return q.value / food.portion_g if food.portion_g else 1.0
    pc = food.portion_count
    if q.explicit and pc is not None and (pc[1] in q.units or pc[1] in alias):
        return q.value / pc[0]
    return q.value


def _segments(toks: list[str], used: list[bool]) -> list[list[str]]:
    """Trozos de texto sin emparejar, cortados por conectores y por lo ya emparejado."""
    out: list[list[str]] = []
    cur: list[str] = []
    for t, u in zip(toks, used, strict=True):
        if u or t in CONNECTORS:
            if cur:
                out.append(cur)
            cur = []
            continue
        cur.append(t)
    if cur:
        out.append(cur)
    cleaned = [[t for t in seg if t not in STOPWORDS and _number(t) is None] for seg in out]
    return [seg for seg in cleaned if any(len(t) > 2 for t in seg)]


def _fuzzy(seg: list[str], index: list[_Alias]) -> _Alias | None:
    text = " ".join(t for t in seg if t not in CONTAINERS)
    best: tuple[float, _Alias | None] = (0.0, None)
    for a in index:
        r = SequenceMatcher(None, text, " ".join(a.toks)).ratio()
        if r > best[0]:
            best = (r, a)
    return best[1] if best[0] >= FUZZY_MIN else None


def parse(text: str, index: list[_Alias]) -> MealParse:
    toks = tokens(text)
    used = [False] * len(toks)
    found: list[tuple[int, ParsedItem]] = []
    for a in index:
        n = len(a.toks)
        i = 0
        while i + n <= len(toks):
            if tuple(toks[i : i + n]) == a.toks and not any(used[i : i + n]):
                negated = i > 0 and toks[i - 1] == "sin"
                if negated:
                    for k in range(i - 1, i + n):
                        used[k] = True
                    i += n
                    continue
                q = _quantity_before(toks, used, i)
                for k in range(q.start, i + n):
                    used[k] = True
                factor = round(_factor(q, a.food, a.toks), 2)
                found.append((i, ParsedItem(a.food, factor, " ".join(a.toks))))
                i += n
            else:
                i += 1
    result = MealParse()
    for seg in _segments(toks, used):
        hit = _fuzzy(seg, index)
        if hit is None:
            result.unmatched.append(" ".join(seg))
        else:
            result.items.append(ParsedItem(hit.food, 1.0, " ".join(seg), fuzzy=True))
    result.items = [p for _, p in sorted(found, key=lambda x: x[0])] + result.items
    # "Menú del día: A, B y C" → cuentan los platos; el menú genérico solo si no se dice cuáles.
    if any(i.food.category != MENU for i in result.items):
        result.items = [i for i in result.items if i.food.category != MENU]
    return result


__all__ = [
    "FoodRef",
    "MealParse",
    "ParsedItem",
    "build_index",
    "cache_key",
    "normalize",
    "parse",
    "tokens",
]
