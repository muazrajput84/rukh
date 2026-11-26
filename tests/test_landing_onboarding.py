"""The public landing page, the shared site header and footer, light as the default appearance, the About team
cards and the four first sign-in steps (plan, degree, skills and target career)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

import pytest
from nicegui import ui
from nicegui.testing import User
from sqlmodel import select

from rukh.db.engine import session_scope
from rukh.db.models import Meta
from rukh.db.models import User as Account
from rukh.services import account, auth, onboarding, profiles, scholarships, site
from rukh.services.catalog import get_catalog
from rukh.services.onboarding import Degree, OnboardingError
from test_ui import sign_in_demo

pytestmark = pytest.mark.usefixtures('db')


def _href(user: User, marker: str) -> str:
    element = next(iter(user.find(marker=marker).elements))
    return str(element.props.get('href'))


# Landing page


async def test_visitors_see_the_landing_page_with_the_site_header(user: User) -> None:
    await user.open('/')
    await user.should_see('Find Your Right Career Path with')
    await user.should_see('Your Skills · Your Interests · Your Future')
    for label in ('Home', 'Features', 'How It Works', 'About', 'Contact Us', 'Sign In'):
        await user.should_see(label)
    await user.should_see('Four steps from your first choice to your first job')
    await user.should_see('Everything you need, in one place')
    await user.should_see('Start with what you already know')
    await user.should_see('Guidance, not a guarantee. Rukh is not a recruitment or visa agent and never charges for '
                          'placement.')
    for marker in ('hero-get-started', 'site-get-started', 'cta-get-started'):
        assert _href(user, marker) == '/signin?mode=create', 'Get Started opens the sign-up form'


async def test_landing_numbers_come_from_the_data(user: User) -> None:
    numbers = site.numbers()
    catalog = get_catalog()
    assert numbers.careers == len(catalog.occupations)
    assert numbers.skills == len(catalog.skills)
    assert numbers.scholarships == len(scholarships.programmes())
    assert 0 < numbers.ai_careers <= numbers.careers and numbers.resources > 0 and numbers.projects > 0
    await user.open('/')
    await user.should_see(f'{numbers.careers} careers with the skills each one needs, {numbers.ai_careers} of them in '
                          'AI and computing')
    await user.should_see(f'{numbers.scholarships} international scholarships open to Pakistani students')


async def test_get_started_opens_the_sign_up_form(user: User) -> None:
    await user.open('/signin?mode=create')
    await user.should_see('Create Your Account')
    await user.should_see('I am 18 or older')
    await user.should_not_see('Rukh never asks for your CNIC or passport number.')
    await user.open('/signin')
    await user.should_not_see('Rukh never asks for your CNIC or passport number.')


async def test_try_as_a_guest_from_the_landing_page(user: User) -> None:
    await user.open('/')
    user.find(marker='cta-guest').click()
    await user.should_see('Welcome to Rukh')
    await user.should_see('What do you want to do after your degree?')


async def test_signed_in_students_still_get_home_at_the_root(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/')
    await user.should_see(marker='home-profile')
    await user.should_not_see('Find Your Right Career Path with')
    await user.open('/about')
    await user.should_see('Open Rukh')


async def test_public_pages_share_the_header_and_footer(user: User) -> None:
    for path in ('/about', '/terms', '/privacy', '/credits', '/signin'):
        await user.open(path)
        await user.should_see('Contact Us')
        await user.should_see('Try as a Guest')
        await user.should_see('© 2026 Rukh. All rights reserved.')


# Appearance


def test_light_is_the_default_appearance() -> None:
    user = auth.create_account('Hina Raza', 'hina@example.com', 'long-enough-1', adult=True, terms=True)
    assert user.theme == 'light'
    from rukh.ui import theme

    assert theme.dark_value('light') is False and theme.dark_value('dark') is True
    assert theme.dark_value('auto') is None and theme.dark_value('') is False


def test_accounts_on_automatic_move_to_light_once() -> None:
    first = auth.create_account('Bilal Khan', 'bilal@example.com', 'long-enough-1', adult=True, terms=True)
    with session_scope() as session:
        session.delete(session.get(Meta, account.LIGHT_DEFAULT_KEY))
        row = session.get(Account, first.id)
        assert row is not None
        row.theme = 'auto'
        session.add(row)
    account.prepare_database()
    with session_scope() as session:
        row = session.get(Account, first.id)
        assert row is not None and row.theme == 'light'
        row.theme = 'auto'  # chosen again in Settings after the move: kept from now on
        session.add(row)
    account.prepare_database()
    with session_scope() as session:
        row = session.get(Account, first.id)
        assert row is not None and row.theme == 'auto'


# About page


async def test_the_email_and_location_appear_only_where_people_contact_the_team(user: User) -> None:
    await user.open('/about')
    await user.should_not_see('rafayrafay626@gmail.com')
    await user.should_not_see('huzaifamajid999@gmail.com')
    await user.should_not_see('Muhammad Muaz, Founder and CEO')
    links = sorted(user.find(kind=ui.link).elements, key=lambda e: e.id)
    targets = [str(e.props.get('href')) for e in links]
    # Muaz's card has LinkedIn, then GitHub; his email is only in the Contact section, next to the form.
    founder = [t for t in targets if t in ('https://www.linkedin.com/in/muazrajput84/', 'https://github.com/muazrajput84')]
    assert founder[:2] == ['https://www.linkedin.com/in/muazrajput84/', 'https://github.com/muazrajput84']
    assert targets.count('mailto:muazrajput84@gmail.com') == 1
    assert targets.index('mailto:muazrajput84@gmail.com') > targets.index('https://github.com/muazrajput84')
    await user.should_see('Based in')
    await user.should_see('Multan, Pakistan')


async def test_founder_links_use_the_linkedin_and_github_marks(user: User) -> None:
    await user.open('/about')
    for url in ('https://www.linkedin.com/in/muazrajput84/', 'https://github.com/muazrajput84'):
        link = next(e for e in user.client.layout.descendants()
                    if e.props.get('href') == url and 'rz-about-social' in e.classes)
        assert any('rz-brand-ico' in child.classes for child in link.descendants())


# First sign-in steps


def _student() -> int:
    user = auth.create_account('Sara Ahmed', 'sara@example.com', 'long-enough-1', adult=True, terms=True)
    assert user.id is not None
    return user.id


def test_degree_step_checks_then_saves_everything() -> None:
    user_id = _student()
    next_year = date.today().year + 1
    good = Degree(degree='bachelor', title='BS Computer Science', discipline='computer-science',
                  institution='USP Multan', semester='8th', graduation_date=date(next_year, 6, 30), cgpa=3.4,
                  cgpa_scale=4.0)
    for change, message in ((dict(discipline=''), 'field of study'), (dict(title=' '), 'Type your degree name'),
                            (dict(semester=''), 'semester'), (dict(cgpa=4.5), 'CGPA between 0 and 4.00'),
                            (dict(graduation_date=date(1990, 1, 1)), 'date you finish'),
                            (dict(degree='matric'), 'degree level')):
        values = {name: getattr(good, name) for name in Degree.__dataclass_fields__} | change
        with pytest.raises(OnboardingError, match=message):
            onboarding.save_degree(user_id, Degree(**values))
    assert profiles.list_education(user_id) == []
    onboarding.save_degree(user_id, good)
    onboarding.save_degree(user_id, good)  # saving again updates the same entry
    education = profiles.list_education(user_id)
    assert len(education) == 1 and education[0].title == 'BS Computer Science' and education[0].in_progress
    details = scholarships.details(user_id)
    assert details.cgpa == 3.4 and details.graduation_year == next_year and details.stage == 'studying'
    assert details.graduation_date == date(next_year, 6, 30) and details.discipline == 'computer-science'
    assert onboarding.current_degree(user_id) == replace(good, education_id=education[0].id)


def test_skill_suggestions_follow_the_degree_and_skip_owned_skills() -> None:
    user_id = _student()
    computing = dict(onboarding.suggested_skills(user_id, 'computing'))
    business = dict(onboarding.suggested_skills(user_id, 'business'))
    assert len(computing) == onboarding.SUGGESTED_SKILLS and computing != business
    first = next(iter(computing))
    profiles.add_skill(user_id, computing[first], key=first)
    assert first not in dict(onboarding.suggested_skills(user_id, 'computing'))


def test_top_careers_and_finish() -> None:
    user_id = _student()
    assert onboarding.top_careers(user_id) == []
    for label in ('Python', 'SQL', 'Microsoft Excel'):
        profiles.add_skill(user_id, label)
    picks = onboarding.top_careers(user_id)
    assert len(picks) == onboarding.TOP_CAREERS
    assert picks == sorted(picks, key=lambda p: -p.score)
    assert all(p.reason.startswith('You have ') for p in picks)
    with pytest.raises(OnboardingError):
        onboarding.finish(user_id, 'job', 'not-a-career')
    onboarding.finish(user_id, 'job', picks[0].key)
    with session_scope() as session:
        row = session.get(Account, user_id)
        assert row is not None and row.onboarded and row.plan == 'job'
        assert profiles.target_key(row) == picks[0].key


async def test_plan_is_kept_but_onboarding_finishes_only_at_the_end(user: User) -> None:
    await user.open('/signin')
    user.find('Continue as Guest').click()
    await user.should_see('Welcome to Rukh')
    user.find(marker='plan-study').click()
    user.find(marker='welcome-continue').click()
    await user.should_see('Tell us about your degree')
    with session_scope() as session:
        guest = session.exec(select(Account).where(Account.is_guest)).one()
        assert guest.plan == 'study' and not guest.onboarded
    user.find(marker='welcome-back').click()
    await user.should_see('What do you want to do after your degree?')
    user.find('Skip for Now').click()
    await user.should_see(marker='home-profile')


# Requests of 7 October 2026 (evening)


async def test_the_sidebar_shows_names_only_without_new_tags(user: User) -> None:
    from rukh.ui.components import Text

    await sign_in_demo(user)
    await user.open('/profile')
    await user.should_see('Interview Room')
    labels = [e.text for e in user.find(kind=Text).elements]
    assert 'New' not in labels


async def test_other_public_pages_show_no_email_or_location(user: User) -> None:
    for path in ('/', '/terms', '/privacy', '/credits'):
        await user.open(path)
        await user.should_see('© 2026 Rukh. All rights reserved.')
        await user.should_not_see('muazrajput84@gmail.com')
        await user.should_not_see('Multan')
    await user.should_not_see('Rukh means direction in Urdu.')


async def test_public_pages_do_not_call_rukh_a_university_project(user: User) -> None:
    for path in ('/', '/about', '/terms', '/privacy', '/credits'):
        await user.open(path)
        for line in ('Final Year Project', 'final year', 'University of Southern Punjab', 'class project',
                     'Version 1', 'Version 2'):
            await user.should_not_see(line)


async def test_rukh_is_never_described_as_free(user: User) -> None:
    """The free tagline is gone from every public page and the footer; facts about free courses or tuition stay."""
    for path in ('/', '/about', '/terms', '/privacy', '/credits', '/signin', '/signin?mode=create'):
        await user.open(path)
        for tagline in ('free career guidance', 'Free for every student', 'Free for students', 'Start for free',
                        'Create a free account', 'Rukh is free', 'rukh.pk'):
            await user.should_not_see(tagline)


def test_page_stylesheets_do_not_redefine_each_others_classes() -> None:
    """A class defined at the top level of one page stylesheet must not be defined again in another, because every
    stylesheet loads on every page (the sign-up stepper once broke the Home journey this way)."""
    import re

    from rukh.config import STATIC_DIR

    owners: dict[str, set[str]] = {}
    for sheet in sorted((STATIC_DIR / 'pages').glob('*.css')):
        for line in sheet.read_text(encoding='utf-8').splitlines():
            found = re.match(r'^\.(rz-[\w-]+)\s*[{,]', line)
            if found and not found.group(1).startswith('rz-gap-'):
                owners.setdefault(found.group(1), set()).add(sheet.name)
    clashes = {name: sorted(files) for name, files in owners.items() if len(files) > 1}
    assert clashes == {}
