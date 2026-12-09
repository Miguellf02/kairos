"""Logs estructurados (JSON por línea) con structlog.

Regla: por defecto NO se registran datos personales (texto de comidas, pesos, objetivos, emails).
Usa `personal(value)` para envolver cualquier dato sensible: se redacta salvo que
`KAIROS_LOG_PERSONAL_DATA=true`.
"""

from __future__ import annotations

import logging
import sys
from typing import Any

import structlog

_personal_enabled = False


def setup_logging(level: str = "INFO", personal_data: bool = False) -> None:
    global _personal_enabled
    _personal_enabled = personal_data
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level.upper())
    for noisy in ("httpx", "httpcore", "alembic", "apscheduler", "uvicorn.access"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(ensure_ascii=False),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level.upper())),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
        cache_logger_on_first_use=False,
    )


def personal(value: Any) -> Any:
    """Devuelve el valor solo si el logging de datos personales está activado."""
    return value if _personal_enabled else "[redacted]"


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name)
    return logger
