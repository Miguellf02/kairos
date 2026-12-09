"""`uv run kairos eval writer`: el redactor de la revisión no inventa cifras ni usa palabras
prohibidas. Casos en writer_cases.yaml (datos del día como los calcula el motor)."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import yaml

from kairos.ai import guard
from kairos.ai.agents import write_review
from kairos.ai.runner import AgentFailed
from kairos.infra.db import session_scope
from kairos.infra.models import DEFAULT_USER_ID
from kairos.infra.settings import get_settings
from kairos.services.ai import ai_available, client
from kairos.services.review import template_lines

CASES = Path(__file__).with_name("writer_cases.yaml")


def load_cases() -> list[dict[str, Any]]:
    data: list[dict[str, Any]] = yaml.safe_load(CASES.read_text(encoding="utf-8"))
    return data


def run_writer_eval(verbose: bool = False) -> bool:
    cases = load_cases()
    # Las plantillas tienen que pasar siempre (son el fallback).
    template_issues = [
        (c["name"], guard.problems(template_lines(c["facts"]), c["facts"])) for c in cases
    ]
    bad_templates = [(n, i) for n, i in template_issues if i]
    for n, i in bad_templates:
        print(f"[MAL] plantilla {n}: {i}")
    ok, detail = ai_available()
    if not ok:
        print(f"IA no disponible ({detail}): solo se comprueban las plantillas.")
        return not bad_templates
    print(f"Redactor · {len(cases)} casos · modelo {get_settings().claude_model}\n")
    clean = 0
    t0 = time.monotonic()
    for c in cases:
        with session_scope(uid=DEFAULT_USER_ID) as session:
            try:
                out = write_review(client(), session, c["facts"], get_settings().llm_timeout_s)
            except AgentFailed as exc:
                print(f"[ERR] {c['name']}: {str(exc)[:80]}")
                continue
        issues = guard.problems(out.lines, c["facts"])
        clean += not issues
        print(f"[{'OK ' if not issues else 'MAL'}] {c['name']:<24} {'; '.join(issues)[:90]}")
        if verbose:
            for line in out.lines:
                print("      ", line)
    print(
        f"\nSin cifras inventadas ni palabras prohibidas al primer intento: {clean}/{len(cases)} "
        f"· {time.monotonic() - t0:.0f} s (en producción, lo que no pasa se reintenta una vez y "
        "si no, se usa la plantilla)"
    )
    return not bad_templates and clean >= len(cases) - 1
