"""Services behind Explore, Roadmap, Resume, ATS Check, Cover Letter, Interview Practice, Ask Rukh and Admin."""

from __future__ import annotations

import pytest
from sqlmodel import select

from conftest import make_ayesha
from rukh.db.engine import session_scope
from rukh.db.models import ChatMessage, InterviewAnswer, UserSkill
from rukh.services import (
    account,
    admin,
    assistant,
    ats,
    auth,
    careers,
    cover,
    documents,
    interview,
    knowledge,
    profiles,
    providers,
    readiness,
    resume,
    roadmap,
)
from rukh.services.redact import redact

pytestmark = pytest.mark.usefixtures('db')

JOB_POST = """Data Analyst (Entry Level)

We are looking for a data analyst to turn sales and customer data into clear reports. You will write SQL
queries, build dashboards in Power BI and present findings to business teams.

Requirements
- SQL and Microsoft Excel
- Power BI or a similar BI tool
- Basic statistics and data modelling
- Experience with A/B testing is a plus
- Clear stakeholder communication
- Bachelor's degree in computer science, statistics or a related field
"""


def demo() -> int:
    user = make_ayesha()
    assert user.id is not None
    return user.id


# Explore


def test_explore_filters_sorts_and_saves() -> None:
    user_id = demo()
    rows = careers.explore(user_id)
    assert rows[0].occupation.key == 'data-analyst'
    assert all(r.score is not None for r in rows)
    health = careers.explore(user_id, field='Health', sort='az')
    assert health and all(r.occupation.field == 'Health' for r in health)
    assert [r.occupation.title for r in health] == sorted(r.occupation.title for r in health)
    assert careers.explore(user_id, query='pharma')[0].occupation.key == 'pharmacist'
    careers.set_saved(user_id, 'data-scientist', True)
    careers.set_saved(user_id, 'data-scientist', True)
    assert [r.occupation.key for r in careers.explore(user_id, saved_only=True)] == ['data-scientist']
    careers.set_saved(user_id, 'data-scientist', False)
    assert careers.saved_keys(user_id) == set()


def test_related_careers_and_compare() -> None:
    user_id = demo()
    related = [o.key for o in careers.related('data-analyst')]
    assert 'data-scientist' in related and 'data-analyst' not in related
    columns = careers.compare(user_id, ['data-analyst', 'data-scientist', 'accountant', 'pharmacist'])
    assert [c.occupation.key for c in columns] == ['data-analyst', 'data-scientist', 'accountant']


# Roadmap


def test_roadmap_plans_missing_skills_and_job_ready_steps() -> None:
    user_id = demo()
    plan = roadmap.build(user_id)
    assert plan is not None and plan.occupation.key == 'data-analyst'
    assert [s.key for s in plan.stages] == ['core', 'extra', 'ready']
    core = plan.stages[0].tasks
    assert core and all(t.kind == 'learn' and not t.done for t in core)
    assert sum(1 for t in plan.tasks if t.best_next) == 1
    assert plan.weeks_left >= 1 and plan.percent == 0
    assert all(r.url.startswith('https://') for t in plan.tasks for r in t.resources)


def test_ticking_a_skill_adds_it_to_the_profile_and_unticking_removes_it() -> None:
    user_id = demo()
    plan = roadmap.build(user_id)
    assert plan is not None
    task = plan.stages[0].tasks[0]
    roadmap.set_task(user_id, 'data-analyst', task.key, True)
    assert task.skill_key in {s.key for s in profiles.list_skills(user_id)}
    after = roadmap.build(user_id)
    assert after is not None and after.done == 1
    assert any(t.key == task.key and t.done for t in after.tasks)
    roadmap.set_task(user_id, 'data-analyst', task.key, False)
    with session_scope() as session:
        sources = session.exec(select(UserSkill.source).where(UserSkill.user_id == user_id)).all()
    assert 'roadmap' not in sources


def test_projects_hours_and_pdf_export() -> None:
    user_id = demo()
    plan = roadmap.build(user_id)
    assert plan is not None and plan.projects
    idea = plan.projects[0]
    roadmap.set_project(user_id, 'data-analyst', idea.key, added=True, done=True)
    roadmap.set_weekly_hours(user_id, 12)
    after = roadmap.build(user_id)
    assert after is not None and after.weekly_hours == 12
    assert after.projects[0].done
    assert next(t for t in after.tasks if t.key == 'ready:project').done
    pdf = documents.to_pdf(roadmap.pdf_blocks(after), 'report', 'Roadmap')
    assert pdf.startswith(b'%PDF') and documents.page_count(pdf) >= 1


# Resume, CV and ATS


def test_resume_is_prefilled_saved_and_exported() -> None:
    user_id = demo()
    data, template, saved = resume.get(user_id)
    assert not saved and template == 'classic'
    assert data['contact']['name'] == 'Ayesha Khan'
    assert 'Python' in data['skills'] and len(data['education']) == 2
    assert '[number]' in data['summary']
    assert not resume.section_status(data)['summary']
    data['experience'] = [{'role': 'Data Intern', 'org': 'Retail team, Multan', 'start': 'Jun 2025',
                           'end': 'Aug 2025', 'bullets': ['Cleaned 12 monthly sales files with SQL']}]
    resume.save(user_id, data, 'modern')
    data, template, saved = resume.get(user_id)
    assert saved and template == 'modern' and resume.section_status(data)['experience']
    pdf, pdf_name = resume.export(user_id, 'pdf')
    docx, docx_name = resume.export(user_id, 'docx')
    assert pdf.startswith(b'%PDF') and pdf_name == 'Ayesha_Khan_Resume.pdf'
    assert docx.startswith(b'PK') and docx_name.endswith('.docx')
    assert documents.extract_text('r.pdf', pdf).text.count('Data Intern') == 1
    assert 'Data Intern' in documents.extract_text('r.docx', docx).text


def test_resume_input_is_sanitised() -> None:
    clean = resume.sanitise({'contact': {'name': '  Sara   Ahmed ', 'evil': 'x'}, 'skills': ['SQL', '', 'x' * 99],
                             'experience': [{'role': 'A', 'bullets': ['one', '', 'two']}] * 20})
    assert clean['contact']['name'] == 'Sara Ahmed' and 'evil' not in clean['contact']
    assert clean['skills'] == ['SQL', 'x' * 60]
    assert len(clean['experience']) == resume.MAX_ITEMS
    assert clean['experience'][0]['bullets'] == ['one', 'two']


def test_bullet_improver_never_invents_numbers() -> None:
    assert resume.improve_bullet('I worked on sales data for the shop') == \
        'Handled sales data for the shop, [result with a number]'
    assert resume.improve_bullet('Reduced report time by 30%.') == 'Reduced report time by 30%'


def test_cv_upload_finds_skills_and_rejects_wrong_files() -> None:
    user_id = demo()
    blocks = [documents.Block('title', 'Bilal Raza'), documents.Block('heading', 'Skills'),
              documents.Block('para', 'Python, Power BI, AutoCAD and teamwork')]
    view = resume.store_upload(user_id, 'C:\\Users\\bilal\\cv.docx', documents.to_docx(blocks))
    assert view.filename == 'cv.docx'
    assert {'python', 'power-bi', 'autocad', 'teamwork'} <= set(view.skills_found)
    assert resume.get_upload(user_id) is not None
    with pytest.raises(documents.DocumentError, match='does not look like a PDF'):
        resume.store_upload(user_id, 'cv.pdf', b'PK not a pdf')
    with pytest.raises(documents.DocumentError, match='PDF or DOCX'):
        resume.store_upload(user_id, 'cv.txt', b'hello')
    resume.remove_upload(user_id)
    assert resume.get_upload(user_id) is None


def test_ats_check_scores_six_rules_and_suggests_fixes() -> None:
    user_id = demo()
    report = ats.run_check(user_id, resume.plain_text(user_id), JOB_POST, 'Data Analyst (Entry Level)')
    assert [p.key for p in report.parts] == ['keywords', 'format', 'sections', 'relevance', 'title', 'results']
    assert sum(p.out_of for p in report.parts) == 100
    assert 0 <= report.score <= 100 and report.potential >= report.score
    assert 'Power BI' in report.missing and 'SQL' in report.matched
    assert report.fixes and report.fixes[0].priority == 'High'
    saved = ats.latest(user_id)
    assert saved is not None and saved[0].score == report.score and saved[2] == 'Data Analyst (Entry Level)'
    short = ats.analyse('Skills\nSQL', 'SQL analyst needed', 'Analyst')
    assert short.warnings and short.score < report.score


# Cover letter and interview


def test_cover_letter_uses_resume_facts_and_marks_gaps() -> None:
    user_id = demo()
    data, _, _ = resume.get(user_id)
    data['experience'] = [{'role': 'Data Intern', 'org': 'Retail team', 'start': '', 'end': '',
                           'bullets': ['Cleaned and merged monthly sales files with SQL']}]
    resume.save(user_id, data)
    ats.run_check(user_id, resume.plain_text(user_id), JOB_POST, 'Data Analyst')
    draft = cover.draft_for_user(user_id, job_title='Data Analyst', company='', tone='formal', length='short')
    assert 'Dear Hiring Manager,' in draft.text
    assert 'cleaned and merged monthly sales files with SQL' in draft.text
    assert '[Company]' in draft.text and cover.WHY_GAP in draft.text and draft.gaps == 2
    friendly = cover.draft(data, job_title='Data Analyst', company='Systems Limited', tone='friendly')
    assert friendly.text.startswith('Dear Systems Limited team,')
    letter = cover.latest(user_id)
    assert letter is not None and letter.id is not None
    edited = cover.save_text(user_id, letter.id, 'Dear team,\n\nMy own words.')
    assert edited is not None and edited.gaps == 0
    assert cover.save_text(user_id + 99, letter.id, 'x') is None
    pdf, name = cover.export(edited.text, 'pdf')
    assert pdf.startswith(b'%PDF') and name == 'Cover_Letter.pdf'


def test_interview_session_scores_answers_with_the_rubric() -> None:
    user_id = demo()
    session = interview.current_session(user_id, 'data-analyst')
    assert len(session.questions) == 5 and session.answered == 0
    short = interview.submit(user_id, session.id, 0, 'I did a project.')
    assert short.overall == 1.0
    good = interview.submit(user_id, session.id, 0, (
        'During my final year project I built a dashboard for the exams office. My task was to show pass rates. '
        'First I cleaned five years of results in pandas and removed 320 duplicate rows, then I wrote SQL queries. '
        'As a result the office now finds falling subjects in minutes instead of two days.'))
    assert good.overall >= 4 and set(good.scores) == set(interview.CRITERIA)
    again = interview.current_session(user_id, 'data-analyst')
    assert again.id == session.id and again.answered == 1
    with session_scope() as db_session:
        assert len(db_session.exec(select(InterviewAnswer)).all()) == 1
    interview.end_session(user_id, session.id)
    assert interview.current_session(user_id, 'data-analyst').id != session.id
    assert interview.average_score(user_id) == good.overall
    with pytest.raises(ValueError):
        interview.submit(user_id + 99, session.id, 1, 'x')


def test_readiness_combines_skills_resume_and_interviews() -> None:
    user_id = demo()
    first = readiness.readiness(user_id)
    assert first is not None and first.career == 'Data Analyst'
    assert first.missing == ['resume', 'interview']
    ats.run_check(user_id, resume.plain_text(user_id), JOB_POST, 'Data Analyst')
    second = readiness.readiness(user_id)
    assert second is not None and second.missing == ['interview']


# Ask Rukh


def test_personal_details_are_removed_before_cloud_calls() -> None:
    result = redact('My name is Ayesha Khan, email ayesha.khan@example.com, phone 0300-1234567, '
                    'CNIC 36302-1234567-1, see linkedin.com/in/ayesha. Ayesha likes SQL.', ['Ayesha Khan'])
    for secret in ('ayesha.khan@example.com', '0300-1234567', '36302-1234567-1', 'linkedin.com/in/ayesha', 'Ayesha'):
        assert secret not in result.text
    assert 'SQL' in result.text and result.count >= 5


def test_retrieval_finds_careers_and_help_articles() -> None:
    demo()
    docs = knowledge.retrieve('what does a pharmacist do', [], limit=3)
    assert docs[0].id == 'career:pharmacist'
    assert any(d.id == 'help:internships-pakistan' for d in knowledge.retrieve('paid internship in Lahore', []))
    assert knowledge.mentioned_careers('data scientist or data analyst?') == ['data-scientist', 'data-analyst']


async def test_builtin_answers_cite_sources_without_any_ai_service() -> None:
    user_id = demo()
    reply = await assistant.answer(user_id, 'Is data analysis a good fit for me?')
    assert reply.provider == 'builtin'
    assert '[1]' in reply.text and reply.sources[0].id == 'you:matches'
    assert reply.action == ('See Match Details', '/matches')
    learn = await assistant.answer(user_id, 'What should I learn first?')
    assert learn.sources[0].id == 'you:roadmap' and 'weeks' in learn.text
    compare = await assistant.answer(user_id, 'Compare data analyst and data scientist')
    assert {d.id for d in compare.sources} == {'career:data-analyst', 'career:data-scientist'}
    unknown = await assistant.answer(user_id, 'xyzzy plugh')
    assert unknown.text


async def test_profile_is_left_out_when_the_student_says_so() -> None:
    user_id = demo()
    profiles.update_ai(user_id, use_profile=False)
    reply = await assistant.answer(user_id, 'Is data analysis a good fit for me?')
    assert all(not d.id.startswith('you:') for d in reply.sources)


async def test_local_only_skips_cloud_providers(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    async def fake(client: object, system: str, messages: list) -> str:
        calls.append('groq')
        return 'From the cloud [1]'

    monkeypatch.setitem(providers.CALLS, 'groq', fake)
    monkeypatch.setattr(providers, 'configured', lambda key: True)
    user_id = demo()
    profiles.update_ai(user_id, local_only=True)
    monkeypatch.setitem(providers.CALLS, 'ollama', _unreachable)
    reply = await assistant.answer(user_id, 'What should I learn first?')
    assert calls == [] and reply.provider == 'builtin'
    profiles.update_ai(user_id, local_only=False)
    reply = await assistant.answer(user_id, 'My email is ayesha.khan@example.com. What should I learn first?')
    assert calls == ['groq'] and reply.provider == 'groq' and reply.text == 'From the cloud [1]'


async def _unreachable(client: object, system: str, messages: list) -> str:
    raise providers.ProviderError('not running')


async def test_cloud_calls_never_contain_personal_details(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    async def fake(client: object, system: str, messages: list) -> str:
        seen.extend(m['content'] for m in messages)
        return 'Answer [1]'

    monkeypatch.setitem(providers.CALLS, 'groq', fake)
    monkeypatch.setattr(providers, 'configured', lambda key: True)
    user_id = demo()
    await assistant.answer(user_id, 'I am Ayesha Khan, call me on 0300 1234567. What should I learn first?',
                           [assistant.Turn('user', 'my email is ayesha.khan@example.com')])
    joined = '\n'.join(seen)
    assert 'Ayesha' not in joined and '0300 1234567' not in joined and 'ayesha.khan@example.com' not in joined


def test_chat_threads_votes_reports_and_retention() -> None:
    user_id = demo()
    reply = assistant.Reply('Answer [1]', [knowledge.career_document('data-analyst')], 'builtin',
                            action=('Open Roadmap', '/roadmap'))
    thread_id = assistant.save_exchange(user_id, None, 'What next?', reply)
    assert reply.id is not None
    assistant.save_exchange(user_id, thread_id, 'And then?', assistant.Reply('More', [], 'builtin'))
    threads = assistant.list_threads(user_id)
    assert len(threads) == 1 and threads[0].title == 'What next?' and threads[0].preview == 'More'
    history = assistant.messages(user_id, thread_id)
    assert [role for role, _ in history] == ['user', 'assistant', 'user', 'assistant']
    assert history[1][1].action == ('Open Roadmap', '/roadmap')
    assert history[1][1].sources[0].link == '/explore?career=data-analyst'
    assistant.vote(user_id, reply.id, 'up')
    assistant.report(user_id, reply.id, 'Out of date')
    items = admin.feedback()
    assert items[0].reported and items[0].text == 'Out of date'
    assert assistant.messages(user_id + 99, thread_id) == []
    assert assistant.cleanup_old_chats(days=30) == 0
    assert assistant.cleanup_old_chats(days=-1) == 1
    with session_scope() as session:
        assert session.exec(select(ChatMessage)).all() == []


# Admin, export and deletion


def test_admin_resources_are_validated_and_logged() -> None:
    user_id = demo()
    admin.make_admin('ayesha.khan@example.com')
    actor = auth.get_user(user_id)
    assert actor is not None and actor.is_admin
    with pytest.raises(admin.AdminError, match='https://'):
        admin.save_resource(actor, skill_key='sql', title='Lessons', provider='Site', url='http://x.org',
                            kind='course', hours=2)
    with pytest.raises(admin.AdminError, match='skill'):
        admin.save_resource(actor, skill_key='nope', title='Lessons', provider='Site', url='https://x.org',
                            kind='course', hours=2)
    row = admin.save_resource(actor, skill_key='sql', title='SQL practice', provider='Example Academy',
                              url='https://example.org/sql', kind='practice', hours=3, pakistan=True)
    assert row.key == 'admin-sql-example-academy'
    assert any(r.title == 'SQL practice' for r in roadmap.resources_for('sql', 'SQL'))
    assert row.id is not None
    admin.set_resource_active(actor, row.id, False)
    assert all(r.title != 'SQL practice' for r in roadmap.resources_for('sql', 'SQL'))
    actions = [entry.action for entry in admin.audit_log()]
    assert actions[:3] == ['resource.deactivated', 'resource.added', 'admin.granted']


def test_admin_overview_counts_real_usage() -> None:
    demo()
    admin.record('matches', 120.0)
    admin.record('matches', 480.0)
    data = admin.overview()
    assert data.accounts == 1 and data.match_lists_7d == 2
    assert data.median_ms == 300 and data.p95_ms == 480
    assert data.helpful_percent is None


def test_provider_order_keeps_builtin_last() -> None:
    providers.set_order(['ollama', 'builtin', 'groq'])
    assert providers.get_order() == ['ollama', 'groq', 'gemini', 'builtin']


def test_export_includes_every_feature_and_deletion_removes_it() -> None:
    user_id = demo()
    careers.set_saved(user_id, 'data-scientist', True)
    resume.save(user_id, resume.get(user_id)[0])
    ats.run_check(user_id, resume.plain_text(user_id), JOB_POST, 'Data Analyst')
    session = interview.current_session(user_id, 'data-analyst')
    interview.submit(user_id, session.id, 0, 'During my project I cleaned 300 rows of data with pandas and SQL.')
    assistant.save_exchange(user_id, None, 'Hello?', assistant.Reply('Hi [1]', [], 'builtin'))
    data = account.export_data(user_id)
    assert data['saved_careers'] == ['data-scientist']
    assert data['resume']['content']['contact']['name'] == 'Ayesha Khan'
    assert data['ats_checks'][0]['job_title'] == 'Data Analyst'
    assert data['interviews']
    for key in ('study_details', 'saved_scholarships', 'documents', 'statements', 'referees', 'job_applications',
                'linkedin_check', 'contact_messages'):
        assert key in data
    assert data['chats'][0]['messages'][0]['text'] == 'Hello?'
    assert 'password' not in str(data).lower()
    auth.delete_user(user_id)
    with session_scope() as db_session:
        assert db_session.exec(select(ChatMessage)).all() == []
        assert db_session.exec(select(InterviewAnswer)).all() == []
