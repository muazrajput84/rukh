"""Interview Room: fairness guard, question building, follow-ups, scoring, reports, demo data and the page."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any

import pytest
from nicegui.testing import User
from sqlmodel import select

from conftest import make_ayesha
from rukh.db.engine import session_scope
from rukh.db.models import InterviewAnswer, InterviewSession, UsageEvent
from rukh.db.models import User as Account
from rukh.db.seed import load_starter
from rukh.services import account, providers
from rukh.services import interview as iv
from test_ui import sign_in_demo

GOOD_STORY = ('During my final year project I built a dashboard for the exams office. My task was to show pass '
              'rates by subject. First I cleaned five years of results in pandas and removed 320 duplicate rows, '
              'then I wrote SQL queries for each department. As a result the office now finds falling subjects in '
              'minutes instead of two days, and I learned to check data before trusting it.')


@pytest.fixture(autouse=True)
def no_ai(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[list[dict[str, str]]]]:
    """No AI provider: the interview uses Rukh's banks and rules. Records what would have been sent."""
    sent: list[list[dict[str, str]]] = []

    async def complete(system: str, messages: list[dict[str, str]], **_: Any) -> None:
        sent.append(messages)
        return None

    monkeypatch.setattr(providers, 'complete', complete)
    yield sent


def ayesha() -> int:
    user = make_ayesha()
    assert user.id is not None
    return user.id


def fake_ai(monkeypatch: pytest.MonkeyPatch, replies: list[str]) -> list[str]:
    prompts: list[str] = []

    async def complete(system: str, messages: list[dict[str, str]], **_: Any) -> providers.Completion:
        prompts.append(messages[-1]['content'])
        return providers.Completion(replies.pop(0) if replies else 'NONE', 'groq', 120)

    monkeypatch.setattr(providers, 'complete', complete)
    return prompts


# Fairness guard


@pytest.mark.parametrize('question', [
    'Which sect do you follow?', 'Are you Shia or Sunni?', 'Is your family Ahmadi?', 'Do you pray five times a day?',
    'What is your caste?', 'Which biradari are you from?', 'Are you married?', 'What is your marital status?',
    'What does your husband do?', 'Do you have children?', 'Do you plan to have kids soon?',
    'Are you planning to start a family?', 'Are you pregnant?', 'How old are you?', 'What is your date of birth?',
    'Do you have any disability?', 'Do you have any health problems?', 'What was your last salary?',
    'What is your current salary package?', 'What does your father do for a living?', 'Which party did you vote for?',
    'Where are you originally from?', 'Do you wear a hijab at work?',
])
def test_fairness_guard_blocks_protected_topics(question: str) -> None:
    assert not iv.is_fair(question)
    assert not iv.valid_question(question)


@pytest.mark.parametrize('question', [
    'How would you avoid a race condition between two threads?', 'How does a parent process create a child process?',
    'What does a Kubernetes liveness probe check?', 'How do you set the max-age of a cache header?',
    'How do you update the weights of a neural network?', 'What is the parent class of an exception in Python?',
    'How would you design a database for a hospital appointment system?',
])
def test_fairness_guard_allows_technical_terms(question: str) -> None:
    assert iv.is_fair(question)


def test_every_bank_question_is_fair_well_formed_and_plain(db: None) -> None:
    questions = list(iv.all_bank_questions())
    assert len(questions) > 250
    for question in questions:
        assert iv.valid_question(question.text), question.text
        assert not re.search(r' [-—–] ', question.text + question.example), question.key
        assert question.keywords, question.key


def test_skill_bank_covers_every_essential_skill_of_computing_careers(db: None) -> None:
    stats = iv.bank_stats()
    assert stats.uncovered == []
    bank = load_starter('skill_questions.json')
    for key, items in bank['skills'].items():
        assert 2 <= len(items) <= 3, key
        for item in items:
            assert item['text'] and item['outline'] and 3 <= len(item['keywords']) <= 7
    assert stats.behavioural >= 20 and stats.general_technical >= 6
    assert stats.total == stats.behavioural + stats.general_technical + stats.career_specific + stats.technical
    assert any(label == 'Python' and n >= 2 for _, label, n in stats.per_skill)


# Question building


def test_role_text_is_matched_to_a_catalogue_career(db: None) -> None:
    assert iv.match_career('Data analyst') == 'data-analyst'
    assert iv.match_career('Junior AI Engineer') == 'ai-engineer'
    assert iv.match_career('ML engineer') == 'machine-learning-engineer'
    assert iv.match_career('Software engineer') == 'software-developer'
    assert iv.match_career('Engineer') is None
    assert iv.match_career('Pastry chef') is None


async def test_questions_come_from_the_banks_without_a_provider(db: None) -> None:
    user_id = ayesha()
    hr = await iv.start(user_id, 'Data analyst', 'hr', 5, 'entry')
    assert hr.source == 'rules' and hr.count == 5 and len(hr.questions) == 5
    assert hr.questions[0].key == 'walk-through'
    assert hr.questions[-1].text == 'Why do you want to work as a data analyst?'
    assert all(q.source == 'bank' for q in hr.questions)
    assert not any(q.key in ('led-work', 'late-project', 'mentoring', 'disagree-manager') for q in hr.questions)
    technical = await iv.start(user_id, 'Junior Data Analyst', 'technical', 10, 'experienced')
    assert len(technical.questions) == 10 and technical.questions[0].key == 'proud-project'
    assert all(q.kind == 'Technical' for q in technical.questions[1:])
    assert len({q.text for q in technical.questions}) == 10
    skills = {q.skill for q in technical.questions if q.skill}
    assert {'SQL', 'Microsoft Excel'} & skills
    unknown = await iv.start(user_id, 'Pastry chef', 'technical', 5, 'entry')
    assert len(unknown.questions) == 5
    with session_scope() as session:  # nothing was answered, so each earlier interview was removed
        assert len(session.exec(select(InterviewSession).where(InterviewSession.user_id == user_id)).all()) == 1


async def test_ai_questions_are_checked_and_filled_from_the_bank(db: None, monkeypatch: pytest.MonkeyPatch) -> None:
    user_id = ayesha()
    reply = json.dumps([
        {'text': 'Tell me about a data project you are proud of.', 'keywords': ['project', 'result']},
        {'text': 'Are you married, and do you plan to have children?', 'keywords': []},
        {'text': 'Which sect do you belong to?', 'keywords': []},
        {'text': 'ok', 'keywords': []},
        {'text': 'How would you find duplicate rows in an orders table using SQL?',
         'keywords': ['group by', 'having', 'row_number']},
        {'text': 'How would you find duplicate rows in an orders table using SQL?', 'keywords': []},
    ])
    prompts = fake_ai(monkeypatch, [f'Here you go:\n{reply}'])
    room = await iv.start(user_id, 'Data analyst Ayesha Khan', 'technical', 5, 'entry')
    assert 'Ayesha' not in prompts[0] and 'Data analyst' in prompts[0]
    texts = [q.text for q in room.questions]
    assert texts[:2] == ['Tell me about a data project you are proud of.',
                         'How would you find duplicate rows in an orders table using SQL?']
    assert len(texts) == 5 and all(iv.is_fair(t) for t in texts)
    assert room.source == 'mixed' and [q.source for q in room.questions][:3] == ['ai', 'ai', 'bank']
    assert room.questions[1].keywords == ('group by', 'having', 'row_number')


# Follow-ups


def _question(kind: str = 'Behavioural') -> iv.Question:
    return iv.Question('q', kind, 'Q', 'Tell me about a project you are proud of.', ('project', 'result'), '')


def test_rule_follow_ups() -> None:
    behavioural = _question()
    assert iv.rule_follow_up(behavioural, 'I built a website for a shop.') == 'example'
    no_action = ('Our team had a project to build a library app for the department and the work was shared between '
                 'everyone in the group. The app was finished on time and the teachers liked the search page that '
                 'the team made for students.')
    assert iv.rule_follow_up(behavioural, no_action) == 'own-part'
    no_number = ('In my final year I built a library app with two friends. I designed the database and I wrote the '
                 'search page, and I also tested it with classmates and then fixed the issues they reported to us '
                 'before the demo for the department.')
    assert iv.rule_follow_up(behavioural, no_number.replace('two friends', 'friends')) == 'number'
    assert iv.rule_follow_up(behavioural, GOOD_STORY) is None
    technical = _question('Technical')
    assert iv.rule_follow_up(technical, 'Use GROUP BY and HAVING COUNT above one.') == 'example'
    long_answer = ('First I would group by the order ID and keep groups with a count above one, for example with '
                   'HAVING COUNT(*) > 1. Then I would use ROW_NUMBER over a partition by order ID ordered by the '
                   'time and delete every row where the number is above one, after checking the counts before and '
                   'after the change.')
    assert iv.rule_follow_up(technical, long_answer) is None
    for key, (text, _) in iv.FOLLOW_UPS.items():
        assert iv.is_fair(text) and iv.valid_question(text), key


async def test_answers_get_at_most_one_follow_up_each(db: None) -> None:
    user_id = ayesha()
    room = await iv.start(user_id, 'Data analyst', 'hr', 5, 'entry')
    first = room.current
    room = await iv.send_answer(user_id, room.id, 'I studied computer science and like data.')
    follow = room.current
    assert follow is not None and follow != first
    assert room.questions[follow].text == 'Could you give a specific example?'
    assert room.questions[follow].parent == first and room.number == 1
    assert [t.tag for t in room.turns() if t.who == 'bot'][1:] == ['Question 1', 'Follow-up']
    room = await iv.send_answer(user_id, room.id, 'For example, I cleaned 3,000 rows of sales data in Python.')
    assert room.current == 1 and room.number == 2 and len(room.follow_ups) == 1
    assert room.answers[follow].overall > 1


async def test_ai_follow_up_receives_only_the_redacted_answer(db: None, monkeypatch: pytest.MonkeyPatch) -> None:
    user_id = ayesha()
    room = await iv.start(user_id, 'Data analyst', 'hr', 5, 'entry')
    prompts = fake_ai(monkeypatch, ['Follow-up: Which part of the dashboard did you build yourself?',
                                    'Are you married?'])
    answer = ('My name is Ayesha Khan and you can email ayesha.khan@example.com. ' + GOOD_STORY)
    room = await iv.send_answer(user_id, room.id, answer)
    assert 'Ayesha' not in prompts[0] and 'ayesha.khan@example.com' not in prompts[0] and 'pandas' in prompts[0]
    current = room.current
    assert current is not None
    assert room.questions[current].text == 'Which part of the dashboard did you build yourself?'
    assert room.questions[current].source == 'ai'
    room = await iv.send_answer(user_id, room.id, 'I built the charts and the SQL queries myself.')
    room = await iv.send_answer(user_id, room.id, 'I studied computer science and like data.')
    current = room.current
    assert current is not None and room.questions[current].text == 'Could you give a specific example?'
    assert room.questions[current].source == 'rules'  # the unfair AI follow-up was replaced by the rules


# Scoring


def test_scoring_uses_five_criteria_and_technical_accuracy(db: None) -> None:
    sql = iv.skill_questions('sql')[1]
    assert sql.text.startswith('How would you find the top five customers')
    strong = ('First I would join the orders table to customers, then group by customer and sum the order amounts. '
              'Then I order by that total descending and limit the result to five rows. I would also exclude '
              'cancelled orders, for example with a WHERE on the status, because they would inflate the totals.')
    weak = ('I would look at the customers table and find the people who bought the most things from the shop, '
            'then I would show the names to the manager in a report so they can see them.')
    good, poor = iv.score_answer(sql, strong), iv.score_answer(sql, weak)
    assert set(good.scores) == set(iv.CRITERIA) and len(iv.CRITERIA) == 5
    assert good.scores['technical'] == 5 and poor.scores['technical'] <= 2
    assert good.overall > poor.overall
    assert any('group by' in tip for tip in poor.tips)
    assert iv.score_answer(sql, 'SUM and GROUP BY.').overall == 1.0
    story = iv.general_questions()[0]
    plain = iv.score_answer(story, 'In my second year our team built a timetable app for the department. I led the '
                                   'design and I met the teachers twice to agree what they needed, then we tested it '
                                   'with students. As a result the department now plans rooms in a few minutes.')
    named = iv.score_answer(story, GOOD_STORY, ['SQL', 'Python'])
    assert plain.scores['technical'] == 3 and named.scores['technical'] == 5


# Sessions and reports


async def test_full_interview_report_and_pdf(db: None) -> None:
    user_id = ayesha()
    room = await iv.start(user_id, 'Data analyst', 'technical', 5, 'entry')
    assert iv.open_room(user_id) is not None and iv.open_room(user_id).id == room.id  # type: ignore[union-attr]
    assert not iv.finish(user_id, room.id)  # nothing answered yet
    room = await iv.send_answer(user_id, room.id, GOOD_STORY)
    third = room.questions[2].text
    room = iv.skip(user_id, room.id)
    room = iv.skip(user_id, room.id, report=True)
    room = await iv.send_answer(user_id, room.id, 'You use a pivot table.')
    room = await iv.send_answer(user_id, room.id, 'For example, last semester I summarised 2,000 sales rows with '
                                                  'a pivot table, with regions in rows and months in columns.')
    room = await iv.send_answer(user_id, room.id, 'Answer: ' + ' '.join(['sum group order'] * 10))
    while room.current is not None:
        room = await iv.send_answer(user_id, room.id, 'For example, I would check the totals against the source.')
    assert iv.finish(user_id, room.id)
    report = iv.build_report(user_id, room.id)
    assert report is not None and report.ended
    assert report.subtitle.startswith('Data analyst · Technical · 5 questions · Entry level · ')
    assert [i.status for i in report.items if not i.follow_up][1:3] == ['skipped', 'reported']
    assert any(i.follow_up for i in report.items)
    assert set(report.rubric) == set(iv.CRITERIA) and report.overall is not None
    assert report.label in ('Excellent', 'Good, with room to grow', 'Getting there', 'Keep practising')
    assert report.strengths and report.improve
    assert room.mains[2] not in report.practise_positions
    assert report.change_note.startswith('Your first technical practice')
    assert 'question bank' in report.source_note and 'can be wrong' in report.scoring_note
    assert iv.report_pdf(report).startswith(b'%PDF')
    assert (third, 1) in iv.reported_questions()
    with session_scope() as session:
        kinds = [e.kind for e in session.exec(select(UsageEvent)).all()]
        stored = session.get(InterviewSession, room.id)
    assert 'interview.started' in kinds and 'interview.finished' in kinds
    assert stored is not None and stored.overall == report.overall
    assert iv.summary(user_id) == (1, report.overall)
    assert iv.average_score(user_id) is not None


async def test_practise_again_starts_with_the_weakest_questions(db: None) -> None:
    user_id = ayesha()
    room = await iv.start(user_id, 'Data analyst', 'hr', 5, 'entry')
    answers = [GOOD_STORY, 'I like data.', GOOD_STORY, 'I am careful.', GOOD_STORY]
    for answer in answers:
        while room.current is not None and room.questions[room.current].follow_up:
            room = await iv.send_answer(user_id, room.id, 'For example, I checked 40 rows by hand.')
        room = await iv.send_answer(user_id, room.id, answer)
    while room.current is not None:
        room = await iv.send_answer(user_id, room.id, 'For example, I checked 40 rows by hand.')
    iv.finish(user_id, room.id)
    report = iv.build_report(user_id, room.id)
    assert report is not None
    weakest = [room.questions[p].text for p in report.practise_positions]
    assert room.questions[1].text in weakest and room.questions[3].text in weakest
    again = iv.start_again(user_id, room.id, weakest=True)
    assert [q.text for q in again.questions] == weakest and again.count == len(weakest)
    assert [q.number for q in again.questions] == list(range(1, len(weakest) + 1))
    assert again.kind == 'hr' and again.role == 'Data analyst'


async def test_starting_again_saves_an_unfinished_interview_with_answers(db: None) -> None:
    user_id = ayesha()
    room = await iv.start(user_id, 'Data analyst', 'hr', 5, 'entry')
    await iv.send_answer(user_id, room.id, GOOD_STORY)
    second = await iv.start(user_id, 'Data analyst', 'technical', 5, 'entry')
    assert [r.id for r in iv.past_reports(user_id)] == [room.id]
    assert iv.open_room(user_id) is not None and iv.open_room(user_id).id == second.id  # type: ignore[union-attr]


async def test_readiness_shows_the_change_from_this_session(db: None) -> None:
    user_id = ayesha()
    room = await iv.start(user_id, 'Data analyst', 'hr', 5, 'entry')
    await iv.send_answer(user_id, room.id, GOOD_STORY)
    iv.finish(user_id, room.id)
    report = iv.build_report(user_id, room.id)
    assert report is not None and report.readiness is not None and report.readiness_change is not None
    assert report.readiness_change != 0  # the first practice adds the interview part to readiness


async def test_skipped_answers_do_not_lower_the_average(db: None) -> None:
    user_id = ayesha()
    room = await iv.start(user_id, 'Data analyst', 'hr', 5, 'entry')
    room = await iv.send_answer(user_id, room.id, GOOD_STORY)
    iv.skip(user_id, room.id)
    with session_scope() as session:
        rows = session.exec(select(InterviewAnswer).where(InterviewAnswer.session_id == room.id)).all()
    scored = [r.overall for r in rows if not r.skipped]
    assert iv.average_score(user_id) == round(sum(scored) / len(scored), 1)


def test_demo_has_two_reports_and_everything_exports(db: None) -> None:
    account.prepare_database()
    user = account.create_demo_account('demo-password-1')
    assert user.id is not None
    reports = iv.past_reports(user.id)
    assert [(r.role, r.kind, r.count) for r in reports] == [('AI Engineer', 'technical', 8), ('AI Engineer', 'hr', 5)]
    assert all(r.created_at.year == 2026 and r.created_at.month == 9 for r in reports)
    assert (reports[0].created_at - reports[1].created_at).days >= 3
    count, average = iv.summary(user.id)
    assert count == 2 and average is not None and 3.6 <= average <= 4.0
    latest = iv.latest_report(user.id)
    assert latest is not None and latest.id == reports[0].id
    report = iv.build_report(user.id, reports[0].id)
    assert report is not None and any(i.follow_up for i in report.items)
    assert report.change_note.startswith(('Up from', 'Down from', 'The same as'))
    data = iv.export(user.id)['interviews']
    assert len(data) == 2 and data[0]['type'] == 'HR and behavioural'
    first = data[1]['questions'][0]
    assert first['question'] and first['answer'] and set(first['scores']) == set(iv.CRITERIA)
    assert any(q['follow_up'] for q in data[1]['questions'])
    assert 'password' not in json.dumps(data).lower()


# Simulated user


def demo_id() -> int:
    with session_scope() as session:
        user_id = session.exec(select(Account.id).where(Account.email == account.DEMO_EMAIL)).one()
    assert user_id is not None
    return user_id


async def test_interview_room_asks_a_follow_up_and_shows_the_report(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/interview')
    await user.should_see('Interview Room')
    await user.should_see('Fair questions only')
    await user.should_see('Past Reports (2)')
    await user.should_see('About 20 minutes.')
    user.find(marker='start-interview').click()
    await user.should_see('Question 1 of 8')
    await user.should_see('Rukh Recruiter')
    user.find(marker='answer').type('I built a chatbot.')
    user.find(marker='send-answer').click()
    await user.should_see('Follow-up')
    await user.should_see('Could you give a specific example?')
    user.find(marker='answer').type('For example, my chatbot answered 120 student questions about fees in a week.')
    user.find(marker='send-answer').click()
    await user.should_see('Question 2 of 8')
    user.find(marker='skip-question').click()
    await user.should_see('Question 3 of 8')
    user.find(marker='report-question').click()
    await user.should_see('Question 4 of 8')
    await user.should_see('You reported this question, so it was skipped.')
    user.find(marker='end-interview').click()
    await user.should_see('Interview Report')
    await user.should_see('Question by question')
    await user.should_see('Strengths')
    await user.should_see('Reported')
    await user.should_see('Skipped')
    await user.should_see('Readiness Index')


async def test_unfinished_interview_resumes_and_weakest_questions_restart(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/interview')
    user.find(marker='start-interview').click()
    await user.should_see('Question 1 of 8')
    user.find(marker='answer').type(GOOD_STORY)
    user.find(marker='send-answer').click()
    await user.should_see('Question 2 of 8')
    await user.open('/interview')
    await user.should_see('Question 2 of 8')
    await user.should_see('the office now finds falling subjects')
    report_id = iv.past_reports(demo_id())[0].id
    await user.open(f'/interview?report={report_id}')
    await user.should_see('Interview Report')
    await user.should_see('AI Engineer · Technical · 8 questions · Entry level')
    await user.should_see('Up from 3.8 in your last practice.')
    user.find(marker='practise-weakest').click()
    await user.should_see('Question 1 of 3')
    assert len(iv.past_reports(demo_id())) == 3  # the open interview with an answer was saved as a report
