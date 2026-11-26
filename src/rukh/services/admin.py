"""Administration: usage figures, feedback, the audit log, learning resources and link checks."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import statistics
import time
from dataclasses import dataclass
from datetime import timedelta
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from sqlmodel import col, func, or_, select

from rukh.config import get_settings
from rukh.db.engine import session_scope
from rukh.db.models import (
    ATSCheck,
    AuditLog,
    ChatMessage,
    InterviewAnswer,
    LearningResource,
    MatchFeedback,
    UsageEvent,
    User,
    utcnow,
)
from rukh.db.seed import catalog_version
from rukh.domain.scoring import Weights
from rukh.domain.text import clean_label
from rukh.services.catalog import get_catalog

KINDS = ('course', 'docs', 'video', 'practice')


class AdminError(Exception):
    """A problem the administrator can fix, with a message safe to show on screen."""


def log(action: str, detail: str = '', actor: User | None = None) -> None:
    with session_scope() as session:
        name = (actor.email or actor.name) if actor else 'system'
        session.add(AuditLog(actor_id=actor.id if actor else None, actor=name,
                             action=action, detail=clean_label(detail, 500)))


def record(kind: str, value: float | None = None) -> None:
    """An anonymous usage counter (no user id)."""
    with session_scope() as session:
        session.add(UsageEvent(kind=kind, value=value))


def require_admin(actor: User | None) -> User:
    """The acting account, read again from the database, if it is still an administrator."""
    if actor is None or actor.id is None:
        raise AdminError('Only administrators can do this.')
    with session_scope() as session:
        current = session.get(User, actor.id)
        if current is None or not current.is_admin:
            raise AdminError('Only administrators can do this.')
        return current


def make_admin(email: str, admin: bool = True) -> User:
    with session_scope() as session:
        user = session.exec(select(User).where(User.email == email.strip().lower())).first()
        if user is None:
            raise AdminError(f'No account uses {email}.')
        user.is_admin = admin
        session.add(user)
    log('admin.granted' if admin else 'admin.removed', email)
    return user


@dataclass(frozen=True, slots=True)
class Overview:
    active_7d: int
    accounts: int
    guests: int
    match_lists_7d: int
    median_ms: int | None
    p95_ms: int | None
    helpful_percent: int | None
    ratings: int
    chats_7d: int
    ats_checks: int
    interview_answers: int


def overview() -> Overview:
    since = utcnow() - timedelta(days=7)
    with session_scope() as session:
        active = session.exec(select(func.count()).select_from(User).where(User.last_seen_at >= since)).one()
        accounts = session.exec(select(func.count()).select_from(User).where(col(User.is_guest).is_(False))).one()
        guests = session.exec(select(func.count()).select_from(User).where(col(User.is_guest).is_(True))).one()
        timings = session.exec(select(UsageEvent.value).where(UsageEvent.kind == 'matches',
                                                               UsageEvent.created_at >= since)).all()
        votes = session.exec(select(ChatMessage.vote).where(col(ChatMessage.vote).is_not(None))).all()
        match_votes = session.exec(select(MatchFeedback.vote)).all()
        chats = session.exec(select(func.count()).select_from(ChatMessage).where(
            ChatMessage.role == 'user', ChatMessage.created_at >= since)).one()
        checks = session.exec(select(func.count()).select_from(ATSCheck)).one()
        answers = session.exec(select(func.count()).select_from(InterviewAnswer)).one()
    values = sorted(v for v in timings if v is not None)
    median = round(statistics.median(values)) if values else None
    p95 = round(values[min(len(values) - 1, int(0.95 * len(values)))]) if values else None
    all_votes = list(votes) + list(match_votes)
    helpful = round(100 * sum(1 for v in all_votes if v == 'up') / len(all_votes)) if all_votes else None
    return Overview(int(active), int(accounts), int(guests), len(timings), median, p95, helpful, len(all_votes),
                    int(chats), int(checks), int(answers))


@dataclass(frozen=True, slots=True)
class FeedbackItem:
    kind: str
    positive: bool
    text: str
    where: str
    at: Any
    reported: bool = False


def feedback(limit: int = 30) -> list[FeedbackItem]:
    catalog = get_catalog()
    items: list[FeedbackItem] = []
    with session_scope() as session:
        for row in session.exec(select(ChatMessage).where(
                col(ChatMessage.vote).is_not(None) | col(ChatMessage.report).is_not(None))
                .order_by(col(ChatMessage.created_at).desc()).limit(limit)).all():
            verdict = 'helpful' if row.vote == 'up' else 'not helpful'
            text = row.report or f'Marked an answer as {verdict}'
            items.append(FeedbackItem('chat', row.vote == 'up' and not row.report, text, 'Ask Rukh', row.created_at,
                                      reported=bool(row.report)))
        recent = select(MatchFeedback).order_by(col(MatchFeedback.created_at).desc()).limit(limit)
        for match in session.exec(recent).all():
            title = catalog.occupations[catalog.occupation_keys_by_id[match.occupation_id]].title \
                if match.occupation_id in catalog.occupation_keys_by_id else 'a career'
            items.append(FeedbackItem('match', match.vote == 'up',
                                      f'{"Helpful" if match.vote == "up" else "Not helpful"}: {title}', 'Matches',
                                      match.created_at))
    items.sort(key=lambda i: i.at, reverse=True)
    return items[:limit]


def match_feedback_by_career() -> list[tuple[str, int, int]]:
    catalog = get_catalog()
    counts: dict[str, list[int]] = {}
    with session_scope() as session:
        for row in session.exec(select(MatchFeedback)).all():
            key = catalog.occupation_keys_by_id.get(row.occupation_id)
            if key:
                counts.setdefault(key, [0, 0])[0 if row.vote == 'up' else 1] += 1
    return sorted(((catalog.occupations[k].title, u, d) for k, (u, d) in counts.items()), key=lambda r: -(r[1] + r[2]))


def audit_log(limit: int = 100) -> list[AuditLog]:
    with session_scope() as session:
        return list(session.exec(select(AuditLog).order_by(col(AuditLog.created_at).desc()).limit(limit)).all())


# Learning resources


def resources() -> list[LearningResource]:
    with session_scope() as session:
        return list(session.exec(select(LearningResource).order_by(LearningResource.skill_key,
                                                                   LearningResource.title)).all())


def save_resource(actor: User, *, skill_key: str, title: str, provider: str, url: str, kind: str, hours: float,
                  pakistan: bool = False, resource_id: int | None = None) -> LearningResource:
    require_admin(actor)
    catalog = get_catalog()
    if skill_key not in catalog.skills:
        raise AdminError('Choose a skill from the list.')
    title, provider, url = clean_label(title, 200), clean_label(provider, 120), url.strip()
    if len(title) < 3 or len(provider) < 2:
        raise AdminError('Enter a title and a provider.')
    if not url.startswith('https://') or ' ' in url or len(url) > 500 or not _well_formed(url):
        raise AdminError('Enter a full https:// address.')
    if kind not in KINDS:
        raise AdminError('Choose a type.')
    if not 0.5 <= hours <= 200:
        raise AdminError('Hours must be between 0.5 and 200.')
    with session_scope() as session:
        if resource_id is not None:
            row = session.get(LearningResource, resource_id)
            if row is None:
                raise AdminError('That resource no longer exists.')
            action = 'resource.updated'
        else:
            base = f'admin-{skill_key}-{clean_label(provider, 30).lower().replace(" ", "-")}'
            key, n = base, 1
            while session.exec(select(LearningResource).where(LearningResource.key == key)).first():
                n += 1
                key = f'{base}-{n}'
            row = LearningResource(key=key, skill_key=skill_key, title=title, provider=provider, url=url,
                                   source='admin')
            action = 'resource.added'
        row.skill_key, row.title, row.provider, row.url = skill_key, title, provider, url
        row.kind, row.hours, row.pakistan = kind, float(hours), pakistan
        session.add(row)
        session.flush()
        session.refresh(row)
    log(action, f'{title} ({url})', actor)
    return row


def set_resource_active(actor: User, resource_id: int, active: bool) -> None:
    require_admin(actor)
    with session_scope() as session:
        row = session.get(LearningResource, resource_id)
        if row is None:
            return
        row.active = active
        session.add(row)
        title = row.title
    log('resource.activated' if active else 'resource.deactivated', title, actor)


def _well_formed(url: str) -> bool:
    try:
        parts = urlsplit(url)
        _ = parts.port  # reading the port checks it is a number in range
    except ValueError:
        return False
    return '.' in (parts.hostname or '')


async def public_address(url: str) -> bool:
    """True only for an https address on the public internet. The link checker must never be pointed at this
    computer or the local network, even through a redirect."""
    if not _well_formed(url):
        return False
    parts = urlsplit(url)
    if parts.scheme != 'https' or not parts.hostname:
        return False
    try:
        found = await asyncio.get_running_loop().getaddrinfo(parts.hostname, parts.port or 443)
    except (OSError, UnicodeError, ValueError):
        return False
    addresses = {str(item[4][0]) for item in found}
    return bool(addresses) and all(ipaddress.ip_address(a.split('%')[0]).is_global for a in addresses)


async def _fetch(client: httpx.AsyncClient, method: str, url: str) -> int:
    """Follow up to five redirects by hand, checking every address on the way."""
    for _ in range(6):
        if not await public_address(url):
            return 0
        response = await client.request(method, url)
        if response.is_redirect and 'location' in response.headers:
            url = urljoin(url, response.headers['location'])
            continue
        return response.status_code
    return 0


async def check_link(client: httpx.AsyncClient, url: str) -> int:
    """HTTP status for a link, trying HEAD first and GET when HEAD is not allowed. 0 means unreachable."""
    try:
        status = await _fetch(client, 'HEAD', url)
        if status in (403, 405, 501) or status >= 500:
            status = await _fetch(client, 'GET', url)
        return status
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, UnicodeError):
        # One bad address, or a redirect to one, counts as broken instead of stopping the whole check.
        return 0


async def check_links(actor: User | None = None) -> tuple[int, int]:
    """Check every active resource. Returns (working, broken)."""
    if actor is not None:
        require_admin(actor)
    rows = [r for r in resources() if r.active]
    headers = {'User-Agent': 'Rukh link checker (career guidance project)'}
    async with httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0), follow_redirects=False,
                                 headers=headers) as client:
        statuses = await asyncio.gather(*(check_link(client, r.url) for r in rows))
    working = broken = 0
    with session_scope() as session:
        for row, status in zip(rows, statuses, strict=True):
            db_row = session.get(LearningResource, row.id)
            if db_row is None:
                continue
            db_row.last_status = status
            db_row.last_checked_at = utcnow()
            session.add(db_row)
            if 200 <= status < 400:
                working += 1
            else:
                broken += 1
    log('resources.checked', f'{working} working, {broken} broken', actor)
    return working, broken


# Ranking model


@dataclass(frozen=True, slots=True)
class ModelInfo:
    method: str
    weights: tuple[int, int, int]
    catalogue: str
    careers: int
    skills: int
    evaluation: dict[str, Any] | None
    trained_model: bool


def model_info() -> ModelInfo:
    settings = get_settings()
    models_dir = settings.data_dir / 'models'
    evaluation = None
    path = models_dir / 'evaluation.json'
    if path.exists():
        try:
            evaluation = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            evaluation = None
    catalog = get_catalog()
    return ModelInfo('Transparent weighted formula', Weights.from_balance().percent(), catalog_version(),
                     len(catalog.occupations), len(catalog.skills), evaluation, (models_dir / 'ranker.txt').exists())


def nav_badges() -> dict[str, int]:
    """Counts shown next to admin sections: new contact messages and scholarships due for review."""
    from rukh.db.models import ContactMessage
    from rukh.services import scholarships

    with session_scope() as session:
        messages = len(session.exec(select(ContactMessage.id).where(ContactMessage.status == 'new')).all())
    due = sum(1 for r in scholarships.reviews() if r.due or r.status != 'ok')
    return {'admin:messages': messages, 'admin:scholarships': due}


# Admin panel, Version 2

AI_FIELDS = ('Artificial intelligence', 'Data and analytics', 'Databases', 'Software', 'Security', 'IT infrastructure',
             'Business and IT')
READY_RULES = (8, 4, 6)  # skills, courses and interview questions a career needs to count as ready


@dataclass(frozen=True, slots=True)
class Tiles:
    students: int
    new_this_month: int
    active_week: int
    answers_week: int
    cloud_share: int | None
    sessions_week: int
    sessions_last_week: int


def tiles() -> Tiles:
    from rukh.db.models import InterviewSession

    now = utcnow()
    week, two_weeks, month = now - timedelta(days=7), now - timedelta(days=14), now - timedelta(days=30)
    with session_scope() as session:
        student = (col(User.is_guest).is_(False), col(User.is_admin).is_(False))
        students = session.exec(select(func.count()).select_from(User).where(*student)).one()
        new = session.exec(select(func.count()).select_from(User).where(*student, User.created_at >= month)).one()
        active = session.exec(select(func.count()).select_from(User).where(*student, User.last_seen_at >= week)).one()
        providers_used = session.exec(select(ChatMessage.provider).where(ChatMessage.role == 'assistant',
                                                                         ChatMessage.created_at >= week)).all()
        this_week = session.exec(select(func.count()).select_from(InterviewSession)
                                 .where(InterviewSession.created_at >= week)).one()
        last_week = session.exec(select(func.count()).select_from(InterviewSession)
                                 .where(InterviewSession.created_at >= two_weeks,
                                        InterviewSession.created_at < week)).one()
    answers = len(providers_used)
    cloud = sum(1 for p in providers_used if p in ('groq', 'gemini'))
    return Tiles(int(students), int(new), int(active), answers, round(100 * cloud / answers) if answers else None,
                 int(this_week), int(last_week))


def new_students_per_week(weeks: int = 12) -> list[tuple[str, int]]:
    """Accounts created in each of the last weeks, oldest first, labelled by the week's first day."""
    now = utcnow()
    start = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    first = start - timedelta(weeks=weeks - 1)
    with session_scope() as session:
        created = session.exec(select(User.created_at).where(col(User.is_guest).is_(False),
                                                              col(User.is_admin).is_(False),
                                                              User.created_at >= first)).all()
    counts = [0] * weeks
    for when in created:
        if when.tzinfo is None:
            when = when.replace(tzinfo=first.tzinfo)
        index = (when - first).days // 7
        if 0 <= index < weeks:
            counts[index] += 1
    return [(f'{(first + timedelta(weeks=i)).day} {(first + timedelta(weeks=i)).strftime("%b")}', n)
            for i, n in enumerate(counts)]


@dataclass(frozen=True, slots=True)
class Attention:
    title: str
    note: str
    section: str
    icon: str
    tone: str


def needs_attention() -> list[Attention]:
    from rukh.services import contact, interview, scholarships

    items: list[Attention] = []
    reviews = scholarships.reviews()
    due = [r for r in reviews if r.due]
    changed = [r for r in reviews if r.status != 'ok']
    if due or changed:
        parts = []
        if due:
            parts.append(f'{len(due)} due for their six-month check')
        if changed:
            parts.append(f'{len(changed)} marked for a change')
        total = len({r.programme.key for r in due + changed})
        items.append(Attention(f'{total} scholarship{"s" if total != 1 else ""} to review', ', '.join(parts),
                               'scholarships', 'scholarships', 'orange'))
    new = contact.count_new()
    if new:
        items.append(Attention(f'{new} new message{"s" if new != 1 else ""}', 'From the About page contact form',
                               'messages', 'inbox', 'blue'))
    broken = [r for r in resources() if r.active and r.last_status is not None and not 200 <= r.last_status < 400]
    if broken:
        items.append(Attention(f'{len(broken)} course link{"s" if len(broken) != 1 else ""} not working',
                               'Found by the last link check', 'resources', 'link', 'orange'))
    with session_scope() as session:
        reported = session.exec(select(func.count()).select_from(ChatMessage)
                                .where(col(ChatMessage.report).is_not(None))).one()
    if reported:
        items.append(Attention(f'{reported} Ask Rukh answer{"s" if reported != 1 else ""} reported',
                               'Students flagged them as wrong', 'feedback', 'flag', 'orange'))
    flagged = interview.reported_questions()
    if flagged:
        items.append(Attention(f'{len(flagged)} interview question{"s" if len(flagged) != 1 else ""} reported',
                               'Students asked for them to be checked', 'questions', 'questions', 'orange'))
    missing = [c for c in careers_table() if c.questions < READY_RULES[2] and c.ai]
    if missing:
        items.append(Attention(f'{len(missing)} career{"s" if len(missing) != 1 else ""} with few questions',
                               'Add technical interview questions for their skills', 'careers', 'careers', 'blue'))
    return items


TOP_MATCH_SECONDS = 600.0
_top_matches: tuple[float, list[tuple[str, int]]] | None = None


def top_match_counts(limit: int = 5, max_users: int = 500) -> list[tuple[str, int]]:
    """How many students have each career as their first match. Counts only, no names. Ranking every student takes
    a moment, so the counts are worked out at most once every ten minutes."""
    global _top_matches
    now = time.monotonic()
    if _top_matches is not None and now - _top_matches[0] < TOP_MATCH_SECONDS:
        return _top_matches[1][:limit]
    counts = _count_top_matches(max_users)
    _top_matches = (now, counts)
    return counts[:limit]


def forget_top_matches() -> None:
    global _top_matches
    _top_matches = None


def _count_top_matches(max_users: int) -> list[tuple[str, int]]:
    from rukh.services import matching

    with session_scope() as session:
        ids = session.exec(select(User.id).where(col(User.is_guest).is_(False), col(User.is_admin).is_(False))
                           .order_by(col(User.last_seen_at).desc()).limit(max_users)).all()
    counts: dict[str, int] = {}
    for user_id in ids:
        if user_id is None:
            continue
        ranking = matching.rank_for_user(user_id)
        if ranking.ready and ranking.results and ranking.profile.skills:
            title = ranking.results[0].occupation.title
            counts[title] = counts.get(title, 0) + 1
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))


@dataclass(frozen=True, slots=True)
class Account:
    id: int
    name: str
    email: str
    role: str
    joined: Any
    last_seen: Any
    active: bool


def accounts(kind: str = 'all', query: str = '', limit: int = 300) -> list[Account]:
    """People with an account, for the Users section. No profile, resume, document or chat data."""
    since = utcnow() - timedelta(days=30)
    with session_scope() as session:
        stmt = select(User).order_by(col(User.last_seen_at).desc()).limit(limit)
        if kind == 'students':
            stmt = stmt.where(col(User.is_guest).is_(False), col(User.is_admin).is_(False))
        elif kind == 'guests':
            stmt = stmt.where(col(User.is_guest).is_(True))
        elif kind == 'admins':
            stmt = stmt.where(col(User.is_admin).is_(True))
        q = query.strip().lower()
        if q:
            # Searched in the database, so the limit applies to the matches rather than hiding older accounts.
            stmt = stmt.where(or_(func.lower(User.name).contains(q, autoescape=True),
                                  func.lower(col(User.email)).contains(q, autoescape=True)))
        rows = session.exec(stmt).all()
    out = []
    for row in rows:
        assert row.id is not None
        seen = row.last_seen_at if row.last_seen_at.tzinfo else row.last_seen_at.replace(tzinfo=since.tzinfo)
        role = 'Admin' if row.is_admin else ('Guest' if row.is_guest else 'Student')
        out.append(Account(row.id, row.name, row.email or '', role, row.created_at, row.last_seen_at, seen >= since))
    return out


def account_counts() -> dict[str, int]:
    with session_scope() as session:
        total = session.exec(select(func.count()).select_from(User)).one()
        guests = session.exec(select(func.count()).select_from(User).where(col(User.is_guest).is_(True))).one()
        admins = session.exec(select(func.count()).select_from(User).where(col(User.is_admin).is_(True))).one()
    return {'all': int(total), 'students': int(total) - int(guests) - int(admins), 'guests': int(guests),
            'admins': int(admins)}


def set_admin(actor: User, user_id: int, admin: bool) -> None:
    require_admin(actor)
    if actor.id == user_id and not admin:
        raise AdminError('You cannot remove your own admin role.')
    with session_scope() as session:
        user = session.get(User, user_id)
        if user is None or user.is_guest:
            raise AdminError('Only accounts with an email address can be administrators.')
        if not admin and user.is_admin:
            others = session.exec(select(func.count()).select_from(User).where(
                col(User.is_admin).is_(True), User.id != user_id)).one()
            if others < 1:
                raise AdminError('Rukh needs at least one administrator.')
        user.is_admin = admin
        session.add(user)
        email = user.email or user.name
    log('admin.granted' if admin else 'admin.removed', email, actor)


@dataclass(frozen=True, slots=True)
class CareerRow:
    key: str
    title: str
    field: str
    isco: str
    skills: int
    courses: int
    questions: int
    new: bool
    ai: bool

    @property
    def ready(self) -> bool:
        return self.skills >= READY_RULES[0] and self.courses >= READY_RULES[1] and self.questions >= READY_RULES[2]

    @property
    def status(self) -> str:
        if self.ready:
            return 'Ready'
        if self.questions < READY_RULES[2]:
            return 'Needs questions'
        if self.courses < READY_RULES[1]:
            return 'Needs courses'
        return 'Needs skills'


def careers_table() -> list[CareerRow]:
    from rukh.services import interview

    catalog = get_catalog()
    per_skill = {key: n for key, _, n in interview.bank_stats().per_skill}
    careers_bank = interview._bank()['careers']
    with session_scope() as session:
        covered = {r.skill_key for r in session.exec(select(LearningResource)
                                                     .where(col(LearningResource.active).is_(True))).all()}
    rows = []
    for occ in catalog.occupation_list():
        keys = [s.key for s in occ.skills]
        courses = sum(1 for k in keys if k in covered)
        rows.append(CareerRow(occ.key, occ.title, occ.field, occ.isco08, len(keys), courses,
                              sum(per_skill.get(k, 0) for k in keys) + len(careers_bank.get(occ.key, [])),
                              occ.key in catalog.new_keys, occ.key in catalog.new_keys or occ.field in AI_FIELDS))
    return sorted(rows, key=lambda r: (not r.new, r.title))


FEATURES = (
    ('Matches', 'matches'), ('Ask Rukh', 'chat'), ('Scholarships saved', 'scholarships.saved'),
    ('Interview Room', 'interview.started'), ('Applications added', 'applications.added'),
    ('LinkedIn checks', 'linkedin.checked'), ('Documents uploaded', 'documents.upload'),
    ('Statement checks', 'statements.checked'), ('Referees added', 'referees.added'),
    ('Scam checks', 'guides.scam_check'), ('Contact messages', 'contact.sent'),
)


def feature_usage(days: int = 30) -> list[tuple[str, int]]:
    """Anonymous counts of feature use in the period, from usage counters and table totals. No user ids."""
    from rukh.db.models import CoverLetter, Resume

    since = utcnow() - timedelta(days=days)
    with session_scope() as session:
        kinds = session.exec(select(UsageEvent.kind).where(UsageEvent.created_at >= since)).all()
        ats_checks = session.exec(select(func.count()).select_from(ATSCheck).where(ATSCheck.created_at >= since)).one()
        resumes = session.exec(select(func.count()).select_from(Resume).where(Resume.updated_at >= since)).one()
        letters = session.exec(select(func.count()).select_from(CoverLetter)
                               .where(CoverLetter.created_at >= since)).one()
    counted: dict[str, int] = {}
    for kind in kinds:
        counted[kind] = counted.get(kind, 0) + 1
    rows = [(label, counted.get(kind, 0)) for label, kind in FEATURES]
    rows += [('ATS checks', int(ats_checks)), ('Resumes edited', int(resumes)), ('Cover letters drafted', int(letters))]
    return sorted(rows, key=lambda r: (-r[1], r[0]))
