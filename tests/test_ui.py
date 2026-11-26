"""End-to-end checks of the web interface with NiceGUI's simulated user (no browser needed)."""

from __future__ import annotations

from datetime import date

from nicegui.testing import User

from rukh.services import account


async def sign_in_demo(user: User) -> None:
    account.prepare_database()
    account.create_demo_account('demo-password-1')
    await user.open('/signin')
    user.find(marker='email').type(account.DEMO_EMAIL)
    user.find(marker='password').type('demo-password-1').trigger('keydown.enter')
    await user.should_see(marker='home-profile')


async def sign_in_ayesha(user: User) -> None:
    """A student with no resume, checks or letters yet, for pages that start empty."""
    from conftest import make_ayesha

    make_ayesha('demo-password-1')
    await user.open('/signin')
    user.find(marker='email').type('ayesha.khan@example.com')
    user.find(marker='password').type('demo-password-1').trigger('keydown.enter')
    await user.should_see(marker='home-profile')


async def test_visitors_are_sent_to_sign_in(user: User) -> None:
    await user.open('/matches')
    await user.should_see('Sign In to Rukh')
    await user.should_see('Continue as Guest')
    await user.should_see('For university students and fresh graduates in Pakistan')


async def test_wrong_password_shows_an_error(user: User) -> None:
    account.prepare_database()
    account.create_demo_account('demo-password-1')
    await user.open('/signin')
    user.find(marker='email').type(account.DEMO_EMAIL)
    user.find(marker='password').type('not-the-password')
    user.find(marker='password').trigger('keydown.enter')
    await user.should_see('Email or password is incorrect.')


async def test_forgot_password_is_honest_about_email(user: User) -> None:
    await user.open('/signin')
    user.find('Forgot password?').click()
    await user.should_see('Rukh cannot send reset emails.')


async def test_create_account_needs_both_boxes_then_asks_the_plan(user: User) -> None:
    await user.open('/signin')
    user.find(marker='to-create').click()
    await user.should_see('Create Your Account')
    await user.should_see(marker='name')
    user.find(marker='name').type('Hamza Ali')
    user.find(marker='email').type('hamza@example.com')
    user.find(marker='password').type('long-enough-1')
    await user.should_see('Tick both boxes to continue.')
    user.find(marker='password').trigger('keydown.enter')
    await user.should_see('Rukh is only for adults. Confirm that you are 18 or older.')
    user.find(marker='adult').click()
    user.find(marker='terms').click()
    user.find(marker='submit').click()
    await user.should_see('Welcome to Rukh, Hamza')
    await user.should_see('What do you want to do after your degree?')
    user.find(marker='welcome-continue').click()
    await user.should_see('Choose what you want to do after your degree, or select Skip for Now.')
    user.find(marker='plan-job').click()
    user.find(marker='welcome-continue').click()

    await user.should_see('Tell us about your degree')
    user.find(marker='degree-continue').click()
    await user.should_see('Choose your field of study.')
    _pick(user, 'degree-field', 'computer-science')
    user.find(marker='degree-title').type('BS Computer Science')
    user.find(marker='degree-university').type('University of Southern Punjab, Multan')
    user.find('8th').click()
    _pick(user, 'degree-calendar', date(date.today().year + 1, 6, 30).isoformat())
    await user.should_see(f'30 June {date.today().year + 1}')
    user.find(marker='cgpa-3.50').click()
    user.find(marker='degree-cgpa').clear().type('3.4')
    user.find(marker='degree-continue').click()

    await user.should_see('Which skills do you have?')
    await user.should_see('Suggested for BS Computer Science')
    await user.should_see('Data structures and algorithms')
    user.find(marker='skills-continue').click()
    await user.should_see('Add 3 more skills from the list so Rukh can match careers to you.')
    for text in ('Python', 'SQL', 'excell'):
        user.find(marker='welcome-skill').type(text).trigger('keydown.enter')
    await user.should_see('Microsoft Excel')
    await user.should_see('3 added · Ready')
    user.find(marker='skills-continue').click()

    await user.should_see('Careers that fit you best')
    await user.should_see('Top match')
    user.find(marker='career-finish').click()
    await user.should_see('Choose one of the careers, or select Decide Later.')
    user.find(marker='career-data-analyst').click()
    user.find(marker='career-finish').click()
    await user.should_see(marker='home-profile')
    await user.should_see('Data Analyst')
    await user.should_see('BS Computer Science')
    hello = next(iter(user.find(marker='home-hello').elements))
    assert hello.text == 'Welcome'  # type: ignore[attr-defined]  # a new account, not "Welcome back"


def _pick(user: User, marker: str, value: object) -> None:
    element = next(iter(user.find(marker=marker).elements))
    element.value = value  # type: ignore[attr-defined]


async def test_guest_builds_a_profile_and_gets_matches(user: User) -> None:
    await user.open('/signin')
    user.find('Continue as Guest').click()
    await user.should_see('Welcome to Rukh')
    await user.open('/profile')
    await user.should_see('Add a Skill')
    for text in ('SQL', 'excell', 'ڈیٹا تجزیہ'):
        user.find(marker='add-skill').type(text).trigger('keydown.enter')
    await user.should_see('Microsoft Excel')
    await user.should_see('Data analysis')
    user.find(marker='add-skill').type('Kite flying').trigger('keydown.enter')
    await user.should_see('does not change matches')

    await user.open('/matches')
    await user.should_see('Your Matches')
    await user.should_see('Why This Match')
    await user.should_see('Best Next Skill')
    await user.should_see('Data Analyst')


async def test_interest_test_saves_answers(user: User) -> None:
    await user.open('/signin')
    user.find('Continue as Guest').click()
    await user.should_see('Welcome to Rukh')
    await user.open('/interests')
    await user.should_see('Question 1 of 30')
    user.find('Strongly like').click()
    await user.should_see('Question 2 of 30', retries=20)
    await user.open('/')
    await user.should_see('1 of 30 answered')


async def test_signed_in_student_sees_home_matches_and_settings(user: User) -> None:
    await sign_in_demo(user)
    await user.should_see('Top Matches')
    await user.should_see('Readiness Index')
    await user.open('/profile')
    await user.should_see('IRC')
    await user.open('/matches?career=pharmacist')
    await user.should_see('a regulated profession in Pakistan')
    await user.open('/help')
    await user.should_see('How Rukh Scores')
    await user.open('/settings?section=account')
    user.find('Sign Out').click()
    await user.should_see('Sign In to Rukh')


def test_preload_background_gives_way_once_the_theme_is_set() -> None:
    """The colour shown before the page is ready must not stay when someone switches appearance later."""
    from rukh.ui import theme

    for style in theme._BACKGROUND.values():
        assert 'body:not(.body--light):not(.body--dark)' in style
        assert 'html,body{' not in style.replace(' ', '')
