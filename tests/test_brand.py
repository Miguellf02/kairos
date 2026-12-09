"""La marca vive en una constante (brand.py + web/src/brand.ts) y no hay AI-slop en los textos."""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

from kairos.ai import guard
from kairos.brand import BRAND

ROOT = Path(__file__).resolve().parents[1]
BRAND_TS = ROOT / "web" / "src" / "brand.ts"


def test_brand_ts_matches_brand_py() -> None:
    ts = BRAND_TS.read_text(encoding="utf-8")
    for field in ("name", "slug", "tagline", "description", "accent", "background"):
        m = re.search(rf"{field}: '([^']*)'", ts)
        assert m, field
        assert m.group(1) == getattr(BRAND, field), field


def _texts() -> list[Path]:
    web = sorted((ROOT / "web" / "src").rglob("*.ts*"))
    tpl = sorted((ROOT / "src" / "kairos" / "services" / "emails" / "templates").rglob("*"))
    data = [ROOT / "src" / "kairos" / "data" / "foods_es.csv"]
    return [p for p in [*web, *tpl, *data] if p.is_file()]


@pytest.mark.parametrize("path", _texts(), ids=lambda p: p.name)
def test_no_banned_words_or_emojis(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert guard.banned_words(text) == [], path
    assert guard.emojis(text) == [], path


def _py_strings(path: Path) -> list[str]:
    """Literales de texto de un módulo Python, sin docstrings."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = {
        id(n.body[0].value)
        for n in ast.walk(tree)
        if isinstance(n, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef)
        and n.body
        and isinstance(n.body[0], ast.Expr)
        and isinstance(n.body[0].value, ast.Constant)
    }
    return [
        n.value
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs
    ]


def _tsx_code(path: Path) -> str:
    lines = path.read_text(encoding="utf-8").splitlines()
    return "\n".join(x for x in lines if not x.strip().startswith(("//", "*", "/*")))


def test_name_is_not_hardcoded_outside_brand() -> None:
    name = re.compile(rf"\b{BRAND.name}\b")
    py = [
        p
        for p in (ROOT / "src" / "kairos").rglob("*.py")
        if p.name != "brand.py"
        and "migrations" not in p.parts
        and any(name.search(s) for s in _py_strings(p))
    ]
    tsx = [p for p in (ROOT / "web" / "src").rglob("*.tsx") if name.search(_tsx_code(p))]
    assert [str(p.relative_to(ROOT)) for p in [*py, *tsx]] == []
