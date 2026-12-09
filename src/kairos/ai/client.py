"""Capa LLM. Toda la IA de la app pasa por `LLMClient`.

Implementaciones:
- `ClaudeCodeCLIClient`: invoca el binario oficial `claude` en modo headless (`claude -p`) con la
  sesión de la suscripción ya iniciada en esta máquina. NUNCA lee, copia ni guarda tokens: solo
  ejecuta el CLI. Elimina del entorno del subproceso las variables que harían que el CLI usase
  una API key en vez de la suscripción.
- `DisabledLLMClient`: IA desactivada (`KAIROS_LLM_ENABLED=false`).

Cambiar de proveedor = escribir otra clase que cumpla `LLMClient` y devolverla en `build_client`.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from typing import Any, Protocol, runtime_checkable

from kairos.infra.log import get_logger
from kairos.infra.settings import Settings

log = get_logger(__name__)

# Variables que harían que `claude -p` no usase la suscripción (precedencia de auth del CLI).
_AUTH_OVERRIDE_VARS = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "CLAUDE_CODE_OAUTH_TOKEN",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
    "CLAUDE_CODE_USE_FOUNDRY",
)


class LLMError(Exception):
    """Error genérico del proveedor (respuesta inválida, error del modelo...)."""


class LLMUnavailable(LLMError):
    """El proveedor no está disponible (desactivado, binario ausente, sin sesión...)."""


class LLMTimeout(LLMError):
    """La llamada superó el timeout."""


@dataclass
class LLMResponse:
    data: dict[str, Any] | None  # JSON estructurado (si el proveedor lo devuelve ya validado)
    text: str  # texto bruto de la respuesta
    duration_ms: int
    meta: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class LLMClient(Protocol):
    name: str

    def status(self) -> tuple[bool, str]:
        """(disponible, detalle legible)."""
        ...

    def complete_json(
        self, *, system: str, prompt: str, schema: dict[str, Any], timeout_s: int
    ) -> LLMResponse:
        """Una llamada sin herramientas que debe devolver JSON conforme a `schema`."""
        ...


class DisabledLLMClient:
    name = "disabled"

    def __init__(self, reason: str = "IA desactivada en .env") -> None:
        self.reason = reason

    def status(self) -> tuple[bool, str]:
        return False, self.reason

    def complete_json(
        self, *, system: str, prompt: str, schema: dict[str, Any], timeout_s: int
    ) -> LLMResponse:
        raise LLMUnavailable(self.reason)


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


def extract_json(text: str) -> dict[str, Any] | None:
    """Intenta sacar un objeto JSON de un texto (con o sin ```json)."""
    candidate = _FENCE.sub("", text.strip())
    start, end = candidate.find("{"), candidate.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        value = json.loads(candidate[start : end + 1])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


class ClaudeCodeCLIClient:
    name = "claude-code-cli"
    _STATUS_TTL_S = 300

    def __init__(self, *, binary: str, model: str, cwd: Path) -> None:
        self.binary = binary
        self.model = model
        self.cwd = cwd
        self._status: tuple[float, tuple[bool, str]] | None = None
        self._lock = Lock()

    # ------------------------------------------------------------------ helpers

    def _resolve(self) -> str | None:
        # shutil.which resuelve también `claude.cmd` / `claude.exe` en Windows (PATHEXT).
        return shutil.which(self.binary)

    @staticmethod
    def _env() -> dict[str, str]:
        return {k: v for k, v in os.environ.items() if k not in _AUTH_OVERRIDE_VARS}

    # ------------------------------------------------------------------ API

    def status(self) -> tuple[bool, str]:
        with self._lock:
            if self._status and time.monotonic() - self._status[0] < self._STATUS_TTL_S:
                return self._status[1]
            exe = self._resolve()
            if exe is None:
                result = (False, f"no se encuentra el binario '{self.binary}'")
            else:
                try:
                    out = subprocess.run(
                        [exe, "--version"],
                        capture_output=True,
                        text=True,
                        timeout=20,
                        env=self._env(),
                        check=False,
                    )
                    ok = out.returncode == 0
                    result = (ok, out.stdout.strip() if ok else "claude --version falló")
                except (OSError, subprocess.TimeoutExpired) as exc:
                    result = (False, f"error ejecutando claude: {type(exc).__name__}")
            self._status = (time.monotonic(), result)
            return result

    def invalidate_status(self) -> None:
        with self._lock:
            self._status = None

    def complete_json(
        self, *, system: str, prompt: str, schema: dict[str, Any], timeout_s: int
    ) -> LLMResponse:
        exe = self._resolve()
        if exe is None:
            raise LLMUnavailable(f"no se encuentra el binario '{self.binary}'")
        self.cwd.mkdir(parents=True, exist_ok=True)
        # El system prompt va en un fichero temporal para no depender del límite de longitud de
        # la línea de comandos (relevante en Windows); el prompt de usuario va por stdin.
        with tempfile.NamedTemporaryFile(
            "w", suffix=".txt", dir=self.cwd, delete=False, encoding="utf-8"
        ) as fh:
            fh.write(system)
            system_file = Path(fh.name)
        cmd = [
            exe,
            "-p",
            "--output-format",
            "json",
            "--model",
            self.model,
            "--system-prompt-file",
            str(system_file),
            "--json-schema",
            json.dumps(schema, separators=(",", ":"), ensure_ascii=False),
            "--tools",
            "",
            "--strict-mcp-config",
            "--setting-sources",
            "",
            "--no-session-persistence",
        ]
        t0 = time.monotonic()
        try:
            proc = subprocess.run(
                cmd,
                input=prompt,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=timeout_s,
                cwd=self.cwd,
                env=self._env(),
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise LLMTimeout(f"claude -p superó {timeout_s}s") from exc
        except OSError as exc:
            self.invalidate_status()
            raise LLMUnavailable(f"no se pudo ejecutar claude: {exc}") from exc
        finally:
            system_file.unlink(missing_ok=True)
        duration = int((time.monotonic() - t0) * 1000)

        try:
            payload = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            self.invalidate_status()
            stderr = proc.stderr.strip().splitlines()[-1:] if proc.stderr else []
            raise LLMError(
                f"salida no JSON de claude (exit {proc.returncode}): {' '.join(stderr)[:300]}"
            ) from exc
        if not isinstance(payload, dict):
            raise LLMError("respuesta de claude inesperada")

        meta = {
            k: payload.get(k)
            for k in ("subtype", "num_turns", "duration_ms", "total_cost_usd", "session_id")
        }
        result_text = str(payload.get("result") or "")
        if payload.get("is_error") or payload.get("subtype") != "success":
            msg = f"{payload.get('subtype')}: {result_text[:300]}"
            if "login" in result_text.lower() or "auth" in result_text.lower():
                self.invalidate_status()
                raise LLMUnavailable(msg)
            raise LLMError(msg)

        data = payload.get("structured_output")
        if not isinstance(data, dict):
            data = extract_json(result_text)
        return LLMResponse(data=data, text=result_text, duration_ms=duration, meta=meta)


_client: LLMClient | None = None
_client_lock = Lock()


def build_client(settings: Settings) -> LLMClient:
    if not settings.llm_enabled:
        return DisabledLLMClient()
    return ClaudeCodeCLIClient(
        binary=settings.claude_bin, model=settings.claude_model, cwd=settings.agent_cwd
    )


def get_client(settings: Settings) -> LLMClient:
    global _client
    with _client_lock:
        if _client is None:
            _client = build_client(settings)
        return _client


def set_client(client: LLMClient | None) -> None:
    """Para tests: inyecta un cliente falso (o None para reconstruir)."""
    global _client
    with _client_lock:
        _client = client
