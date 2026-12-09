"""CLI de Kairos.

uv run kairos                          arranca todo (API + frontend + scheduler)
uv run kairos email morning|evening    envía ese email ahora (--preview f.html para no enviar)
uv run kairos review [--date D]        ejecuta la revisión del día (sin email)
uv run kairos plan [--days N]          regenera el plan desde hoy (motor)
uv run kairos strategist               revisión estratégica semanal ahora
uv run kairos eval all                 evals de comida y del redactor (usan Claude)
uv run kairos backup [--dest D]        copia consistente de la BD (API de backup de SQLite)
uv run kairos restore FICHERO          restaura una copia (con la app parada)
uv run kairos invite                   crea un enlace de invitación (7 días, un solo uso)
uv run kairos users                    lista las cuentas

Los comandos de datos van sobre la cuenta 1; `--user NOMBRE` para otra.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from kairos.brand import BRAND
from kairos.infra.settings import get_settings


def _bootstrap() -> None:
    from kairos.api.app import bootstrap
    from kairos.infra.log import setup_logging

    settings = get_settings()
    setup_logging(settings.log_level, settings.log_personal_data)
    bootstrap(settings)


def _uid(args: argparse.Namespace) -> int:
    from kairos.infra.db import session_scope
    from kairos.infra.models import DEFAULT_USER_ID
    from kairos.services import accounts

    name = getattr(args, "user", None)
    if not name:
        return DEFAULT_USER_ID
    with session_scope(uid=None) as s:
        user = accounts.by_username(s, name)
        if user is None or user.id is None:
            raise SystemExit(f"No existe la cuenta {name!r}")
        return user.id


def _day(value: str | None) -> date:
    from kairos.engine.calendar import today_local

    return date.fromisoformat(value) if value else today_local(get_settings().tz)


def cmd_serve(_: argparse.Namespace) -> int:
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "kairos.api.app:create_app",
        factory=True,
        host=settings.host,
        port=settings.port,
        log_level="warning",
        access_log=False,
    )
    return 0


def cmd_email(args: argparse.Namespace) -> int:
    _bootstrap()
    from kairos.infra.db import session_scope
    from kairos.services.emails import jobs

    day = _day(args.date)
    with session_scope(uid=_uid(args)) as session:
        if args.preview:
            email = (
                jobs.build_morning(session, day)
                if args.kind == "morning"
                else jobs.build_evening(session, day, use_ai=not args.no_ai)
            )
            out = Path(args.preview)
            out.write_text(email.preview_html(), encoding="utf-8")
            out.with_suffix(".txt").write_text(email.text, encoding="utf-8")
            print(f"Asunto: {email.subject}\nPreview: {out} (+ .txt)")
            return 0
        fn = jobs.send_morning if args.kind == "morning" else jobs.send_evening
        print(json.dumps(fn(session, day, force=True), ensure_ascii=False))
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    _bootstrap()
    from kairos.infra.db import session_scope
    from kairos.services import ai

    with session_scope(uid=_uid(args)) as session:
        review = ai.run_daily_review(session, _day(args.date), use_ai=not args.no_ai)
        print(json.dumps(review.content, ensure_ascii=False, indent=2))
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    _bootstrap()
    from kairos.infra.db import session_scope
    from kairos.services import plan as plan_svc

    with session_scope(uid=_uid(args)) as session:
        print(
            json.dumps(
                plan_svc.regenerate_plan(session, _day(None), args.days),
                ensure_ascii=False,
                indent=2,
            )
        )
    return 0


def cmd_strategist(args: argparse.Namespace) -> int:
    _bootstrap()
    from kairos.infra.db import session_scope
    from kairos.services import ai

    with session_scope(uid=_uid(args)) as session:
        print(
            json.dumps(ai.run_strategy(session, _day(None)).content, ensure_ascii=False, indent=2)
        )
    return 0


def cmd_invite(_: argparse.Namespace) -> int:
    _bootstrap()
    from kairos.infra.db import session_scope
    from kairos.infra.models import DEFAULT_USER_ID
    from kairos.services import accounts

    with session_scope(uid=None) as s:
        token, invite = accounts.create_invite(s, DEFAULT_USER_ID)
    base = get_settings().base_url.rstrip("/")
    print(f"{base}/invitacion/{token}")
    print(f"Caduca: {invite.expires_at:%Y-%m-%d %H:%M} UTC (un solo uso)")
    return 0


def cmd_users(_: argparse.Namespace) -> int:
    _bootstrap()
    from kairos.infra.db import session_scope
    from kairos.services import accounts

    with session_scope(uid=None) as s:
        for u in accounts.users(s):
            admin = " (admin)" if u.is_admin else ""
            print(f"{u.id}	{u.username}{admin}	{u.created_at:%Y-%m-%d}")
    return 0


def cmd_eval(args: argparse.Namespace) -> int:
    _bootstrap()
    from kairos.ai.evals.food import run_food_eval
    from kairos.ai.evals.writer import run_writer_eval

    ok = True
    if args.target in ("food", "all"):
        ok &= run_food_eval(verbose=args.verbose)
        print()
    if args.target in ("writer", "all"):
        ok &= run_writer_eval(verbose=args.verbose)
    return 0 if ok else 1


def _server_running(port: int) -> bool:
    import urllib.request

    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2):
            return True
    except OSError:
        return False


def cmd_backup(args: argparse.Namespace) -> int:
    from kairos.infra.backup import BackupError, backup

    settings = get_settings()
    dest_dir = Path(args.dest) if args.dest else settings.data_dir / "backups"
    try:
        out = backup(settings.db_path, dest_dir, keep=args.keep)
    except BackupError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    print(f"Copia verificada: {out} ({out.stat().st_size // 1024} KB)")
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    from kairos.infra.backup import BackupError, restore

    settings = get_settings()
    if _server_running(settings.port) and not args.force:
        print(
            f"La app responde en el puerto {settings.port}: párala antes de restaurar "
            "(o --force si sabes lo que haces).",
            file=sys.stderr,
        )
        return 2
    try:
        previous = restore(Path(args.file), settings.db_path)
    except BackupError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    print(f"Restaurada {settings.db_path} desde {args.file}.")
    print(f"La BD anterior queda en {previous}.")
    return 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="kairos", description=f"{BRAND.name}: {BRAND.tagline}")
    parser.add_argument("--user", help="Cuenta sobre la que actúan los comandos de datos")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("serve", help="Arranca la app (por defecto)").set_defaults(fn=cmd_serve)

    p = sub.add_parser("email", help="Envía un email ahora")
    p.add_argument("kind", choices=["morning", "evening"])
    p.add_argument("--date", help="YYYY-MM-DD (por defecto hoy)")
    p.add_argument("--preview", metavar="FILE.html", help="No envía: guarda el HTML y el texto")
    p.add_argument("--no-ai", action="store_true", help="Revisión sin IA (solo con --preview)")
    p.set_defaults(fn=cmd_email)

    p = sub.add_parser("review", help="Ejecuta la revisión del día (sin email)")
    p.add_argument("--date")
    p.add_argument("--no-ai", action="store_true")
    p.set_defaults(fn=cmd_review)

    p = sub.add_parser("plan", help="Regenera el plan desde hoy")
    p.add_argument("--days", type=int, default=7)
    p.add_argument("--no-ai", action="store_true")
    p.set_defaults(fn=cmd_plan)

    sub.add_parser("strategist", help="Revisión estratégica ahora").set_defaults(fn=cmd_strategist)

    p = sub.add_parser("eval", help="Evals (usan Claude si está disponible)")
    p.add_argument("target", choices=["food", "writer", "all"])
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(fn=cmd_eval)

    sub.add_parser("invite", help="Crea un enlace de invitación").set_defaults(fn=cmd_invite)
    sub.add_parser("users", help="Lista las cuentas").set_defaults(fn=cmd_users)

    p = sub.add_parser("backup", help="Copia consistente de la BD")
    p.add_argument("--dest", help="Directorio (por defecto data/backups)")
    p.add_argument("--keep", type=int, default=14, help="Copias que se conservan (14)")
    p.set_defaults(fn=cmd_backup)

    p = sub.add_parser("restore", help="Restaura una copia (con la app parada)")
    p.add_argument("file")
    p.add_argument("--force", action="store_true", help="Aunque la app esté en marcha")
    p.set_defaults(fn=cmd_restore)

    args = parser.parse_args(argv)
    fn = getattr(args, "fn", cmd_serve)
    sys.exit(fn(args))
