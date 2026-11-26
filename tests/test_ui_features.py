"""Simulated-user checks of the career and job-readiness pages."""

from __future__ import annotations

from nicegui.testing import User
from sqlmodel import select

from rukh.db.engine import session_scope
from rukh.db.models import User as Account
from rukh.services import account, admin, roadmap
from test_features import JOB_POST
from test_ui import sign_in_ayesha, sign_in_demo


async def test_explore_filters_and_saves_a_career(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/explore')
    await user.should_see('Explore Careers')
    user.find(marker='explore-query').type('pharma')
    await user.should_see('Pharmacist')
    user.find(marker='save-career').click()
    await user.should_see('Saved (1)')


async def test_roadmap_tick_adds_the_skill(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/roadmap')
    await user.should_see('Portfolio Project Ideas')
    await user.should_see('Job Ready')
    with session_scope() as session:
        user_id = session.exec(select(Account.id).where(Account.email == account.DEMO_EMAIL)).one()
    assert user_id is not None
    plan = roadmap.build(user_id)
    assert plan is not None
    task = plan.stages[0].tasks[0]
    user.find(marker=f'task-{task.key}').click()
    await user.should_see(f'Added {task.title} to your profile')


async def test_ats_check_and_fix_in_resume(user: User) -> None:
    await sign_in_ayesha(user)
    await user.open('/ats')
    await user.should_see('Your result appears here')
    user.find(marker='job-title').type('Data Analyst (Entry Level)')
    user.find(marker='job-post').type(JOB_POST)
    user.find(marker='check-resume').click()
    await user.should_see('Missing Keywords')
    await user.should_see('Fix These First')
    await user.open('/resume?add=Power BI,Data modelling')
    await user.should_see('Keywords from your ATS check')
    user.find('Power BI').click()
    await user.should_see('Added Power BI to Skills')


async def test_resume_improves_a_bullet(user: User) -> None:
    await sign_in_ayesha(user)
    await user.open('/resume?section=experience')
    await user.should_see('No experience yet.')
    user.find('Add Experience').click()
    await user.should_see(marker='experience-0-bullet-0')
    user.find(marker='experience-0-bullet-0').type('worked on sales data for the shop')
    user.find('Improve').click()
    await user.should_see('Handled sales data for the shop, ')
    await user.should_see('[result with a number]')


async def test_cover_letter_draft(user: User) -> None:
    await sign_in_ayesha(user)
    await user.open('/cover-letter')
    await user.should_see('Your draft appears here')
    user.find(marker='cover-title').type('Data Analyst')
    user.find(marker='cover-company').type('Systems Limited')
    user.find(marker='cover-draft').click()
    await user.should_see('[One sentence on why this company]')
    await user.should_see('gaps to fill')


async def test_interview_answer_gets_rubric_feedback(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/interview')
    await user.should_see('Fair questions only')
    user.find(marker='start-interview').click()
    await user.should_see('Question 1 of 8')
    user.find(marker='answer').type(
        'During my final year project I built a dashboard for the exams office. My task was to show pass rates. '
        'First I cleaned five years of results and removed 320 duplicate rows, then I wrote SQL queries. As a '
        'result the office now finds falling subjects in minutes.')
    user.find(marker='send-answer').click()
    await user.should_see('Question 2 of 8')
    user.find(marker='end-interview').click()
    await user.should_see('Question by question')
    await user.should_see('Technical accuracy')


async def test_ask_rukh_answers_with_sources(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/assistant')
    await user.should_see(marker='chat-welcome')
    user.find(marker='ask-input').type('Is data analysis a good fit for me?').trigger('keydown.enter')
    await user.should_see(marker='bot-answer')
    await user.should_see('Your matches')
    await user.should_see('See Match Details')


async def test_admin_console_is_only_for_administrators(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/admin')
    await user.should_see(marker='home-profile')
    admin.make_admin(account.DEMO_EMAIL)
    await user.open('/admin?section=resources')
    await user.should_see('Learning Resources')
    await user.should_see('Check All Links')
    await user.open('/admin?section=audit')
    await user.should_see('admin.granted')


async def test_privacy_settings_show_ask_rukh_controls(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/settings?section=privacy')
    await user.should_see('Remove personal details')
    await user.should_see('Save chat history')
    await user.should_see('0 saved chats.')


async def test_cv_upload_offers_the_skills_it_found(user: User) -> None:
    from nicegui import ui
    from nicegui.elements.upload_files import SmallFileUpload

    from rukh.services import documents

    await sign_in_demo(user)
    await user.open('/profile')
    await user.should_see('Upload your CV and Rukh finds the skills')
    blocks = [documents.Block('title', 'Ayesha Khan'), documents.Block('para', 'Skills: Power BI, AutoCAD, Python')]
    data = documents.to_docx(blocks)
    button = next(iter(user.find(marker='upload-cv').elements))
    upload = next(e for e in button.parent_slot.children if isinstance(e, ui.upload))  # type: ignore[union-attr]
    docx = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    await upload.handle_uploads([SmallFileUpload('ayesha_cv.docx', docx, data)])
    await user.should_see('Skills Found in Your CV')
    await user.should_see('Power BI')
    user.find(marker='cv-add').click()
    await user.should_see('from your CV')
    await user.should_see('ayesha_cv.docx')
