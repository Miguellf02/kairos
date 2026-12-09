"""Configuración: todo sale de variables de entorno / `.env`.

Prefijo `KAIROS_`. Precedencia: argumentos > entorno > `.env` > valores por defecto.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import Field, SecretStr
from pydantic_settings import (
    BaseSettings,
    SettingsConfigDict,
)

from kairos.brand import BRAND

PACKAGE_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = PACKAGE_DIR.parents[1]
ENV_FILE = PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="KAIROS_",
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Servidor
    host: str = "0.0.0.0"  # noqa: S104 - se quiere acceso desde el móvil en la LAN
    port: int = 8000
    base_url: str = "http://localhost:8000"  # URL pública usada en los links de los emails
    timezone: str = "Europe/Madrid"

    # Datos
    data_dir: Path = PROJECT_ROOT / "data"
    db_file: str = "kairos.db"  # p. ej. dev.db para la instancia de desarrollo

    # Auth (un solo usuario)
    password: SecretStr = SecretStr("")
    session_secret: SecretStr = SecretStr("")
    session_days: int = 90
    cookie_secure: bool = False  # True cuando se sirva por HTTPS (Tailscale serve)

    # Email (Gmail SMTP + contraseña de aplicación)
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")
    email_to: str = ""
    email_from_name: str = BRAND.name

    # Scheduler
    scheduler_enabled: bool = True
    morning_time: str = "07:30"
    evening_time: str = "21:30"
    strategist_time: str = "19:00"  # domingos

    # LLM (Claude Code headless con la suscripción)
    llm_enabled: bool = True
    claude_bin: str = "claude"
    claude_model: str = "sonnet"
    llm_timeout_s: int = Field(default=180, ge=10)
    agent_context_days: int = 14

    # Logs
    log_level: str = "INFO"
    log_personal_data: bool = False

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @property
    def db_path(self) -> Path:
        return self.data_dir / self.db_file

    @property
    def db_url(self) -> str:
        return f"sqlite:///{self.db_path.as_posix()}"

    @property
    def profile_path(self) -> Path:
        return self.data_dir / "profile.yaml"

    @property
    def agent_cwd(self) -> Path:
        return self.data_dir / "agent_cwd"

    @property
    def static_dir(self) -> Path:
        return PACKAGE_DIR / "static"

    @property
    def smtp_configured(self) -> bool:
        return bool(self.smtp_user and self.smtp_password.get_secret_value() and self.email_to)


@lru_cache
def get_settings() -> Settings:
    return Settings()
