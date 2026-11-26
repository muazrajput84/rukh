"""Applications: a private board of the jobs and internships a person is tracking, with the next step for each.

Rukh never applies, sends anything or contacts employers. The board only records what the person tells it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

from sqlmodel import col, select

from rukh.db.engine import session_scope
from rukh.db.models import JobApplication, utcnow
from rukh.domain.text import clean_label
from rukh.services.catalog import get_catalog

STAGES = ('saved', 'applied', 'interview', 'offer', 'closed')
STAGE_LABELS = {'saved': 'Saved', 'applied': 'Applied', 'interview': 'Interview', 'offer': 'Offer', 'closed': 'Closed'}
ACTIVE = ('saved', 'applied', 'interview', 'offer')
NEXT_STAGE = {'saved': 'applied', 'applied': 'interview', 'interview': 'offer'}
LIMITS = {'role': 160, 'organisation': 160, 'link': 500, 'next_step': 200, 'notes': 1000}
MAX_APPLICATIONS = 300

PKT = timezone(timedelta(hours=5), 'PKT')


class ApplicationError(ValueError):
    """A message that can be shown to the person as it is."""


def today() -> date:
    """Today's date in Pakistan, which decides when a follow-up is due."""
    return datetime.now(PKT).date()


@dataclass(frozen=True, slots=True)
class Application:
    id: int
    role: str
    organisation: str
    link: str
    occupation_key: str
    stage: str
    applied_on: date | None
    next_step: str
    next_date: date | None
    notes: str
    created_at: datetime
    updated_at: datetime

    @property
    def stage_label(self) -> str:
        return STAGE_LABELS.get(self.stage, self.stage.title())

    @property
    def next_stage(self) -> str | None:
        return NEXT_STAGE.get(self.stage)

    @property
    def active(self) -> bool:
        return self.stage in ACTIVE

    def due(self, on: date | None = None) -> bool:
        """A follow-up is due when the next date is today or earlier and the application is still open."""
        return self.active and self.next_date is not None and self.next_date <= (on or today())


@dataclass(frozen=True, slots=True)
class Stats:
    active: int
    waiting: int
    interviews: int
    follow_up_due: int


def _view(row: JobApplication) -> Application:
    assert row.id is not None
    return Application(row.id, row.role, row.organisation, row.link, row.occupation_key, row.stage, row.applied_on,
                       row.next_step, row.next_date, row.notes, row.created_at, row.updated_at)


# Checking input


def clean_link(value: str | None) -> str:
    """An optional web address. Empty stays empty; anything else must be an http or https address."""
    link = (value or '').strip()
    if not link:
        return ''
    if len(link) > LIMITS['link']:
        raise ApplicationError('The link is too long. Use the address of the job post.')
    if any(c.isspace() for c in link):
        raise ApplicationError('The link cannot contain spaces.')
    if '://' not in link and not link.startswith('//'):
        link = 'https://' + link
    parsed = urlparse(link)
    host = parsed.hostname or ''
    try:
        port_ok = parsed.port is None or 0 < parsed.port < 65536
    except ValueError:
        port_ok = False
    if (parsed.scheme not in ('http', 'https') or '@' in parsed.netloc or not port_ok or '.' not in host
            or host.startswith('.') or host.endswith('.')):
        raise ApplicationError('Enter a web address that starts with http:// or https://, or leave it empty.')
    return link


def _date(value: date | str | None, label: str) -> date | None:
    if value is None or isinstance(value, date):
        return value
    text = value.strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ApplicationError(f'Enter the {label} as a date, for example 2026-09-30.') from None


def _career(value: str | None) -> str:
    key = (value or '').strip()
    if key and key not in get_catalog().occupations:
        raise ApplicationError('Choose a career from the list, or leave it empty.')
    return key


def _stage(value: str | None) -> str:
    stage = (value or 'saved').strip().lower()
    if stage not in STAGES:
        raise ApplicationError('Choose a stage from the list.')
    return stage


def _fill(row: JobApplication, *, role: str, organisation: str, link: str, occupation_key: str, stage: str,
          applied_on: date | str | None, next_step: str, next_date: date | str | None, notes: str) -> None:
    title = clean_label(role, LIMITS['role'])
    if len(title) < 2:
        raise ApplicationError('Enter the role, for example AI Engineer Intern.')
    row.role = title
    row.organisation = clean_label(organisation, LIMITS['organisation'])
    row.link = clean_link(link)
    row.occupation_key = _career(occupation_key)
    row.stage = _stage(stage)
    row.applied_on = _date(applied_on, 'date you applied')
    row.next_step = clean_label(next_step, LIMITS['next_step'])
    row.next_date = _date(next_date, 'date of the next step')
    row.notes = (notes or '').strip()[:LIMITS['notes']]
    if row.stage in ('applied', 'interview', 'offer') and row.applied_on is None:
        row.applied_on = today()


# Reading


def list_applications(user_id: int) -> list[Application]:
    """Everything on the board, most recently changed first."""
    with session_scope() as session:
        rows = session.exec(select(JobApplication).where(JobApplication.user_id == user_id)
                            .order_by(col(JobApplication.updated_at).desc(), col(JobApplication.id).desc())).all()
        return [_view(r) for r in rows]


def get(user_id: int, application_id: int) -> Application | None:
    with session_scope() as session:
        row = session.get(JobApplication, application_id)
        if row is None or row.user_id != user_id:
            return None
        return _view(row)


def board(user_id: int) -> dict[str, list[Application]]:
    """Applications grouped by stage, in board order."""
    lanes: dict[str, list[Application]] = {stage: [] for stage in STAGES}
    for item in list_applications(user_id):
        lanes.setdefault(item.stage, []).append(item)
    return lanes


def stage_counts(user_id: int) -> dict[str, int]:
    """How many applications are in each of the five stages."""
    return {stage: len(items) for stage, items in board(user_id).items() if stage in STAGES}


def stats(user_id: int, on: date | None = None) -> Stats:
    """Active applications, those waiting for a reply, interviews and follow-ups due today or earlier."""
    items = list_applications(user_id)
    day = on or today()
    return Stats(active=sum(1 for a in items if a.active),
                 waiting=sum(1 for a in items if a.stage == 'applied'),
                 interviews=sum(1 for a in items if a.stage == 'interview'),
                 follow_up_due=sum(1 for a in items if a.due(day)))


# Changing


def add(user_id: int, *, role: str, organisation: str = '', link: str = '', occupation_key: str = '',
        stage: str = 'saved', applied_on: date | str | None = None, next_step: str = '',
        next_date: date | str | None = None, notes: str = '') -> Application:
    with session_scope() as session:
        total = len(session.exec(select(JobApplication.id).where(JobApplication.user_id == user_id)).all())
        if total >= MAX_APPLICATIONS:
            raise ApplicationError(f'The board holds up to {MAX_APPLICATIONS} applications. Delete old ones first.')
        row = JobApplication(user_id=user_id, role='')
        _fill(row, role=role, organisation=organisation, link=link, occupation_key=occupation_key, stage=stage,
              applied_on=applied_on, next_step=next_step, next_date=next_date, notes=notes)
        session.add(row)
        session.flush()
        return _view(row)


def update(user_id: int, application_id: int, *, role: str, organisation: str = '', link: str = '',
           occupation_key: str = '', stage: str = 'saved', applied_on: date | str | None = None, next_step: str = '',
           next_date: date | str | None = None, notes: str = '') -> Application:
    with session_scope() as session:
        row = session.get(JobApplication, application_id)
        if row is None or row.user_id != user_id:
            raise ApplicationError('That application no longer exists.')
        _fill(row, role=role, organisation=organisation, link=link, occupation_key=occupation_key, stage=stage,
              applied_on=applied_on, next_step=next_step, next_date=next_date, notes=notes)
        row.updated_at = utcnow()
        session.add(row)
        session.flush()
        return _view(row)


def move(user_id: int, application_id: int, stage: str) -> Application:
    """Put an application in another lane. Moving to Applied or later records today as the date applied if empty."""
    target = _stage(stage)
    with session_scope() as session:
        row = session.get(JobApplication, application_id)
        if row is None or row.user_id != user_id:
            raise ApplicationError('That application no longer exists.')
        row.stage = target
        if target in ('applied', 'interview', 'offer') and row.applied_on is None:
            row.applied_on = today()
        row.updated_at = utcnow()
        session.add(row)
        session.flush()
        return _view(row)


def advance(user_id: int, application_id: int) -> Application:
    """Move to the next lane: Saved, Applied, Interview, then Offer."""
    item = get(user_id, application_id)
    if item is None:
        raise ApplicationError('That application no longer exists.')
    if item.next_stage is None:
        raise ApplicationError(f'{item.stage_label} is the last step for this application.')
    return move(user_id, application_id, item.next_stage)


def close(user_id: int, application_id: int) -> Application:
    return move(user_id, application_id, 'closed')


def reopen(user_id: int, application_id: int) -> Application:
    """Bring a closed application back: to Applied if it was sent, otherwise to Saved."""
    item = get(user_id, application_id)
    if item is None:
        raise ApplicationError('That application no longer exists.')
    return move(user_id, application_id, 'applied' if item.applied_on else 'saved')


def delete(user_id: int, application_id: int) -> bool:
    with session_scope() as session:
        row = session.get(JobApplication, application_id)
        if row is None or row.user_id != user_id:
            return False
        session.delete(row)
        return True


# Demo and export

# Fictional organisations. None of these is a real company.
DEMO = (
    ('AI Engineer Intern', 'Neelum Neural Labs · Lahore', 'ai-engineer', 'saved', None, 18,
     'Add RAG and Docker to your resume', 8, 'https://careers.example.com/neelum-neural-labs/ai-engineer-intern'),
    ('Machine Learning Intern', 'Chenab Data Works · Faisalabad', 'machine-learning-engineer', 'saved', None, 22,
     'Write a cover letter', 6, ''),
    ('Graduate Software Engineer', 'Ravi Cloud Systems · Islamabad', 'software-developer', 'saved', None, 25,
     'Ask a teacher to review your resume', 12, 'https://jobs.example.com/ravi-cloud-systems/graduate-software'),
    ('Junior AI Engineer', 'Sutlej Analytics · Karachi', 'ai-engineer', 'applied', 12, 12,
     'Follow up politely if there is no reply', 0, ''),
    ('Python Developer Intern', 'Multan Code Foundry · Multan', 'software-developer', 'applied', 16, 16,
     'Wait for the shortlist', 10, ''),
    ('AI Engineer Trainee', 'Thar Vision Technologies · Lahore', 'ai-engineer', 'interview', 8, 8,
     'Technical interview: practise in the Interview Room first', 7, ''),
)


def seed_demo(user_id: int) -> None:
    """Six sample applications for the demo student: three saved, two applied and one interview.

    Saved and applied dates are in September 2026. One follow-up is due; the other next steps stay in the future,
    so the demo looks the same whichever day it is shown.
    """
    now = today()
    catalog = get_catalog()
    with session_scope() as session:
        for index, (role, org, career, stage, applied, saved, step, ahead, link) in enumerate(DEMO):
            created = datetime(2026, 9, saved, 9, 30 + index, tzinfo=UTC)
            if ahead:
                next_date = max(date(2026, 10, ahead), now + timedelta(days=ahead))
            else:
                next_date = min(date(2026, 9, 30), now)
            session.add(JobApplication(
                user_id=user_id, role=role, organisation=org, link=link,
                occupation_key=career if career in catalog.occupations else '', stage=stage,
                applied_on=date(2026, 9, applied) if applied else None, next_step=step, next_date=next_date,
                notes='', created_at=created, updated_at=created))


def _iso(value: date | datetime | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        stamp = value if value.tzinfo else value.replace(tzinfo=UTC)
        return stamp.astimezone(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')
    return value.isoformat()


def export(user_id: int) -> dict[str, Any]:
    """Everything on the person's Applications board, for the data download."""
    return {'job_applications': [
        {'role': a.role, 'organisation': a.organisation, 'link': a.link, 'career': a.occupation_key or None,
         'stage': a.stage, 'applied_on': _iso(a.applied_on), 'next_step': a.next_step, 'next_date': _iso(a.next_date),
         'notes': a.notes, 'created_at': _iso(a.created_at), 'updated_at': _iso(a.updated_at)}
        for a in sorted(list_applications(user_id), key=lambda a: (a.created_at.replace(tzinfo=None), a.id))]}
