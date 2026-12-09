"""Servidor para los tests e2e: BD demo nueva en un directorio temporal, puerto 8110.

Uso (lo lanza Playwright, ver web/playwright.config.ts): uv run python scripts/e2e_server.py
Nunca toca data/: la demo se crea en E2E_DATA_DIR o en un directorio temporal.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PORT = int(os.environ.get("E2E_PORT", "8110"))
PASSWORD = "e2e"  # noqa: S105 - contraseña de la instancia efímera de los tests


def main() -> None:
    data_dir = Path(os.environ.get("E2E_DATA_DIR") or tempfile.mkdtemp(prefix="kairos-e2e-"))
    env = os.environ | {
        "KAIROS_DATA_DIR": str(data_dir),
        "KAIROS_DB_FILE": "demo.db",
        "KAIROS_PASSWORD": PASSWORD,
        "KAIROS_SESSION_SECRET": "e2e-secret-not-for-production",
        "KAIROS_LLM_ENABLED": "false",
        "KAIROS_SCHEDULER_ENABLED": "false",
        "KAIROS_PORT": str(PORT),
        "KAIROS_COOKIE_SECURE": "false",
    }
    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "seed_demo.py"), str(data_dir)],
        check=True,
        env=env,
        cwd=ROOT,
    )
    os.environ.update(env)
    import uvicorn

    from kairos.api.app import create_app

    uvicorn.run(create_app(start_scheduler=False), host="127.0.0.1", port=PORT, log_level="warning")


if __name__ == "__main__":
    main()
