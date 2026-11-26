"""Pakistani degrees and programmes, course-outline skills, the fixed student and administrator accounts, and the
smaller fixes that came with them."""

from __future__ import annotations

import base64
from datetime import date
from typing import Any

import pytest
from nicegui.testing import User
from sqlmodel import select

from rukh.config import reset_settings
from rukh.db.engine import session_scope
from rukh.db.models import User as Account
from rukh.domain.education import DEGREES
from rukh.services import account, auth, disciplines, onboarding, profiles, scholarships
from rukh.services.catalog import get_catalog
from rukh.services.redact import known_names, redact

pytestmark = pytest.mark.usefixtures('db')


def _student(email: str = 'hira@example.com') -> int:
    user = auth.create_account('Hira Baloch', email, 'long-enough-1', adult=True, terms=True)
    assert user.id is not None
    return user.id


# Degrees and programmes


def test_degree_levels_follow_the_pakistani_ladder_from_associate_to_phd() -> None:
    assert list(onboarding.DEGREE_OPTIONS.values()) == ['Associate Degree', 'Bachelor’s Degree', 'MS', 'MPhil', 'PhD']
    assert [level for level, _ in DEGREES.values()] == [3, 4, 5, 5, 6]
    assert not any('Matric' in name or 'Intermediate' in name for name in onboarding.DEGREE_OPTIONS.values())


def test_the_field_list_starts_with_computing_in_the_order_students_expect() -> None:
    labels = list(disciplines.options().values())
    assert labels[:4] == ['Computer Science', 'Information Technology', 'Software Engineering', 'Data Science']
    for name in ('Mathematics', 'Statistics', 'Medicine (MBBS)', 'Pharmacy (Pharm-D)', 'Law (LLB, LLM)',
                 'Electrical Engineering', 'Business Administration (BBA, MBA)', 'Psychology', 'Optometry'):
        assert name in labels, name
    assert labels[-1] == 'Other field'
    assert len(labels) == len(set(labels)) >= 80


@pytest.mark.parametrize(('title', 'key'), [
    ('BS Mathematics', 'mathematics'), ('BS Software Engineering', 'software-engineering'), ('MBBS', 'medicine'),
    ('BE Electrical', 'electrical-engineering'), ('BS Accounting and Finance', 'accounting-finance'),
    ('MPhil Physics', 'physics'), ('LLB', 'law'), ('B.Com', 'commerce'), ('Something else', None),
])
def test_a_degree_name_points_to_its_programme(title: str, key: str | None) -> None:
    assert disciplines.guess(title) == key


def test_every_programme_suggests_skills_rukh_knows() -> None:
    skills = set(get_catalog().skills)
    for programme in disciplines._all().values():
        if programme.key != 'other':
            assert len(disciplines.suggested_skills(programme.key, skills)) >= 8, programme.key


def test_mathematics_students_are_offered_mathematics_not_git() -> None:
    user_id = _student()
    labels = [label for _, label in onboarding.suggested_skills(user_id, 'maths-stats', 18, 'mathematics')]
    assert labels[:4] == ['Calculus', 'Linear algebra', 'Differential equations', 'Real analysis']
    assert 'Git' not in labels[:12]
    index = get_catalog().index
    for typed, label in (('linear algebra', 'Linear algebra'), ('real analysis', 'Real analysis'),
                         ('ODEs', 'Differential equations'), ('organic chemistry', 'Organic chemistry'),
                         ('HPLC', 'Chromatography'), ('ETABS', 'ETABS and SAP2000'),
                         ('pharmacovigilance', 'Pharmacovigilance'), ('linear alg', 'Linear algebra'),
                         ('organic chem', 'Organic chemistry'), ('stats', 'Statistics'), ('thermo', 'Thermodynamics')):
        found = index.resolve(typed)
        assert found is not None and found.label == label, typed


def test_specific_course_skills_still_count_towards_broader_ones() -> None:
    related = get_catalog().related
    assert related['linear-algebra']['math-for-ml'] > 0
    assert related['heat-transfer']['thermodynamics'] > 0
    assert related['microcontrollers']['embedded-systems'] > 0


@pytest.mark.parametrize(('programme', 'career'), [
    ('statistics', 'statistician'), ('chemistry', 'quality-control-chemist'), ('physical-therapy', 'physiotherapist'),
    ('dentistry', 'dental-surgeon'), ('architecture', 'architect'), ('chemical-engineering', 'chemical-engineer'),
    ('banking-finance', 'credit-analyst'), ('telecom-engineering', 'telecom-engineer'), ('forestry', 'forest-officer'),
    ('political-science', 'policy-analyst'), ('nutrition', 'nutritionist'), ('veterinary', 'veterinary-officer'),
])
def test_graduates_of_each_programme_see_a_career_from_their_own_field_first(programme: str, career: str) -> None:
    from rukh.domain.education import EducationItem
    from rukh.domain.scoring import Profile, Weights, rank

    catalog = get_catalog()
    found = disciplines.get(programme)
    assert found is not None
    profile = Profile(skills=frozenset(found.skills[:6]), education=(EducationItem(4, found.field),))
    results = rank(catalog.occupation_list(), profile, Weights.from_balance(has_interests=False), catalog.related)
    assert results[0].occupation.key == career


def test_every_career_lists_skills_rukh_knows_and_an_isco_code() -> None:
    catalog = get_catalog()
    assert len(catalog.occupations) >= 100
    for occupation in catalog.occupation_list():
        assert len(occupation.skills) >= 8, occupation.key
        assert len(occupation.isco08) == 4 and occupation.isco08.isdigit(), occupation.key


def test_the_degree_step_saves_the_programme_and_the_date() -> None:
    user_id = _student()
    when = date(date.today().year + 1, 7, 15)
    onboarding.save_degree(user_id, onboarding.Degree(
        degree='mphil', title='MPhil Mathematics', discipline='mathematics', semester='2nd', graduation_date=when,
        cgpa=3.5))
    [row] = profiles.list_education(user_id)
    assert (row.degree, row.discipline, row.level, row.field) == ('mphil', 'mathematics', 5, 'maths-stats')
    assert row.level_label == 'MPhil' and row.field_label == 'Mathematics'
    study = scholarships.details(user_id)
    assert study.graduation_date == when and study.graduation_year == when.year and study.discipline == 'mathematics'
    # A year typed later on the Scholarships page keeps a date in that year and replaces one in another year.
    scholarships.save_details(user_id, graduation_year=when.year)
    assert scholarships.details(user_id).graduation_date == when
    scholarships.save_details(user_id, graduation_year=when.year + 1)
    assert scholarships.details(user_id).graduation_date is None


def test_profile_edits_keep_scholarship_fit_in_step() -> None:
    user_id = _student()
    onboarding.save_degree(user_id, onboarding.Degree(title='BS Computer Science', discipline='computer-science',
                                                      semester='7th'))
    [row] = profiles.list_education(user_id)
    profiles.save_education(user_id, title='BS Mathematics', institution='', level=4, field='other',
                            degree='bachelor', discipline='mathematics', start_year=None, end_year=None,
                            in_progress=True, education_id=row.id)
    scholarships.follow_education(user_id)
    study = scholarships.details(user_id)
    assert (study.degree, study.field, study.discipline) == ('BS Mathematics', 'maths-stats', 'mathematics')


# Fixed accounts


@pytest.fixture
def fixed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('RUKH_DEMO_PASSWORD', 'muaz-fixed-pass-1')
    monkeypatch.setenv('RUKH_ADMIN_PASSWORD', 'muaz-admin-pass-1')
    reset_settings()


def test_both_accounts_get_the_fixed_passwords_at_every_start(fixed: None) -> None:
    lines = account.apply_fixed_accounts()
    assert any(line.startswith('Student account: muhammadmuaz@gmail.com') for line in lines)
    assert any(line.startswith('Administrator: muazrajput84@gmail.com') for line in lines)
    assert not any('muaz-fixed-pass-1' in line or 'muaz-admin-pass-1' in line for line in lines)
    student = auth.authenticate('muhammadmuaz@gmail.com', 'muaz-fixed-pass-1')
    assert student.name == 'Muaz Rajput' and not student.is_admin
    assert auth.authenticate('muazrajput84@gmail.com', 'muaz-admin-pass-1').is_admin
    # A password changed some other way goes back to the fixed one at the next start.
    auth.reset_password('muhammadmuaz@gmail.com', 'changed-elsewhere-1')
    account.apply_fixed_accounts()
    assert auth.authenticate('muhammadmuaz@gmail.com', 'muaz-fixed-pass-1').id == student.id
    assert account.fixed_password('muhammadmuaz@gmail.com') and account.fixed_password('muazrajput84@gmail.com')
    assert not account.fixed_password('someone@example.com')


def test_the_old_demo_student_moves_to_the_new_email_with_its_profile(fixed: None) -> None:
    old = auth.create_account('Muaz Rajput', 'muaz.rajput@example.com', 'old-random-pass-1', adult=True,
                              terms=True)
    assert old.id is not None
    profiles.add_skill(old.id, 'Python')
    account.apply_fixed_accounts()
    moved = auth.authenticate('muhammadmuaz@gmail.com', 'muaz-fixed-pass-1')
    assert moved.id == old.id and [s.label for s in profiles.list_skills(old.id)] == ['Python']


def test_nothing_random_without_env_passwords(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ('RUKH_DEMO_PASSWORD', 'RUKH_ADMIN_PASSWORD', 'RUKH_OWNER_PASSWORD'):
        monkeypatch.delenv(name, raising=False)
    reset_settings()
    lines = account.apply_fixed_accounts()
    assert sum(line.startswith('Check: no ') for line in lines) == 2
    with session_scope() as session:
        assert session.exec(select(Account)).all() == []


def test_a_short_env_password_is_not_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('RUKH_DEMO_PASSWORD', 'short')
    reset_settings()
    lines = account.apply_fixed_accounts()
    assert any('RUKH_DEMO_PASSWORD in .env was not used' in line for line in lines)
    assert not account.fixed_password('muhammadmuaz@gmail.com')


def test_nobody_else_can_sign_up_with_the_demo_email() -> None:
    with pytest.raises(auth.AuthError, match='kept for Rukh’s demo student'):
        auth.create_account('Someone', 'MuhammadMuaz@gmail.com', 'long-enough-1', adult=True, terms=True)
    guest = auth.create_guest()
    assert guest.id is not None
    with pytest.raises(auth.AuthError, match='kept for Rukh’s demo student'):
        auth.upgrade_guest(guest.id, 'Someone', 'muhammadmuaz@gmail.com', 'long-enough-1')


def test_one_account_cannot_be_guessed_from_many_addresses() -> None:
    _student('target@example.com')
    for n in range(auth.email_throttle.limit):
        with pytest.raises(auth.AuthError):
            auth.authenticate('target@example.com', f'wrong-guess-{n}', ip=f'10.0.{n}.1')
    with pytest.raises(auth.AuthError, match='Too many attempts'):
        auth.authenticate('target@example.com', 'long-enough-1', ip='10.9.9.9')


# Smaller fixes


def test_names_on_passport_and_documents_are_removed_before_ai() -> None:
    user_id = _student()
    scholarships.save_details(user_id, name_passport='Hira Noor Baloch', name_documents='Heera Balouch')
    names = known_names(user_id, 'Hira Baloch')
    assert 'Heera Balouch' in names
    assert 'Balouch' not in redact('My documents say Balouch, is that a problem?', names).text


def test_semesters_cover_every_degree() -> None:
    assert profiles.SEMESTERS == ('1st', '2nd', '3rd', '4th', '5th', '6th', '7th', '8th', 'Graduated')


async def test_a_recording_is_refused_without_consent(monkeypatch: pytest.MonkeyPatch) -> None:
    from rukh.services import voice
    from rukh.ui import voice as talk

    monkeypatch.setenv('RUKH_GEMINI_API_KEY', 'AIza-test-key-0123456789')
    reset_settings()
    calls: list[str] = []

    async def post(audio: bytes, extension: str, prompt: str) -> str:
        calls.append(prompt)
        return 'Hello'

    monkeypatch.setattr(voice, '_gemini_post', post)
    user_id = _student()
    audio = base64.b64encode(b'\x1a\x45\xdf\xa3' + b'\x00' * 3000).decode()
    with pytest.raises(voice.VoiceError):
        await talk.hear(user_id, {'mime': 'audio/webm', 'data': audio})
    profiles.update_ai(user_id, voice=True, local_only=True)
    with pytest.raises(voice.VoiceError, match='Local only'):
        await talk.hear(user_id, {'mime': 'audio/webm', 'data': audio})
    assert calls == []  # nothing left Rukh


# Pages


async def test_home_says_welcome_first_and_welcome_back_after(user: User, fixed: None) -> None:
    account.apply_fixed_accounts()
    for expected in ('Welcome', 'Welcome back'):
        await user.open('/signin')
        user.find(marker='email').type('muhammadmuaz@gmail.com')
        user.find(marker='password').type('muaz-fixed-pass-1').trigger('keydown.enter')
        await user.should_see(marker='home-hello')
        hello = next(iter(user.find(marker='home-hello').elements))
        assert hello.text == expected  # type: ignore[attr-defined]
        await user.open('/settings?section=account')
        user.find('Sign Out').click()
        await user.should_see('Sign In to Rukh')


async def test_the_profile_lists_degrees_and_suggests_course_skills(user: User, fixed: None) -> None:
    account.apply_fixed_accounts()
    await user.open('/signin')
    user.find(marker='email').type('muhammadmuaz@gmail.com')
    user.find(marker='password').type('muaz-fixed-pass-1').trigger('keydown.enter')
    await user.should_see(marker='home-hello')
    await user.open('/profile')
    await user.should_see('For BS Computer Science')
    level = next(iter(user.find(marker='edu-level').elements))
    assert list(level.options) == list(onboarding.DEGREE_OPTIONS)  # type: ignore[attr-defined]


async def test_the_landing_page_marks_the_section_in_view_and_shows_brand_icons(user: User) -> None:
    await user.open('/')
    await user.should_see(marker='hero-get-started')
    await user.should_see('careers to explore')
    from rukh.ui.pages import public

    assert 'aria-current' in public.NAV_SCRIPT and '/#features' in public.NAV_SCRIPT
    github = public._brand_svg('github')
    assert github.startswith('<svg') and 'Font Awesome Free' in github


def _unused(*_: Any) -> None:
    """Keeps the imports above used when a test is skipped."""
