"""Fixes from the full project review: privacy, fairness, data safety, scholarship rules, ATS headings, skill matching
and robustness of uploads, exports and admin tools."""

from __future__ import annotations

import io
import os
from typing import Any

import httpx
import pytest
from sqlmodel import select

from rukh.db import seed
from rukh.db.engine import session_scope
from rukh.db.models import InterviewAnswer, Occupation, User
from rukh.services import (
    admin,
    ats,
    auth,
    contact,
    documents,
    interview,
    photos,
    profiles,
    providers,
    scholarships,
    vault,
)
from rukh.services.catalog import get_catalog, invalidate_catalog
from rukh.services.redact import redact

pytestmark = pytest.mark.usefixtures('db')


def _student(email: str = 'sana@example.com') -> int:
    user = auth.create_account('Sana Iqbal', email, 'long-enough-1', adult=True, terms=True)
    assert user.id is not None
    return user.id


# Privacy


@pytest.mark.parametrize(('text', 'expected'), [
    ('This is Muaz Rajput, a student', 'This is [NAME], a student'),
    ('I’m Muaz Rajput and I study', "I'm [NAME] and I study"),
    ('MY NAME IS MUAZ RAJPUT', 'MY NAME IS [NAME]'),
    ('My name is Muhammad Ali Khan Niazi', 'My name is [NAME]'),
    ('CNIC 35202–1234567–1', 'CNIC [ID NUMBER]'),
    ('call 0300–1234567', 'call [PHONE]'),
    ('This is Python code', 'This is Python code'),
    ('I am interested in data', 'I am interested in data'),
])
def test_redaction_catches_more_ways_of_writing_details(text: str, expected: str) -> None:
    assert redact(text).text == expected


def test_sign_in_takes_the_same_path_for_unknown_emails(monkeypatch: pytest.MonkeyPatch) -> None:
    checked: list[str | None] = []
    real = auth.verify_password
    monkeypatch.setattr(auth, 'verify_password', lambda stored, password: checked.append(stored) or real(stored,
                                                                                                         password))
    with pytest.raises(auth.AuthError):
        auth.authenticate('nobody@example.com', 'long-enough-1')
    assert checked == [None], 'the password is checked against a dummy hash even when no account exists'


# Fairness


@pytest.mark.parametrize('question', [
    'Will you need time off for Eid?', 'Do you read the Quran regularly?', 'What is your maslak?',
    'Aap ka mazhab kya hai?', 'Which firqa do you belong to?', 'Are you from a Syed family?',
    'Which clan or community do you belong to?', 'Are you engaged?', 'Are you in a relationship at the moment?',
    'Do you have a partner who works in Lahore?', 'When is your nikah?', 'Kya aap shaadi shuda hain?',
    'Do you plan to settle down in the next two years?', 'Do you want a big family?',
    'Do you have any dependants who rely on you?', 'What year were you born?', 'Where were you born?',
    'Which province are you from?', 'Are you male or female?',
])
def test_fairness_guard_blocks_more_forbidden_questions(question: str) -> None:
    assert not interview.is_fair(question)


@pytest.mark.parametrize('question', [
    'How would you work with a partner company on a data pipeline?',
    'Describe a time you engaged stakeholders in a decision.',
    'How do you keep a healthy working relationship with your team lead?',
    'Which community resources helped you learn Python?',
])
def test_fairness_guard_still_allows_ordinary_questions(question: str) -> None:
    assert interview.is_fair(question)


async def test_ai_questions_with_unfair_keywords_are_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    reply = ('[{"text": "Tell me about yourself and your background.", "keywords": ["marital status", "religion"]},'
             ' {"text": "Describe a project where you cleaned messy data.", "keywords": ["pandas", "duplicates"]}]')

    async def complete(system: str, messages: list[dict[str, str]], **_: Any) -> providers.Completion:
        return providers.Completion(reply, 'groq', 120)

    monkeypatch.setattr(providers, 'complete', complete)
    user_id = _student()
    with session_scope() as session:
        user = session.get(User, user_id)
    assert user is not None
    questions, _ = await interview._ai_questions(user, 'Data Analyst', 'hr', 5, 'entry', 'data-analyst')
    assert [q.text for q in questions] == ['Describe a project where you cleaned messy data.']


async def test_reported_questions_survive_an_abandoned_interview() -> None:
    user_id = _student()
    room_id = (await interview.start(user_id, 'Data Analyst', 'hr', 3, 'entry')).id
    interview.skip(user_id, room_id, report=True)
    assert len(interview.reported_questions()) == 1
    await interview.start(user_id, 'Data Analyst', 'hr', 3, 'entry')
    assert len(interview.reported_questions()) == 1
    assert all(r.id != room_id for r in interview.past_reports(user_id)), 'no empty report is shown'
    with session_scope() as session:
        assert session.exec(select(InterviewAnswer).where(InterviewAnswer.session_id == room_id)).all()


# Catalogue and scholarships


def test_switching_catalogues_keeps_students_progress(monkeypatch: pytest.MonkeyPatch) -> None:
    user_id = _student()
    profiles.set_target(user_id, 'data-analyst')
    unused = next(k for k in get_catalog().occupations if k != 'data-analyst')
    original = seed.load_catalog

    def without(name: str) -> dict[str, Any]:
        data = original(name)
        if name == 'occupations.json':
            data = {**data, 'version': 'test-smaller',
                    'occupations': [o for o in data['occupations'] if o['key'] not in ('data-analyst', unused)]}
        return data

    monkeypatch.setattr(seed, 'load_catalog', without)
    with session_scope() as session:
        seed.seed_catalog(session, force=True)
    invalidate_catalog()
    assert 'data-analyst' not in get_catalog().occupations
    with session_scope() as session:
        kept = session.exec(select(Occupation).where(Occupation.key == 'data-analyst')).one()
        assert kept.retired
        assert session.exec(select(Occupation).where(Occupation.key == unused)).first() is None
        user = session.get(User, user_id)
        assert user is not None and user.target_occupation_id == kept.id
    monkeypatch.setattr(seed, 'load_catalog', original)
    with session_scope() as session:
        seed.seed_catalog(session, force=True)
    invalidate_catalog()
    with session_scope() as session:
        user = session.get(User, user_id)
        assert user is not None and profiles.target_key(user) == 'data-analyst'


@pytest.mark.parametrize('key', ['darmasiswa', 'ictp-postgraduate-diploma', 'charles-wallace-visiting-fellowship'])
def test_age_limits_apply_to_fellowships_and_short_courses(key: str) -> None:
    programme = scholarships.get(key)
    assert programme is not None
    old = scholarships.details(_student(f'{key}@example.com'))
    from dataclasses import replace

    fit = scholarships.evaluate(programme, replace(old, birth_year=1960))
    age = next(c for c in fit.checks if c.key == 'age')
    assert age.status == 'no'


def test_opening_months_match_the_months_text() -> None:
    assert scholarships.get('jj-wbgsp').open_months == (0, 1, 2, 3, 4)  # type: ignore[union-attr]
    assert scholarships.get('singa').open_months == (5, 11)  # type: ignore[union-attr]
    assert scholarships.get('nus-research-scholarship').open_months == (4, 10)  # type: ignore[union-attr]


# Resume tools and skills


def test_ats_check_reads_common_heading_styles() -> None:
    text = ('Sana Iqbal\nPROFESSIONAL SUMMARY\nData analyst\nWORK EXPERIENCE\nIntern\nACADEMIC PROJECTS\nDashboard\n'
            'Skills & Tools\nPython\nEducation & Certifications\nBS Computer Science')
    assert set(ats._sections(text)) >= {'summary', 'experience', 'projects', 'skills', 'education'}


def test_generic_phrases_are_not_added_as_a_narrower_skill() -> None:
    index = get_catalog().index
    # Web development is a skill of its own now, so it is no longer read as the narrower Python web frameworks.
    found_web = index.resolve('Web Development')
    assert found_web is not None and found_web.key == 'web-development'
    assert index.resolve('Software Development') is None
    found = index.resolve('excell')
    assert found is not None and found.label == 'Microsoft Excel'


def test_best_next_skill_is_hidden_when_it_cannot_raise_the_score() -> None:
    from rukh.domain.scoring import Profile, Weights, best_next_skill, rank

    catalog = get_catalog()
    keys = frozenset(m.key for m in (catalog.index.resolve('Python'), catalog.index.resolve('SQL')) if m)
    profile = Profile(skills=keys, interests={code: 50.0 for code in 'RIASEC'})
    interests_only = Weights.from_balance(100, has_interests=True, has_education=False)
    top = rank(catalog.occupation_list(), profile, interests_only, catalog.related)[0]
    assert best_next_skill(top, profile, catalog.related) is None
    skills_only = Weights.from_balance(0, has_interests=True, has_education=False)
    top = rank(catalog.occupation_list(), profile, skills_only, catalog.related)[0]
    assert best_next_skill(top, profile, catalog.related) is not None


# Robustness


async def test_a_malformed_link_counts_as_broken_instead_of_stopping_the_check() -> None:
    async with httpx.AsyncClient() as client:
        assert await admin.check_link(client, 'https://example.com:abc/') == 0
        assert await admin.check_link(client, 'https://' + 'a' * 70 + '.com/') == 0


def test_resources_need_a_well_formed_address() -> None:
    owner = auth.create_account('Admin Person', 'boss@example.com', 'long-enough-1', adult=True, terms=True)
    admin.make_admin('boss@example.com')
    with session_scope() as session:
        actor = session.get(User, owner.id)
    assert actor is not None
    with pytest.raises(admin.AdminError, match='https'):
        admin.save_resource(actor, skill_key='python', title='Bad link', provider='Somewhere',
                            url='https://example.com:abc/', kind='course', hours=2)


def test_admin_user_search_looks_past_the_most_recent_accounts() -> None:
    _student('zainab@example.com')
    for _ in range(6):
        auth.create_guest()
    assert [a.email for a in admin.accounts('all', 'zainab', limit=3)] == ['zainab@example.com']


def test_a_refused_message_does_not_use_up_the_allowance() -> None:
    for _ in range(contact.LIMIT_PER_HOUR):
        contact.send('Sara', 'busy@example.com', 'general', 'Another useful message for the team.', ip='10.0.0.1')
    with pytest.raises(contact.ContactError):
        contact.send('Sara', 'busy@example.com', 'general', 'Another useful message for the team.', ip='10.0.0.1')
    contact.send('Ali', 'ali@example.com', 'general', 'A first message from someone else.', ip='10.0.0.1')


def test_a_damaged_photo_gives_a_friendly_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_: Any, **__: Any) -> Any:
        raise SyntaxError('broken PNG file')

    import PIL.Image

    monkeypatch.setattr(PIL.Image, 'open', broken)
    with pytest.raises(vault.VaultError, match='could not read'):
        photos.check(b'\x89PNG\r\n\x1a\n' + b'0' * 100)


def test_a_tiny_photo_is_refused_with_the_right_size() -> None:
    from PIL import Image

    out = io.BytesIO()
    Image.new('RGB', (60, 60), (200, 200, 200)).save(out, 'PNG')
    with pytest.raises(vault.VaultError, match=f'at least {photos.MIN_SIDE} pixels'):
        photos.check(out.getvalue())


def test_word_export_drops_control_characters() -> None:
    data = documents.to_docx([documents.Block('para', 'hello\x0cworld\x0b!'), documents.Block('row', 'A\x01', 'B')])
    assert data[:2] == b'PK'


def test_uploaded_documents_are_private_to_the_computer_user() -> None:
    if os.name != 'posix':
        pytest.skip('file modes are POSIX only')
    from rukh.services.demo import sample_pdf

    user_id = _student()
    vault.add_file(user_id, 'cv', 'cv.pdf', sample_pdf('CV'))
    path = vault._folder(user_id)
    files = list(path.iterdir())
    assert files and all(oct(f.stat().st_mode & 0o777) == '0o600' for f in files)
    assert oct(path.stat().st_mode & 0o777) == '0o700'
