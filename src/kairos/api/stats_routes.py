"""Página Stats: KPIs y series agregadas."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlmodel import Session

from kairos.api.auth import get_session, require_auth
from kairos.api.routes import get_today
from kairos.services.stats import build_stats

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)], tags=["stats"])


@router.get("/stats")
def get_stats(
    days: int = Query(default=90, ge=7, le=730),
    db: Session = Depends(get_session),
    today: date = Depends(get_today),
) -> dict[str, Any]:
    return build_stats(db, today, days)
