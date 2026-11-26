"""Version 2: Home journey, public pages, Help and About, contact messages, the admin panel and Ask Rukh."""

from __future__ import annotations

import pytest
from nicegui.testing import User
from sqlmodel import select

from rukh.db.engine import session_scope
from rukh.db.models import ContactMessage
from rukh.services import account, admin, assistant, auth, contact, knowledge, scholarships
from test_ui import sign_in_demo

pytestmark = pytest.mark.usefixtures('db')


def demo_id() -> int:
    user = account.create_demo_account('demo-password-1')
    assert user.id is not None
    return user.id


# Contact messages


def test_contact_messages_are_checked_and_stored() -> None:
    with pytest.raises(contact.ContactError, match='name'):
        contact.send('', 'a@example.com', 'general', 'A real question about Rukh.')
    with pytest.raises(contact.ContactError, match='valid email'):
        contact.send('Sara', 'not-an-email', 'general', 'A real question about Rukh.')
    with pytest.raises(contact.ContactError, match='at least a sentence'):
        contact.send('Sara', 'sara@example.com', 'general', 'Hi')
    message = contact.send('Sara Ahmed', 'Sara@Example.com', 'nonsense', 'Can my university use Rukh in class?')
    assert message.email == 'sara@example.com' and message.topic == 'general' and message.status == 'new'
    assert contact.count_new() == 1
    contact.set_status(message.id, 'done')
    assert contact.count_new() == 0 and contact.inbox('done')[0].id == message.id
    contact.delete(message.id)
    assert contact.inbox() == []


def test_contact_throttle_limits_messages_per_hour() -> None:
    for _ in range(contact.LIMIT_PER_HOUR):
        contact.send('Sara', 'busy@example.com', 'general', 'Another useful message for the team.')
    with pytest.raises(contact.ContactError, match='several messages'):
        contact.send('Sara', 'busy@example.com', 'general', 'Another useful message for the team.')


def test_contact_messages_of_a_deleted_account_are_removed() -> None:
    user_id = demo_id()
    contact.send('Muaz Rajput', 'muaz.rajput@example.com', 'feedback', 'The roadmap helped me a lot.', user_id)
    assert contact.export(user_id)['contact_messages'][0]['topic'] == 'feedback'
    auth.delete_user(user_id)
    with session_scope() as session:
        assert session.exec(select(ContactMessage)).all() == []


# Admin panel


def test_admin_panel_figures_hold_no_private_data() -> None:
    user_id = demo_id()
    tiles = admin.tiles()
    assert tiles.students == 1 and tiles.active_week == 1
    weeks = admin.new_students_per_week()
    assert len(weeks) == 12 and weeks[-1][1] == 1
    assert admin.top_match_counts() == [('AI Engineer', 1)]
    rows = admin.careers_table()
    assert len(rows) == 115 and sum(r.ai for r in rows) == 61 and sum(r.new for r in rows) == 50
    accounts = admin.accounts('students')
    assert [a.name for a in accounts] == ['Muaz Rajput']
    assert not hasattr(accounts[0], 'skills')
    usage = dict(admin.feature_usage())
    assert usage['ATS checks'] >= 1
    with pytest.raises(admin.AdminError):
        admin.set_admin(auth.get_user(user_id), user_id, False)  # type: ignore[arg-type]


def test_needs_attention_lists_messages_and_scholarship_reviews() -> None:
    contact.send('Sara', 'sara@example.com', 'problem', 'The month for one programme looks wrong.')
    scholarships.set_review('chevening', 'months', 'Check the new round')
    titles = [a.title for a in admin.needs_attention()]
    assert '1 new message' in titles
    assert any('scholarship' in t for t in titles)
    assert admin.nav_badges()['admin:messages'] == 1
    scholarships.set_review('chevening', 'ok')
    assert next(r for r in scholarships.reviews() if r.programme.key == 'chevening').status == 'ok'


# Ask Rukh


def test_scholarships_are_found_by_name() -> None:
    assert knowledge.mentioned_scholarships('Can I apply to Erasmus Mundus this year?') == ['erasmus-mundus']
    assert knowledge.mentioned_scholarships('Turkiye scholarship or Chevening?') == ['turkiye-burslari', 'chevening']
    assert knowledge.mentioned_scholarships('I want a government job') == []


async def test_ask_rukh_answers_about_a_scholarship_with_fit() -> None:
    user_id = demo_id()
    reply = await assistant.answer(user_id, 'Can I apply to Erasmus Mundus this year?', None)
    assert reply.sources[0].id == 'scholarship:erasmus-mundus'
    assert 'For you: nearly' in reply.text and 'official website' in reply.text
    assert reply.action == ('Open Scholarships', '/scholarships')


# Pages


async def test_home_shows_the_journey_and_study_abroad(user: User) -> None:
    await sign_in_demo(user)
    await user.should_see('Your Journey')
    await user.should_see('Stage 3 of 5')
    await user.should_see('Your interest code is IRC')
    await user.should_see('Readiness Index')
    await user.should_see('Skill Gaps')
    await user.should_see('Get Hired')
    await user.should_see('Study Abroad')
    await user.should_see('Erasmus Mundus Joint Masters')
    await user.should_see('Passport expires in March 2028. ')
    await user.should_see('Can I apply to Erasmus Mundus this year?')


async def test_about_page_is_public_and_takes_messages(user: User) -> None:
    await user.open('/about')
    await user.should_see('A clear direction for every student in Pakistan.')
    await user.should_see('Muhammad Muaz')
    await user.should_see('Co-founder, Platform Engineering')
    await user.should_see('muazrajput84@gmail.com')
    user.find(marker='contact-name').type('Sara Ahmed')
    user.find(marker='contact-email').type('sara@example.com')
    user.find(marker='contact-message').type('Our university would like to try Rukh this semester.')
    user.find(marker='contact-send').click()
    await user.should_see('Thank you. Your message reached the Rukh team, and we will reply to your email.')
    assert contact.count_new() == 1


async def test_help_and_about_opens_inside_rukh(user: User) -> None:
    await sign_in_demo(user)
    await user.should_see('Help and About')
    await user.open('/help')
    await user.should_see('Common Questions')
    await user.should_see('Can Rukh apply for a job or a scholarship for me?')
    await user.should_see('How Rukh Scores')
    await user.should_see('Data Sources and Licences')
    await user.should_see('Other Ways to Reach Us')
    await user.should_see('Our Story and Team')
    user.find(marker='contact-message').type('The roadmap for Data Analyst helped me a lot.')
    user.find(marker='contact-send').click()
    await user.should_see('Thank you. Your message reached the Rukh team, and we will reply to your email.')
    with session_scope() as session:
        stored = session.exec(select(ContactMessage)).one()
        assert stored.name == 'Muaz Rajput' and stored.user_id is not None
    await user.open('/settings?section=about')
    await user.should_see('Common Questions', retries=20)
    await user.open('/settings')
    await user.should_see('Your Data')
    await user.should_not_see('Data Sources and Licences')


async def test_terms_privacy_and_credits_pages(user: User) -> None:
    await user.open('/terms')
    await user.should_see('Guidance, not a guarantee')
    await user.open('/privacy')
    await user.should_see('What Rukh never stores')
    await user.open('/credits')
    await user.should_see('O*NET® is a trademark of USDOL/ETA')


async def test_admin_sections_open_for_administrators(user: User) -> None:
    account.prepare_database()
    account.create_demo_account('demo-password-1')
    account.create_demo_admin('demo-password-1')
    contact.send('Sara Ahmed', 'sara@example.com', 'partnership', 'We would like to use Rukh with 400 students.')
    await user.open('/signin')
    user.find(marker='email').type(account.DEMO_ADMIN_EMAIL)
    user.find(marker='password').type('demo-password-1').trigger('keydown.enter')
    await user.should_see('Needs attention')
    await user.should_see('Admin Console · Changes are recorded in the Audit Log')
    await user.open('/')
    await user.should_see('Needs attention')
    await user.open('/admin')
    await user.should_see('1 new message')
    await user.open('/admin?section=users')
    await user.should_see('Muaz Rajput')
    await user.should_see('cannot open a student’s resume, documents, chats or test answers')
    await user.open('/admin?section=messages')
    await user.should_see('We would like to use Rukh with 400 students.')
    user.find('Mark as Done').click()
    await user.should_see('Mark as New')
    await user.open('/admin?section=careers')
    await user.should_see('AI and computing (61)')
    await user.should_see('Forward Deployed Engineer')
    await user.open('/admin?section=scholarships')
    await user.should_see('Stipendium Hungaricum')
    await user.open('/admin?section=questions')
    await user.should_see('Questions in the bank')
    await user.open('/admin?section=reports')
    await user.should_see('Feature use')


async def test_settings_change_the_plan(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/settings?section=account')
    await user.should_see('Your Plan')
    await user.should_see('After your degree')


async def test_scholarship_fit_says_when_it_assumes_details(user: User) -> None:
    await user.open('/signin')
    user.find('Continue as Guest').click()
    await user.should_see('Welcome to Rukh')
    await user.open('/scholarships')
    await user.should_see('Until you add your details, fit assumes a final-year bachelor’s student', retries=10)
    await user.should_see('For a typical final-year student. Add your details')


async def test_version_1_practice_sessions_are_upgraded(user: User) -> None:
    from rukh.db.models import InterviewSession
    from rukh.services import interview

    user_id = demo_id()
    with session_scope() as session:
        legacy = InterviewSession(user_id=user_id, occupation_key='data-analyst', questions=[
            {'key': 'proud-project', 'kind': 'Behavioural', 'short': 'A project', 'text': 'Tell me about a project.',
             'keywords': ['project'], 'example': ''}])
        session.add(legacy)
        session.flush()
        legacy_id = legacy.id
    assert legacy_id is not None
    interview.submit(user_id, legacy_id, 0, 'During my final year project I cleaned 300 rows of data with SQL and '
                                            'built a dashboard, which saved the office two hours a week.')
    interview.end_session(user_id, legacy_id)
    account.prepare_database()
    report = next(r for r in interview.past_reports(user_id) if r.id == legacy_id)
    assert report.role == 'Data Analyst' and report.count == 1 and report.overall is not None
    await user.open('/signin')
    user.find(marker='email').type(account.DEMO_EMAIL)
    user.find(marker='password').type('demo-password-1').trigger('keydown.enter')
    await user.should_see(marker='home-profile')
    await user.open(f'/interview?report={legacy_id}')
    await user.should_see('Interview Report')
    await user.should_see('Data Analyst · Practice')
