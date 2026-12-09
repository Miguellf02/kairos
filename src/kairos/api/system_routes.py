"""Servidor: estado del auto-despliegue y avisos al supervisor.

La app no se reinicia ni se actualiza a sí misma: solo deja un fichero que el supervisor recoge
en menos de 5 s. Sin supervisor (p. ej. `uv run kairos` a mano) los avisos no hacen nada.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends

from kairos.api.auth import require_admin
from kairos.infra.settings import Settings, get_settings

router = APIRouter(prefix="/api/system", dependencies=[Depends(require_admin)], tags=["sistema"])


@router.get("/deploy")
def deploy_status(settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    path = settings.data_dir / "deploy.json"
    try:
        status: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        status = {"status": "unknown"}
    status["autodeploy"] = status.get("status") not in ("unknown", None)
    return status


@router.post("/update")
def request_update(settings: Settings = Depends(get_settings)) -> dict[str, bool]:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    (settings.data_dir / "deploy.request").touch()
    return {"ok": True}


@router.post("/restart")
def request_restart(settings: Settings = Depends(get_settings)) -> dict[str, bool]:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    (settings.data_dir / "restart.request").touch()
    return {"ok": True}
