"""Referee Kit: who the student asked for a reference letter, how far each request has got, a request message to
copy and a one-page summary of the student's work for the referee.

Rukh never writes the reference letter and never sends emails. The referee writes the letter in their own words.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlmodel import col, select

from rukh.db.engine import session_scope
from rukh.db.models import Referee, User
from rukh.services import profiles, scholarships

STATUSES = ('asked', 'agreed', 'uploaded')
STEP_LABELS = {'asked': 'Asked', 'agreed': 'Agreed', 'uploaded': 'Letter uploaded'}
REMIND_AFTER_DAYS = 7
TITLES = ('Dr.', 'Dr', 'Mr.', 'Mr', 'Ms.', 'Ms', 'Mrs.', 'Mrs', 'Miss', 'Prof.', 'Prof', 'Professor', 'Engr.', 'Engr',
          'Sir', 'Madam')
SHORT_MONTHS = scholarships.SHORT_MONTHS


class RefereeError(Exception):
    """A problem the person can fix, with a message safe to show."""


@dataclass(frozen=True, slots=True)
class RefereeView:
    id: int
    name: str
    role: str
    relation: str
    status: str
    asked_on: date | None
    agreed_on: date | None
    uploaded_on: date | None
    points: str

    @property
    def initials(self) -> str:
        words = [w for w in self.name.split() if w not in TITLES and w[:1].isalpha()]
        if not words:
            return '?'
        letters = words[0][0] + (words[-1][0] if len(words) > 1 else '')
        return letters.upper()

    @property
    def step(self) -> int:
        return STATUSES.index(self.status) if self.status in STATUSES else 0

    def remind_on(self) -> date | None:
        return self.asked_on + timedelta(days=REMIND_AFTER_DAYS) if self.asked_on else None

    def waiting_long(self, today: date | None = None) -> bool:
        """Asked more than a week ago with no reply recorded."""
        remind = self.remind_on()
        return self.status == 'asked' and remind is not None and (today or date.today()) > remind

    def pill(self, today: date | None = None) -> tuple[str, str]:
        """A short status label and its tone (orange, blue or green)."""
        if self.status == 'uploaded':
            return 'Uploaded', 'green'
        if self.status == 'agreed':
            return 'Agreed', 'blue'
        return ('No reply yet', 'orange') if self.waiting_long(today) else ('Waiting', 'orange')


@dataclass(frozen=True, slots=True)
class Step:
    key: str
    label: str
    state: str  # done, late, todo
    text: str


def _day(value: date) -> str:
    return f'{value.day} {SHORT_MONTHS[value.month - 1]}'


def steps(referee: RefereeView, today: date | None = None) -> list[Step]:
    """The three steps of a request, with what has happened so far."""
    now = today or date.today()
    out = [Step('asked', STEP_LABELS['asked'], 'done',
                f'Asked on {_day(referee.asked_on)}' if referee.asked_on else 'Asked')]
    if referee.step >= 1:
        out.append(Step('agreed', STEP_LABELS['agreed'], 'done',
                        f'Agreed on {_day(referee.agreed_on)}' if referee.agreed_on else 'Agreed'))
    elif referee.waiting_long(now):
        out.append(Step('agreed', STEP_LABELS['agreed'], 'late', 'No reply yet. A polite reminder is fine now.'))
    else:
        remind = referee.remind_on()
        text = f'Waiting for a reply. Send a polite reminder after {_day(remind)}' if remind else 'Waiting for a reply'
        out.append(Step('agreed', STEP_LABELS['agreed'], 'todo', text))
    if referee.step >= 2:
        out.append(Step('uploaded', STEP_LABELS['uploaded'], 'done',
                        f'Letter uploaded on {_day(referee.uploaded_on)}' if referee.uploaded_on
                        else 'Letter uploaded to the programme'))
    else:
        out.append(Step('uploaded', STEP_LABELS['uploaded'], 'todo', 'Letter uploaded to the programme: not yet'))
    return out


def _view(row: Referee) -> RefereeView:
    assert row.id is not None
    status = row.status if row.status in STATUSES else 'asked'
    return RefereeView(row.id, row.name, row.role, row.relation, status, row.asked_on, row.agreed_on,
                       row.uploaded_on, row.points)


def list_referees(user_id: int) -> list[RefereeView]:
    with session_scope() as session:
        rows = session.exec(select(Referee).where(Referee.user_id == user_id)
                            .order_by(col(Referee.created_at), col(Referee.id))).all()
        return [_view(r) for r in rows]


def get(user_id: int, referee_id: int) -> RefereeView | None:
    with session_scope() as session:
        row = session.get(Referee, referee_id)
        if row is None or row.user_id != user_id:
            return None
        return _view(row)


def ready_count(user_id: int) -> int:
    """Referees whose letter has been uploaded to the programme."""
    return sum(1 for r in list_referees(user_id) if r.status == 'uploaded')


# Changes


def _clean(value: str | None, limit: int) -> str:
    return ' '.join((value or '').split())[:limit]


def _check_date(value: date | None) -> date | None:
    if value is not None and not date(2000, 1, 1) <= value <= date.today() + timedelta(days=1):
        raise RefereeError('Check the date you asked. It cannot be in the future.')
    return value


MAX_REFEREES = 12


def add(user_id: int, name: str, role: str = '', relation: str = '', asked_on: date | None = None,
        points: str = '') -> RefereeView:
    clean = _clean(name, 120)
    if not clean:
        raise RefereeError('Enter the referee’s name.')
    with session_scope() as session:
        if len(session.exec(select(Referee.id).where(Referee.user_id == user_id)).all()) >= MAX_REFEREES:
            raise RefereeError(f'You can track up to {MAX_REFEREES} referees.')
        row = Referee(user_id=user_id, name=clean, role=_clean(role, 160), relation=_clean(relation, 160),
                      status='asked', asked_on=_check_date(asked_on) or date.today(),
                      points=(points or '').strip()[:1000])
        session.add(row)
        session.flush()
        session.refresh(row)
        return _view(row)


def _owned(session: Any, user_id: int, referee_id: int) -> Referee:
    row = session.get(Referee, referee_id)
    if row is None or row.user_id != user_id:
        raise RefereeError('Referee not found.')
    return row


def update(user_id: int, referee_id: int, *, name: str, role: str = '', relation: str = '',
           asked_on: date | None = None) -> RefereeView:
    clean = _clean(name, 120)
    if not clean:
        raise RefereeError('Enter the referee’s name.')
    with session_scope() as session:
        row = _owned(session, user_id, referee_id)
        row.name, row.role, row.relation = clean, _clean(role, 160), _clean(relation, 160)
        if asked_on is not None:
            row.asked_on = _check_date(asked_on)
        session.add(row)
        return _view(row)


def set_points(user_id: int, referee_id: int, points: str) -> RefereeView:
    with session_scope() as session:
        row = _owned(session, user_id, referee_id)
        row.points = (points or '').replace('\r\n', '\n').strip()[:1000]
        session.add(row)
        return _view(row)


def set_status(user_id: int, referee_id: int, status: str, today: date | None = None) -> RefereeView:
    """Move a request to a step. Earlier steps get today's date when they have none; later steps are cleared."""
    if status not in STATUSES:
        raise RefereeError('Unknown status.')
    now = today or date.today()
    level = STATUSES.index(status)
    with session_scope() as session:
        row = _owned(session, user_id, referee_id)
        row.status = status
        row.asked_on = row.asked_on or now
        row.agreed_on = (row.agreed_on or now) if level >= 1 else None
        row.uploaded_on = (row.uploaded_on or now) if level >= 2 else None
        session.add(row)
        return _view(row)


def advance(user_id: int, referee_id: int, today: date | None = None) -> RefereeView:
    current = get(user_id, referee_id)
    if current is None:
        raise RefereeError('Referee not found.')
    following = STATUSES[min(current.step + 1, len(STATUSES) - 1)]
    return set_status(user_id, referee_id, following, today)


def delete(user_id: int, referee_id: int) -> None:
    with session_scope() as session:
        session.delete(_owned(session, user_id, referee_id))


# The student, for the message and the summary


@dataclass(frozen=True, slots=True)
class Student:
    name: str
    degree: str
    university: str
    semester: str
    cgpa: str
    project: str
    skills: tuple[str, ...]
    level: str
    programmes: tuple[scholarships.Programme, ...]

    @property
    def degree_line(self) -> str:
        if self.semester and self.semester != 'Graduated':
            return f'{self.degree}, {self.semester} semester' if self.degree else f'{self.semester} semester'
        if self.semester == 'Graduated' and self.degree:
            return f'{self.degree} graduate'
        return self.degree

    @property
    def applying_line(self) -> str:
        if not self.programmes:
            return ''
        return f'{self.level}: ' + ', '.join(p.name for p in self.programmes)


def _project(user_id: int) -> str:
    from rukh.services import resume

    data, _, _ = resume.get(user_id)
    projects = [p for p in data.get('projects') or [] if (p.get('name') or '').strip()]
    if not projects:
        return ''

    def text_of(p: dict[str, Any]) -> str:
        return ' '.join([p.get('name') or '', *(p.get('bullets') or [])]).lower()

    best = next((p for p in projects if 'final year' in text_of(p) or 'fyp' in text_of(p)), projects[0])
    tech = (best.get('tech') or '').strip()
    return f'{best["name"].strip()} ({tech})' if tech else best['name'].strip()


def student(user_id: int) -> Student:
    with session_scope() as session:
        user = session.get(User, user_id)
        name = '' if user is None or user.is_guest else user.name
        semester = user.semester if user else ''
    details = scholarships.details(user_id)
    education = sorted(profiles.list_education(user_id), key=lambda e: (e.level, e.in_progress), reverse=True)
    main = next((e for e in education if e.level >= 4), education[0] if education else None)
    degree = details.degree or (main.title if main else '')
    university = main.institution if main else ''
    cgpa = f'{details.cgpa:.2f} of {details.cgpa_scale:.2f}' if details.cgpa is not None else ''
    skills = tuple(s.label for s in profiles.list_skills(user_id)[:6])
    programmes = tuple(p for p in (scholarships.get(k) for k in scholarships.saved(user_id)) if p is not None)
    level = scholarships.LEVELS.get(details.target_level, 'Master’s')
    return Student(name, degree, university, semester, cgpa, _project(user_id), skills, level, programmes)


def salutation(name: str) -> str:
    words = name.split()
    if len(words) >= 3 and words[0] in TITLES:
        return f'Dear {words[0]} {words[-1]},'
    return f'Dear {name},' if name else 'Dear Sir or Madam,'


def _relation_sentence(relation: str) -> str:
    rel = relation.strip().rstrip('.').strip()
    rel = re.sub(r'^you\s+', '', rel, flags=re.IGNORECASE)
    if not rel:
        return ''
    if len(rel) > 1 and rel[0].isupper() and rel[1].islower():
        rel = rel[0].lower() + rel[1:]
    return f'You {rel}. '


def _level_phrase(level: str) -> str:
    return level if level.startswith('PhD') else level[:1].lower() + level[1:]


def _with_months(programme: scholarships.Programme) -> str:
    months = programme.months.strip()
    if not months:
        return programme.name
    if months.split()[0].strip(',') in scholarships.MONTHS:
        return f'{programme.name} (usually {months})'
    return f'{programme.name} ({months[:1].lower() + months[1:]})'


def request_message(user_id: int, referee: RefereeView) -> str:
    """A polite request the student can copy into their own email. Rukh does not send it."""
    me = student(user_id)
    level = _level_phrase(me.level)
    if me.programmes:
        items = [_with_months(p) for p in me.programmes]
        listed = items[0] if len(items) == 1 else ', '.join(items[:-1]) + ' and ' + items[-1]
        plans = f'I am applying to {listed}. '
    else:
        plans = ''
    sign = '\n'.join(x for x in (me.name, me.degree_line) if x)
    return (
        f'{salutation(referee.name)}\n\n'
        f'I hope you are well. I am applying for {level} scholarships this year, and I would be grateful if you '
        f'could write a reference letter for me.\n\n'
        f'{_relation_sentence(referee.relation)}I have attached a one-page summary of my work to make this easier '
        f'for you.\n\n'
        f'{plans}Each programme will send you its own upload link or form, and I will share each one as soon as I '
        f'receive it.\n\n'
        f'Thank you for your time.\n{sign}'
    ).strip()


def summary(user_id: int, referee: RefereeView | None = None) -> list[tuple[str, str]]:
    """The summary as label and value pairs. Empty values are shown as not added yet."""
    me = student(user_id)
    degree = ', '.join(x for x in (me.degree, me.university) if x)
    if me.semester and me.semester != 'Graduated':
        degree += f' · {me.semester} semester'
    rows = [
        ('Degree', degree or 'Not added yet'),
        ('CGPA', me.cgpa or 'Not added yet'),
        ('Final year project', me.project or 'Not added yet'),
        ('Top skills', ', '.join(me.skills) or 'Not added yet'),
        ('Applying for', me.applying_line or 'No scholarships saved yet'),
    ]
    if referee is not None and referee.relation:
        rows.append(('How you know my work', referee.relation[:1].upper() + referee.relation[1:]))
    return rows


def summary_pdf(user_id: int, referee_id: int, today: date | None = None) -> bytes:
    from rukh.services.documents import Block, to_pdf

    referee = get(user_id, referee_id)
    if referee is None:
        raise RefereeError('Referee not found.')
    me = student(user_id)
    now = today or date.today()
    blocks = [Block('title', f'Summary for {referee.name}'),
              Block('subtitle', f'From {me.name or "your student"}, to help with a reference letter · '
                                f'{now.day} {scholarships.MONTHS[now.month - 1]} {now.year}')]
    for label, value in summary(user_id, referee):
        if label == 'Applying for' and me.programmes:
            blocks.append(Block('heading', f'Applying for ({me.level})'))
            for p in me.programmes:
                blocks.append(Block('bullet', f'{p.name}, {p.country}. Usual months: {p.months}.'))
            continue
        blocks += [Block('heading', label), Block('para', value)]
    points = [line.strip(' •-') for line in referee.points.splitlines() if line.strip(' •-')]
    if points:
        blocks.append(Block('heading', 'Points you may mention'))
        blocks += [Block('bullet', p) for p in points]
    blocks += [Block('space'), Block('small', 'This summary only reminds you of my work. Please write the letter in '
                                              'your own words. Each programme sends its own upload link or form.')]
    return to_pdf(blocks, template='report', title=f'Summary for {referee.name}')


def pdf_filename(referee: RefereeView) -> str:
    base = re.sub(r'[^A-Za-z0-9]+', '_', referee.name.encode('ascii', 'ignore').decode()).strip('_')[:40]
    return f'Summary_for_{base}.pdf' if base else 'Summary_for_referee.pdf'


# Export and demo


def export(user_id: int) -> dict[str, Any]:
    return {'referees': [{'name': r.name, 'role': r.role, 'how_they_know_your_work': r.relation,
                          'status': STEP_LABELS[r.status],
                          'asked_on': r.asked_on.isoformat() if r.asked_on else None,
                          'agreed_on': r.agreed_on.isoformat() if r.agreed_on else None,
                          'uploaded_on': r.uploaded_on.isoformat() if r.uploaded_on else None,
                          'points_to_mention': r.points} for r in list_referees(user_id)]}


def seed_demo(user_id: int) -> None:
    """Two referees asked on 18 September 2026: the lecturer who supervised Rukh and the head of department."""
    asked = date(2026, 9, 18)
    with session_scope() as session:
        session.add(Referee(user_id=user_id, name='Mr. Bilal Ahmed', role='Lecturer, Department of Computer Science',
                            relation='supervised my work on Rukh, a career guidance platform with a machine '
                                     'learning recommender',
                            status='asked', asked_on=asked,
                            points='How I built and tested the recommendation model with real students\n'
                                   'How I organised our team of three and met each project deadline'))
        session.add(Referee(user_id=user_id, name='Dr. Sana Iqbal', role='Head of Department, Computer Science',
                            relation='taught me Artificial Intelligence in my sixth semester and knows my academic '
                                     'record',
                            status='asked', asked_on=asked,
                            points='My grade and project in Artificial Intelligence\nMy part in the department’s '
                                   'coding society'))
