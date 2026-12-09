"""Envío por SMTP (Gmail con contraseña de aplicación)."""

from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from kairos.domain.email import RenderedEmail
from kairos.infra.log import get_logger
from kairos.infra.settings import Settings

log = get_logger(__name__)


class EmailNotConfigured(RuntimeError):
    pass


def build_message(settings: Settings, email: RenderedEmail, to: str) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = email.subject
    msg["From"] = formataddr((settings.email_from_name, settings.smtp_user))
    msg["To"] = to
    msg["Message-ID"] = make_msgid(domain="kairos.local")
    msg.set_content(email.text)
    msg.add_alternative(email.html, subtype="html")
    html_part = next(p for p in msg.iter_parts() if p.get_content_type() == "text/html")
    for cid, path in email.images.items():
        html_part.add_related(path.read_bytes(), "image", "png", cid=f"<{cid}>", filename=path.name)
    return msg


def send(settings: Settings, email: RenderedEmail, to: str) -> None:
    if not (settings.smtp_user and settings.smtp_password.get_secret_value()):
        raise EmailNotConfigured("SMTP sin configurar: define KAIROS_SMTP_USER/PASSWORD en .env")
    if not to:
        raise EmailNotConfigured("Sin dirección: añade tu email en Ajustes")
    msg = build_message(settings, email, to)
    context = ssl.create_default_context()
    password = settings.smtp_password.get_secret_value()
    if settings.smtp_port == 465:
        with smtplib.SMTP_SSL(
            settings.smtp_host, settings.smtp_port, context=context, timeout=30
        ) as s:
            s.login(settings.smtp_user, password)
            s.send_message(msg)
    else:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=30) as s:
            s.starttls(context=context)
            s.login(settings.smtp_user, password)
            s.send_message(msg)
    log.info("email.sent", kind_subject_len=len(email.subject))
