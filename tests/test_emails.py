from datetime import date

import pytest
from sqlmodel import Session

from kairos.ai import guard
from kairos.infra.email import sender
from kairos.infra.settings import get_settings
from kairos.services import ai
from kairos.services import plan as plan_svc
from kairos.services.emails import jobs
from kairos.services.emails.render import render_evening, render_morning
from tests.fakes import FakeLLMClient

THU = date(2026, 12, 3)


def test_morning_email_contents(session: Session) -> None:
    plan_svc.ensure_plan(session, date(2026, 11, 30), 14)
    email = render_morning(session, THU, "http://kairos.local")
    assert email.subject.startswith("Hoy toca: Rodaje suave")
    for needle in ("07:00", "kcal", "Creatina", "Estudio cert", "http://kairos.local/"):
        assert needle in email.text
    assert "<html" in email.html and "#0a0a0a" in email.html


def test_evening_email_links_to_check_page(session: Session, fake_llm: FakeLLMClient) -> None:
    fake_llm.available = False
    review = ai.run_daily_review(session, THU)
    email = render_evening(session, review, "http://kairos.local")
    assert "http://kairos.local/dia/2026-12-03" in email.html
    assert "MAÑANA" in email.text and "sin IA" in email.html
    assert email.subject.startswith("Revisión del día: ") and "/100" in email.subject


def test_email_images_are_inline(session: Session, fake_llm: FakeLLMClient) -> None:
    plan_svc.ensure_plan(session, date(2026, 11, 30), 14)
    email = render_morning(session, THU, "http://x")
    assert set(email.images) == {"logo@kairos", "header@kairos"}
    for cid, path in email.images.items():
        assert f"cid:{cid}" in email.html and path.is_file()
    assert "cid:" not in email.preview_html()
    msg = sender.build_message(get_settings(), email, "a@b.es")
    related = [p for p in msg.walk() if p.get_content_type() == "image/png"]
    assert len(related) == 2 and all(p["Content-ID"] for p in related)


def test_emails_have_no_banned_words_or_invented_brand(
    session: Session, fake_llm: FakeLLMClient
) -> None:
    fake_llm.available = False
    review = ai.run_daily_review(session, THU)
    for email in (
        render_morning(session, THU, "http://x"),
        render_evening(session, review, "http://x"),
    ):
        assert guard.banned_words(email.html + email.text) == []
        assert guard.emojis(email.html + email.text) == []


def test_jobs_are_idempotent(
    session: Session, monkeypatch: pytest.MonkeyPatch, fake_llm: FakeLLMClient
) -> None:
    fake_llm.available = False
    sent: list[str] = []
    monkeypatch.setattr(sender, "send", lambda settings, email, to: sent.append(email.subject))
    assert jobs.send_morning(session, THU)["ok"]
    assert jobs.send_morning(session, THU) == {"ok": True, "skipped": "ya enviado"}
    assert jobs.send_morning(session, THU, force=True)["ok"]
    assert len(sent) == 2


def test_failed_send_is_logged(session: Session, fake_llm: FakeLLMClient) -> None:
    with pytest.raises(RuntimeError, match="SMTP"):
        jobs.send_morning(session, THU)
    assert not jobs.already_sent(session, "morning", THU)


def test_forced_send_does_not_block_scheduled(
    session: Session, monkeypatch: pytest.MonkeyPatch, fake_llm: FakeLLMClient
) -> None:
    """Probar el email a mano por la tarde no se puede comer el envío programado de la noche."""
    fake_llm.available = False
    sent: list[str] = []
    monkeypatch.setattr(sender, "send", lambda settings, email, to: sent.append(email.subject))
    assert jobs.send_morning(session, THU, force=True)["ok"]
    assert not jobs.already_sent(session, "morning", THU)
    assert jobs.send_morning(session, THU)["ok"]
    assert jobs.already_sent(session, "morning", THU)
    assert len(sent) == 2
