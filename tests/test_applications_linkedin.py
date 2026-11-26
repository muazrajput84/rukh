"""Get Hired: the Applications board and the LinkedIn tab of Resume (services and simulated-user checks)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from nicegui.testing import User
from sqlmodel import select

from conftest import make_ayesha
from rukh.db.engine import session_scope
from rukh.db.models import LinkedInCheck, UsageEvent
from rukh.db.models import User as Account
from rukh.services import account, applications, auth, linkedin
from rukh.services import resume as resume_service
from test_ui import sign_in_demo

DAY = date(2026, 10, 2)


def _ayesha_id() -> int:
    user = make_ayesha()
    assert isinstance(user, Account) and user.id is not None
    return user.id


def _demo_id() -> int:
    with session_scope() as session:
        user_id = session.exec(select(Account.id).where(Account.email == account.DEMO_EMAIL)).one()
    assert user_id is not None
    return user_id


def _usage(kind: str) -> int:
    with session_scope() as session:
        return len(session.exec(select(UsageEvent).where(UsageEvent.kind == kind)).all())


# Applications


def test_stage_moves_follow_the_board_order() -> None:
    user_id = _ayesha_id()
    item = applications.add(user_id, role='Data Analyst Intern', organisation='Ravi Insights · Lahore',
                            occupation_key='data-analyst')
    assert item.stage == 'saved' and item.applied_on is None and item.next_stage == 'applied'
    item = applications.advance(user_id, item.id)
    assert item.stage == 'applied' and item.applied_on == applications.today()
    assert applications.advance(user_id, item.id).stage == 'interview'
    item = applications.advance(user_id, item.id)
    assert item.stage == 'offer' and item.next_stage is None
    with pytest.raises(applications.ApplicationError):
        applications.advance(user_id, item.id)
    assert applications.close(user_id, item.id).stage == 'closed'
    assert applications.reopen(user_id, item.id).stage == 'applied'
    counts = applications.stage_counts(user_id)
    assert counts == {'saved': 0, 'applied': 1, 'interview': 0, 'offer': 0, 'closed': 0}


def test_stats_count_waiting_interviews_and_follow_ups_due() -> None:
    user_id = _ayesha_id()
    applications.add(user_id, role='Saved role', next_date=DAY + timedelta(days=3))
    applications.add(user_id, role='Due today', stage='applied', applied_on='2026-09-12', next_date=DAY)
    applications.add(user_id, role='Overdue', stage='applied', applied_on='2026-09-15', next_date='2026-09-28')
    applications.add(user_id, role='Interview', stage='interview', next_date=DAY + timedelta(days=5))
    applications.add(user_id, role='Closed and old', stage='closed', next_date='2026-09-01')
    stats = applications.stats(user_id, on=DAY)
    assert (stats.active, stats.waiting, stats.interviews, stats.follow_up_due) == (4, 2, 1, 2)
    assert applications.stats(user_id, on=DAY - timedelta(days=4)).follow_up_due == 1
    counts = applications.stage_counts(user_id)
    assert set(counts) == set(applications.STAGES) and sum(counts.values()) == 5


def test_links_must_be_web_addresses() -> None:
    assert applications.clean_link('') == ''
    assert applications.clean_link(' https://jobs.example.com/ai-intern ') == 'https://jobs.example.com/ai-intern'
    assert applications.clean_link('http://example.com') == 'http://example.com'
    assert applications.clean_link('www.example.com/jobs/1') == 'https://www.example.com/jobs/1'
    for bad in ('ftp://example.com/file', 'javascript:alert(1)', 'not a link', 'https://localhost', 'mailto:hr@x.pk',
                'https://user@example.com', 'http://example.com:99999'):
        with pytest.raises(applications.ApplicationError):
            applications.clean_link(bad)
    user_id = _ayesha_id()
    with pytest.raises(applications.ApplicationError, match='http'):
        applications.add(user_id, role='Analyst', link='ftp://example.com')
    with pytest.raises(applications.ApplicationError, match='career'):
        applications.add(user_id, role='Analyst', occupation_key='astronaut')
    with pytest.raises(applications.ApplicationError, match='role'):
        applications.add(user_id, role=' ')
    with pytest.raises(applications.ApplicationError, match='date'):
        applications.add(user_id, role='Analyst', next_date='next week')
    assert applications.list_applications(user_id) == []


def test_edit_delete_and_other_people_cannot_touch_an_application() -> None:
    user_id = _ayesha_id()
    item = applications.add(user_id, role='Junior Analyst', link='https://jobs.example.com/1')
    changed = applications.update(user_id, item.id, role='Junior Data Analyst', organisation='Indus Data',
                                  stage='interview', next_step='Prepare a case study', next_date='2026-10-09',
                                  notes='Ask about training')
    assert changed.role == 'Junior Data Analyst' and changed.link == '' and changed.applied_on is not None
    assert changed.next_date == date(2026, 10, 9) and changed.notes == 'Ask about training'
    other = auth.create_account('Bilal Ahmed', 'bilal@example.com', 'long-password-1', adult=True,
                                        terms=True)
    assert other.id is not None
    with pytest.raises(applications.ApplicationError):
        applications.move(other.id, item.id, 'closed')
    assert not applications.delete(other.id, item.id)
    assert applications.get(other.id, item.id) is None
    assert applications.delete(user_id, item.id)
    assert applications.list_applications(user_id) == []


def test_applications_demo_and_export() -> None:
    account.prepare_database()
    account.create_demo_account('demo-password-1')
    user_id = _demo_id()
    assert applications.stage_counts(user_id) == {'saved': 3, 'applied': 2, 'interview': 1, 'offer': 0, 'closed': 0}
    assert applications.stats(user_id).follow_up_due == 1
    items = applications.list_applications(user_id)
    assert all(a.created_at.year == 2026 and a.created_at.month == 9 for a in items)
    assert all(a.applied_on is None or (a.applied_on.year, a.applied_on.month) == (2026, 9) for a in items)
    assert all(a.next_step for a in items)
    exported = applications.export(user_id)['job_applications']
    assert len(exported) == 6 and {'role', 'organisation', 'stage', 'next_step', 'next_date'} <= set(exported[0])


# LinkedIn rules


def test_rule_one_headline_names_the_job() -> None:
    account.prepare_database()
    assert linkedin.rule_headline('', 'AI Engineer').points == 0
    general = linkedin.rule_headline('Student at a university in Multan', 'AI Engineer', 'Aspiring AI Engineer')
    assert not general.passed and general.points == 5 and general.suggest == 'Aspiring AI Engineer'
    assert linkedin.rule_headline('Aspiring AI Engineer | Python, PyTorch', 'AI Engineer').passed
    other = linkedin.rule_headline('Web Developer | React', 'AI Engineer')
    assert not other.passed and other.points == 15 and other.tone == 'info'
    assert linkedin.rule_headline('Coffee lover and dreamer', 'AI Engineer').points == 10


def test_rule_two_keeps_contact_details_out_of_about() -> None:
    clean = linkedin.rule_contact('I build chatbots in Python.')
    assert clean.passed
    phone = linkedin.rule_contact('Contact me at 0300 1234567.')
    assert not phone.passed and phone.points == 10 and phone.title == 'Phone number in your About section'
    email = linkedin.rule_contact('Write to muaz.personal@gmail.com')
    assert email.points == 10 and 'Email' in email.title
    assert linkedin.rule_contact('Call +92 300 1234567 or mail me@example.com').points == 0
    identity = linkedin.rule_contact('My CNIC is 36302-1234567-1')
    assert identity.points == 0 and 'ID number' in identity.title


def test_rule_three_wants_a_long_specific_about() -> None:
    account.prepare_database()
    weak = linkedin.rule_about('I am a hardworking and passionate student. I like data and want to learn and grow.')
    assert not weak.passed and weak.tone == 'warn'
    assert weak.title == 'About section is short and generic'
    assert '“Passionate”' in weak.text or '“Hardworking”' in weak.text
    strong = linkedin.rule_about(linkedin.DEMO_FIELDS['about'])
    assert strong.passed and strong.points == 20
    assert linkedin.rule_about('').points == 0


def test_rule_four_compares_dates_with_the_resume() -> None:
    no_resume = linkedin.rule_dates('Intern · Jun 2026 to Aug 2026', None)
    assert no_resume.passed and no_resume.tone == 'note' and 'could not compare' in no_resume.text
    resume = {'experience': [{'role': 'Data Intern', 'start': 'Jun 2025', 'end': 'Aug 2025'}]}
    assert linkedin.rule_dates('Data Intern · Jun 2025 to Aug 2025. Built reports.', resume).passed
    months = linkedin.rule_dates('Data Intern · Jul 2025 to Aug 2025', resume)
    assert not months.passed and months.points == 15 and 'Jun 2025' in months.text
    years = linkedin.rule_dates('Data Intern · 2026', resume)
    assert years.points == 5 and years.title == 'Dates differ from your resume'
    assert linkedin.rule_dates('Data Intern at a bank', resume).points == 10


def test_rule_five_wants_action_verbs_and_numbers() -> None:
    assert linkedin.rule_work('').points == 0
    assert linkedin.rule_work('Built a dashboard used by 300 students. Jun 2026 to Aug 2026').passed
    assert linkedin.rule_work('Built a dashboard for the sales team.').points == 12
    # Years and month-year dates do not count as results.
    assert linkedin.rule_work('Responsible for reports, Jun 2026 to Aug 2026').points == 5


def test_keywords_use_the_top_ten_skills_of_the_career() -> None:
    account.prepare_database()
    found = linkedin.keywords('Python, PyTorch, Git and Docker. Built a RAG chatbot with LangChain.', 'ai-engineer')
    assert len(found) == 10
    by_key = {k.key: k.found for k in found}
    assert by_key['python'] and by_key['pytorch'] and by_key['git'] and by_key['docker'] and by_key['rag']
    assert not by_key['mlops']
    assert linkedin.keywords('anything', 'not-a-career') == []


def test_suggested_headline_uses_real_facts() -> None:
    user_id = _ayesha_id()
    headline = linkedin.suggest_headline(user_id, 'data-analyst')
    assert headline.startswith('Aspiring Data Analyst | ')
    assert headline.endswith('| BS Computer Science, USP Multan')
    assert linkedin.short_institution('Bahauddin Zakariya University, Multan') == 'BZU Multan'
    assert linkedin.short_institution('LUMS') == 'LUMS'
    assert linkedin.short_label('Large language models (LLMs)') == 'LLMs'


def test_check_is_saved_and_latest_returns_it() -> None:
    user_id = _ayesha_id()
    assert linkedin.latest(user_id) is None
    with pytest.raises(linkedin.LinkedInError):
        linkedin.check(user_id, headline='Data Analyst', occupation_key='astronaut')
    with pytest.raises(linkedin.LinkedInError):
        linkedin.check(user_id, occupation_key='data-analyst')
    first = linkedin.check(user_id, headline='Student at USP Multan',
                           about='Passionate student. Call 0300 1234567. CNIC 36302-1234567-1',
                           experience='Data Intern · Jun 2025 to Aug 2025. Built SQL reports for 4 managers.',
                           skills='SQL, Excel', occupation_key='data-analyst')
    assert first.total == 5 and first.score == sum(r.points for r in first.rules)
    assert first.issues[0] == 'Headline is too general' and 'ID number in your About section' in first.issues
    second = linkedin.check(user_id, headline='Aspiring Data Analyst | SQL, Excel', about=linkedin.DEMO_FIELDS['about'],
                            experience='Data Intern · Jun 2025 to Aug 2025. Built SQL reports for 4 managers.',
                            occupation_key='data-analyst')
    latest = linkedin.latest(user_id)
    assert latest is not None
    assert (latest.score, latest.passed, latest.occupation_key) == (second.score, second.passed, 'data-analyst')
    assert latest.issues == [r.title for r in latest.rules if not r.passed]
    with session_scope() as session:
        rows = session.exec(select(LinkedInCheck).where(LinkedInCheck.user_id == user_id)).all()
    assert len(rows) == 1
    # The resume is used once it has dated experience.
    data, _, _ = resume_service.get(user_id)
    data['experience'] = [{'role': 'Data Intern', 'org': 'Bank', 'start': 'Jun 2024', 'end': 'Aug 2024',
                           'bullets': ['Built reports']}]
    resume_service.save(user_id, data)
    third = linkedin.check(user_id, headline='Aspiring Data Analyst', experience='Data Intern · Jun 2025 to Aug 2025',
                           occupation_key='data-analyst')
    assert 'Dates differ from your resume' in third.issues


def test_identity_numbers_are_never_stored() -> None:
    user_id = _ayesha_id()
    linkedin.check(user_id, about='My CNIC is 36302-1234567-1.', occupation_key='data-analyst')
    latest = linkedin.latest(user_id)
    assert latest is not None and '36302' not in latest.fields['about']
    assert '36302' not in str(linkedin.export(user_id))


def test_linkedin_demo_and_export() -> None:
    account.prepare_database()
    account.create_demo_account('demo-password-1')
    user_id = _demo_id()
    check = linkedin.latest(user_id)
    assert check is not None and check.occupation_key == 'ai-engineer'
    assert 3 <= check.passed <= 4 and check.issues[0] == 'Headline is too general'
    text = ' '.join(check.fields.values())
    assert 'Muaz' not in text or 'Rajput' not in text
    assert linkedin.rule_contact(check.fields['about']).passed
    exported = linkedin.export(user_id)['linkedin_check']
    assert exported['score'] == check.score and len(exported['rules']) == 5
    assert linkedin.export(_ayesha_id())['linkedin_check'] is None


# Simulated users


async def test_applications_board_moves_a_card(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/applications')
    await user.should_see('Waiting for a reply')
    for lane in ('Saved', 'Applied', 'Interview', 'Offer', 'Closed'):
        await user.should_see(lane)
    await user.should_see('Rukh never applies or contacts employers for you.')
    await user.should_see('Offers you receive appear here.')
    user_id = _demo_id()
    saved = applications.board(user_id)['saved'][0]
    user.find(marker=f'move-{saved.id}').click()
    await user.should_see('Moved to Applied')
    assert applications.get(user_id, saved.id).stage == 'applied'  # type: ignore[union-attr]
    user.find(marker=f'close-{saved.id}').click()
    await user.should_see('Moved to Closed')
    user.find(marker=f'delete-{saved.id}').click()
    user.find(marker='confirm-delete-application').click()
    await user.should_see('Application deleted')
    assert applications.get(user_id, saved.id) is None


async def test_add_application_checks_the_link_then_saves(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/applications')
    user.find(marker='add-application').click()
    user.find(marker='app-role').type('Junior ML Engineer')
    user.find(marker='app-org').type('Kohsar Robotics · Islamabad')
    user.find(marker='app-link').type('ftp://example.com/job')
    user.find(marker='app-save').click()
    await user.should_see('Enter a web address that starts with http:// or https://, or leave it empty.')
    user.find(marker='app-link').clear().type('https://jobs.example.com/kohsar/ml')
    user.find(marker='app-save').click()
    await user.should_see('Added Junior ML Engineer to Saved')
    assert _usage('applications.added') == 1
    assert any(a.role == 'Junior ML Engineer' for a in applications.list_applications(_demo_id()))


async def test_linkedin_tab_shows_the_saved_check_and_checks_again(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/resume?tab=linkedin')
    saved = linkedin.latest(_demo_id())
    assert saved is not None
    await user.should_see(f'Profile check: {saved.score} of 100')
    await user.should_see('Headline is too general')
    await user.should_see('Keywords for AI Engineer')
    await user.should_see('Rukh is not affiliated with LinkedIn.')
    suggestion = saved.rules[0].suggest
    user.find(marker='li-headline').clear().type(suggestion)
    user.find(marker='li-check').click()
    await user.should_see('Profile check: 100 of 100')
    assert _usage('linkedin.checked') == 1
    latest = linkedin.latest(_demo_id())
    assert latest is not None and latest.score == 100 and latest.issues == []


async def test_resume_tabs_switch_between_editor_templates_and_linkedin(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/resume')
    await user.should_see(marker='section-contact')
    user.find(marker='tab-templates').click()
    await user.should_see('Use Classic')
    user.find(marker='template-classic').click()
    await user.should_see('Classic template in use')
    assert resume_service.get(_demo_id())[1] == 'classic'
    user.find(marker='tab-linkedin').click()
    await user.should_see('Paste your profile text')
    user.find(marker='tab-editor').click()
    await user.should_see('Export PDF')
