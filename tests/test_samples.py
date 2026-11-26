"""Sample students for the Admin Console: who they are, that they cannot sign in, and that they can be removed."""

from __future__ import annotations

import pytest
from sqlmodel import col, func, select

from rukh.config import reset_settings
from rukh.db.engine import session_scope
from rukh.db.models import ChatMessage, ContactMessage, MatchFeedback, User
from rukh.services import admin, auth, contact, samples


@pytest.fixture(autouse=True)
def catalogue(db: None) -> None:
    """Every test here starts with the catalogue loaded and no sample students."""


def _count(model: type, *where: object) -> int:
    with session_scope() as session:
        return int(session.exec(select(func.count()).select_from(model).where(*where)).one())


def test_the_samples_are_pakistani_students_with_gmail_addresses() -> None:
    assert len(samples.SAMPLES) >= 30
    assert len({s.email for s in samples.SAMPLES}) == len(samples.SAMPLES)
    assert len({s.name for s in samples.SAMPLES}) == len(samples.SAMPLES)
    assert all(s.email.endswith('@gmail.com') and s.email == s.email.lower() for s in samples.SAMPLES)
    assert {m[0] for m in samples.MESSAGES} <= samples.EMAILS
    assert {c[0] for c in samples.CHATS} <= samples.EMAILS
    assert {v[0] for v in samples.MATCH_VOTES} <= samples.EMAILS


def test_sample_students_fill_the_admin_console_and_cannot_sign_in() -> None:
    created = samples.create()
    assert created == len(samples.SAMPLES)
    counts = admin.account_counts()
    assert counts['students'] == len(samples.SAMPLES)
    assert _count(ContactMessage) == len(samples.MESSAGES)
    assert contact.count_new() == sum(1 for m in samples.MESSAGES if m[3] == 'new')
    assert _count(ChatMessage, col(ChatMessage.vote).is_not(None)) == len(samples.CHATS)
    assert _count(MatchFeedback) == len(samples.MATCH_VOTES)
    assert sum(n for _, n in admin.new_students_per_week()) == len(samples.SAMPLES)
    assert admin.feedback()
    with session_scope() as session:
        rows = session.exec(select(User).where(col(User.email).in_(list(samples.EMAILS)))).all()
    assert all(row.password_hash is None and row.onboarded and not row.is_admin for row in rows)
    for row in rows[:3]:
        with pytest.raises(auth.AuthError):
            auth.authenticate(row.email or '', 'any-password-at-all')


def test_samples_are_added_once_and_removed_with_everything_they_own(monkeypatch: pytest.MonkeyPatch) -> None:
    assert samples.apply().startswith('Sample students: 32 added')
    assert samples.apply().startswith('Sample students: shown')
    assert admin.account_counts()['students'] == len(samples.SAMPLES)
    monkeypatch.setenv('RUKH_SAMPLE_ACCOUNTS', 'false')
    reset_settings()
    assert samples.apply() == f'Sample students: {len(samples.SAMPLES)} removed.'
    assert admin.account_counts()['students'] == 0
    assert _count(ContactMessage) == 0 and _count(ChatMessage) == 0 and _count(MatchFeedback) == 0
    assert not samples.present()
    assert samples.apply() == 'Sample students: off.'


def test_a_real_account_with_a_sample_email_is_never_touched() -> None:
    email = samples.SAMPLES[0].email
    real = auth.create_account('Ayesha S.', email, 'long-enough-1', adult=True, terms=True)
    assert samples.create() == len(samples.SAMPLES) - 1
    samples.remove()
    kept = auth.get_user(real.id or 0)
    assert kept is not None and kept.name == 'Ayesha S.' and auth.verify_password(kept.password_hash, 'long-enough-1')
