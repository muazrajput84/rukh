"""Fixes from the second review: the degree step keeps what the profile already holds, stages below a bachelor's,
upgraded accounts skip the first sign-in steps, exports keep retired careers, retired skills, accurate counts and
messages, and the interface changes that keep focus, colours and links right."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest
from nicegui import ui
from nicegui.testing import User
from sqlmodel import select

from rukh.cli import main
from rukh.config import STATIC_DIR
from rukh.db import seed
from rukh.db.engine import session_scope
from rukh.db.models import Meta, Occupation, Skill
from rukh.db.models import User as Account
from rukh.services import account, auth, onboarding, profiles, scholarships, site
from rukh.services.catalog import get_catalog, invalidate_catalog
from rukh.services.onboarding import Degree, OnboardingError
from test_ui import sign_in_demo

pytestmark = pytest.mark.usefixtures('db')
THIS_YEAR = date.today().year


def read_static(name: str) -> str:
    return (STATIC_DIR / name).read_text(encoding='utf-8')


def _student(email: str = 'zara@example.com') -> int:
    user = auth.create_account('Zara Malik', email, 'long-enough-1', adult=True, terms=True)
    assert user.id is not None
    return user.id


def _degree(**change: object) -> Degree:
    values: dict[str, object] = dict(degree='bachelor', title='BS Computer Science', discipline='computer-science',
                                     institution='NUST', semester='7th', graduation_date=date(THIS_YEAR + 1, 6, 30),
                                     cgpa=3.2, cgpa_scale=4.0)
    return Degree(**(values | change))  # type: ignore[arg-type]


# Degree step


def test_degree_step_keeps_the_start_year_already_in_the_profile() -> None:
    user_id = _student()
    profiles.save_education(user_id, title='BS Computer Science', institution='NUST', level=4, field='computing',
                            start_year=THIS_YEAR - 3, end_year=None, in_progress=True)
    onboarding.save_degree(user_id, replace(onboarding.current_degree(user_id), semester='7th'))
    [row] = profiles.list_education(user_id)
    assert row.start_year == THIS_YEAR - 3 and row.in_progress


def test_correcting_the_degree_level_updates_the_same_entry() -> None:
    user_id = _student()
    onboarding.save_degree(user_id, _degree(degree='ms', title='MS Computer Science'))
    shown = onboarding.current_degree(user_id)
    onboarding.save_degree(user_id, _degree(education_id=shown.education_id))
    rows = profiles.list_education(user_id)
    assert [(r.level, r.title) for r in rows] == [(4, 'BS Computer Science')]
    assert onboarding.current_degree(user_id).level == 4


@pytest.mark.parametrize(('semester', 'year', 'message'), [
    ('Graduated', THIS_YEAR + 2, 'today or earlier'),
    ('7th', THIS_YEAR - 2, 'today or later'),
])
def test_graduation_date_must_fit_the_semester(semester: str, year: int, message: str) -> None:
    with pytest.raises(OnboardingError, match=message):
        onboarding.save_degree(_student(), _degree(semester=semester, graduation_date=date(year, 6, 30)))


@pytest.mark.parametrize(('level', 'graduated', 'stage'), [
    (2, True, 'pre_bachelor'), (3, False, 'pre_bachelor'), (4, False, 'studying'), (4, True, 'graduated'),
    (5, False, 'graduated'), (5, True, 'master'), (6, False, 'master'),
])
def test_study_stage_for_each_level(level: int, graduated: bool, stage: str) -> None:
    assert onboarding.study_stage(level, graduated) == stage


def test_associate_degree_students_fit_bachelor_programmes_only() -> None:
    user_id = _student()
    onboarding.save_degree(user_id, _degree(degree='associate', title='Associate Degree in Computer Science',
                                            semester='Graduated', graduation_date=date(THIS_YEAR - 1, 6, 30)))
    details = scholarships.details(user_id)
    assert details.stage == 'pre_bachelor'
    by_key = {p.key: p for p in scholarships.programmes()}
    chevening = scholarships.evaluate(by_key['chevening'], details)
    assert chevening.status == 'not' and 'bachelor’s degree first' in chevening.reason
    turkiye = scholarships.evaluate(by_key['turkiye-burslari'], details)
    stage = next(c for c in turkiye.checks if c.key == 'stage')
    assert stage.status == 'ok'
    ubc = scholarships.evaluate(by_key['ubc-international-scholars'], details)
    assert next(c for c in ubc.checks if c.key == 'stage').status == 'ok'


# Accounts from version 1


def test_version_1_accounts_with_a_profile_skip_the_first_sign_in_steps() -> None:
    built = _student('built@example.com')
    empty = _student('empty@example.com')
    profiles.add_skill(built, 'Python')
    with session_scope() as session:
        session.delete(session.get(Meta, account.ONBOARDED_KEY))
    account.prepare_database()
    with session_scope() as session:
        assert session.get(Account, built).onboarded  # type: ignore[union-attr]
        assert not session.get(Account, empty).onboarded  # type: ignore[union-attr]
    profiles.add_skill(empty, 'SQL')
    account.prepare_database()  # runs once only
    with session_scope() as session:
        assert not session.get(Account, empty).onboarded  # type: ignore[union-attr]


# Catalogue changes


def test_export_keeps_careers_that_left_the_catalogue() -> None:
    user_id = _student()
    profiles.set_target(user_id, 'data-analyst')
    from rukh.services import careers

    careers.set_saved(user_id, 'data-analyst', True)
    with session_scope() as session:
        row = session.exec(select(Occupation).where(Occupation.key == 'data-analyst')).one()
        row.retired = True
        session.add(row)
    invalidate_catalog()
    assert 'data-analyst' not in get_catalog().occupations
    data = account.export_data(user_id)
    assert data['account']['target_career'] == 'data-analyst'
    assert data['saved_careers'] == ['data-analyst']


def test_skills_from_an_earlier_catalogue_are_retired() -> None:
    with session_scope() as session:
        session.add(Skill(key='old-esco-skill', label='Old ESCO skill'))
    with session_scope() as session:
        seed.seed_catalog(session, force=True)
    invalidate_catalog()
    with session_scope() as session:
        row = session.exec(select(Skill).where(Skill.key == 'old-esco-skill')).one()
        assert row.retired
        assert not session.exec(select(Skill).where(Skill.key == 'python')).one().retired
    assert 'old-esco-skill' not in get_catalog().skills and 'python' in get_catalog().skills


def test_landing_counts_learning_resources_by_their_name() -> None:
    numbers = site.numbers()
    assert numbers.resources > 0 and numbers.skills == len(get_catalog().skills)


# Command line


def test_setup_owner_says_when_a_password_was_not_changed(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(['setup-owner', '--password', 'first password 1']) == 0
    assert main(['setup-owner', '--password', 'second password 2']) == 0
    out = capsys.readouterr().out
    assert 'password was not changed' in out and 'var\\admin-account.txt' not in out
    assert auth.authenticate(account.owner_email(), 'first password 1', '127.0.0.1') is not None


# Interface


async def test_top_match_tile_opens_the_career_it_shows(user: User) -> None:
    await sign_in_demo(user)
    tile = next(iter(user.find(marker='kpi-top').elements))
    from rukh.services import matching

    with session_scope() as session:
        demo = session.exec(select(Account).where(Account.email == account.DEMO_EMAIL)).one()
    top = matching.rank_for_user(demo.id or 0).results[0]
    assert tile.props.get('href') == f'/matches?career={top.occupation.key}'
    assert 'aria-label' not in tile.props


async def test_matches_add_skill_shows_the_limit_instead_of_failing(user: User,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    await sign_in_demo(user)

    def full(*_: object, **__: object) -> None:
        raise profiles.ProfileError('You can list up to 60 skills.')

    monkeypatch.setattr(profiles, 'add_skill', full)
    await user.open('/matches')
    user.find('Add to Profile').click()
    await user.should_see('You can list up to 60 skills.')


async def test_career_titles_keep_their_capitals(user: User) -> None:
    await sign_in_demo(user)
    with session_scope() as session:
        demo = session.exec(select(Account).where(Account.email == account.DEMO_EMAIL)).one()
    profiles.set_target(demo.id or 0, 'data-analyst')
    await user.open('/roadmap')
    await user.should_see('Your plan to become a Data Analyst, using free resources.')


async def test_footer_guest_link_and_sign_in_skip_link(user: User) -> None:
    await user.open('/signin')
    await user.should_see('Skip to content')
    hrefs = {str(e.props.get('href')) for e in user.find(kind=ui.link).elements}
    assert '/#start' in hrefs and '/signin?mode=create' in hrefs


async def test_welcome_choices_update_in_place_and_show_progress(user: User) -> None:
    await user.open('/signin')
    user.find('Continue as Guest').click()
    await user.should_see('Step 1 of 4')
    option = next(iter(user.find(marker='plan-job').elements))
    assert option.props['aria-checked'] == 'false'
    user.find(marker='plan-job').click()
    same = next(iter(user.find(marker='plan-job').elements))
    assert same.id == option.id and same.props['aria-checked'] == 'true' and 'is-on' in same.classes
    await user.should_see(', current step')


def test_focus_keeper_and_fit_colours_are_in_the_stylesheets() -> None:
    script = read_static('rukh.js')
    assert 'data-fk' in script and 'data-arrows' in script
    signin = read_static('pages/signin.css')
    base = signin.index('.rz-career__score {')
    assert signin.index('.rz-career__score--strong') > base
    assert '.rz-home-match:hover .rz-strong:not' in read_static('pages/home.css')


# Scholarship facts


def test_scholarship_text_has_no_web_addresses() -> None:
    import re

    address = re.compile(r'https?://|www\.|\b[\w-]+\.(?:ac|gov|edu|org|com|pk|cn|az|ae)\b', re.I)
    for programme in scholarships.programmes():
        for name in ('who', 'route', 'tips', 'covers', 'english', 'tests', 'pakistan'):
            assert not address.search(getattr(programme, name)), (programme.key, name)


def test_scholarship_corrections_from_the_october_check() -> None:
    by_key = {p.key: p for p in scholarships.programmes()}
    assert '44 eligible' in by_key['commonwealth-shared-scholarships'].who
    assert by_key['government-of-ireland-ies'].funding == 'Partly funded'
    assert by_key['turkiye-burslari'].rules['max_age']['bachelor'] == 20
    assert by_key['chinese-government-scholarship'].rules['max_age']['bachelor'] == 24
    assert 'not required' in by_key['mbzuai-scholarship'].tests
    assert by_key['stipendium-hungaricum'].rules['min_age'] == 18
    assert 'MASt' in by_key['gates-cambridge'].who
