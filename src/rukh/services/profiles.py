"""A person's profile: skills, education, target career and preferences."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlmodel import Session, col, select

from rukh.config import get_settings
from rukh.db.engine import session_scope
from rukh.db.models import Education, InterestResult, User, UserSkill
from rukh.domain.education import DEGREES, FIELDS, LEVELS, EducationItem, degree_label
from rukh.domain.scoring import Profile, build_profile
from rukh.domain.skills import SkillMatch
from rukh.domain.text import clean_label, normalise
from rukh.services.catalog import get_catalog

THEMES = ('light', 'dark', 'auto')
TEXT_SIZES = ('default', 'large', 'larger')


class ProfileError(Exception):
    """A problem the person can fix, with a message safe to show on screen."""


@dataclass(frozen=True, slots=True)
class SkillView:
    id: int
    key: str | None
    label: str
    kind: str

    @property
    def matched(self) -> bool:
        return self.key is not None


@dataclass(frozen=True, slots=True)
class AddResult:
    skill: SkillView
    added: bool
    message: str


@dataclass(frozen=True, slots=True)
class EducationView:
    id: int
    title: str
    institution: str
    level: int
    field: str
    start_year: int | None
    end_year: int | None
    in_progress: bool
    degree: str = ''
    discipline: str = ''

    @property
    def level_label(self) -> str:
        return degree_label(self.degree, self.level)

    @property
    def field_label(self) -> str:
        from rukh.services import disciplines

        return disciplines.label(self.discipline, self.field)

    @property
    def when(self) -> str:
        if self.in_progress:
            return f'{self.start_year} to now' if self.start_year else 'In progress'
        if self.start_year and self.end_year and self.start_year != self.end_year:
            return f'{self.start_year} to {self.end_year}'
        year = self.end_year or self.start_year
        return str(year) if year else ''


def _skill_view(row: UserSkill) -> SkillView:
    catalog = get_catalog()
    assert row.id is not None
    if row.skill_id is not None and row.skill_id in catalog.skill_keys_by_id:
        key = catalog.skill_keys_by_id[row.skill_id]
        info = catalog.skills[key]
        return SkillView(row.id, key, info.label, info.kind)
    return SkillView(row.id, None, row.label, 'other')


def list_skills(user_id: int) -> list[SkillView]:
    with session_scope() as session:
        rows = session.exec(select(UserSkill).where(UserSkill.user_id == user_id).order_by(col(UserSkill.id))).all()
        return [_skill_view(r) for r in rows]


def _owned_keys(session: Session, user_id: int) -> tuple[set[int], set[str]]:
    rows = session.exec(select(UserSkill).where(UserSkill.user_id == user_id)).all()
    ids = {r.skill_id for r in rows if r.skill_id is not None}
    texts = {normalise(r.label) for r in rows if r.skill_id is None}
    return ids, texts


def suggest_skills(user_id: int, text: str, limit: int = 4) -> list[SkillMatch]:
    catalog = get_catalog()
    with session_scope() as session:
        ids, _ = _owned_keys(session, user_id)
    owned = {catalog.skill_keys_by_id[i] for i in ids if i in catalog.skill_keys_by_id}
    return catalog.index.search(text, limit=limit, exclude=owned)


def add_skill(user_id: int, text: str, *, key: str | None = None, source: str = 'typed') -> AddResult:
    """Add a skill by catalogue key, or resolve typed text. Unknown text is kept as typed."""
    catalog = get_catalog()
    label = clean_label(text)
    if key is None:
        if not label:
            raise ProfileError('Type a skill first.')
        match = catalog.index.resolve(label)
        key = match.key if match else None
    if key is not None and key not in catalog.skills:
        raise ProfileError('That skill is not in the list.')
    with session_scope() as session:
        count = len(session.exec(select(UserSkill.id).where(UserSkill.user_id == user_id)).all())
        ids, texts = _owned_keys(session, user_id)
        if key is not None:
            info = catalog.skills[key]
            if info.id in ids:
                existing = session.exec(select(UserSkill).where(UserSkill.user_id == user_id,
                                                                UserSkill.skill_id == info.id)).first()
                assert existing is not None
                return AddResult(_skill_view(existing), False, f'{info.label} is already in your skills')
        elif normalise(label) in texts:
            existing = next(r for r in session.exec(select(UserSkill).where(UserSkill.user_id == user_id)).all()
                            if r.skill_id is None and normalise(r.label) == normalise(label))
            return AddResult(_skill_view(existing), False, f'{label} is already in your skills')
        if count >= get_settings().max_skills:
            raise ProfileError(f'You can list up to {get_settings().max_skills} skills. Remove one to add another.')
        row = UserSkill(user_id=user_id, skill_id=catalog.skills[key].id if key else None,
                        label=catalog.skills[key].label if key else label, source=source)
        session.add(row)
        session.flush()
        session.refresh(row)
        view = _skill_view(row)
    if view.matched:
        return AddResult(view, True, f'Added {view.label}')
    note = 'It is not in the skills list yet, so it does not change matches.'
    return AddResult(view, True, f'Added {view.label}. {note}')


def remove_skill(user_id: int, user_skill_id: int) -> str | None:
    with session_scope() as session:
        row = session.get(UserSkill, user_skill_id)
        if row is None or row.user_id != user_id:
            return None
        label = _skill_view(row).label
        session.delete(row)
        return label


def list_education(user_id: int) -> list[EducationView]:
    with session_scope() as session:
        rows = session.exec(select(Education).where(Education.user_id == user_id)).all()
    views = [EducationView(r.id or 0, r.title, r.institution, r.level, r.field, r.start_year, r.end_year,
                           r.in_progress, r.degree, r.discipline) for r in rows]
    return sorted(views, key=lambda v: (-v.level, -(v.end_year or v.start_year or 0)))


def _check_year(value: int | None, name: str) -> int | None:
    if value is None:
        return None
    this_year = datetime.now().year
    if not 1960 <= value <= this_year + 8:
        raise ProfileError(f'Enter a {name} between 1960 and {this_year + 8}.')
    return value


def save_education(user_id: int, *, title: str, institution: str, level: int, field: str,
                   start_year: int | None, end_year: int | None, in_progress: bool,
                   education_id: int | None = None, degree: str = '', discipline: str = '') -> EducationView:
    """Add or update an education entry. A named degree sets the level, and a programme from the list sets the
    broad field used for career and scholarship fit."""
    from rukh.services import disciplines

    title = clean_label(title, 160)
    institution = clean_label(institution, 160)
    if len(title) < 2:
        raise ProfileError('Enter your degree name.')
    if degree:
        if degree not in DEGREES:
            raise ProfileError('Choose a degree level.')
        level = DEGREES[degree][0]
    if discipline:
        programme = disciplines.get(discipline)
        if programme is None:
            raise ProfileError('Choose a field of study.')
        field = programme.field
    if level not in LEVELS:
        raise ProfileError('Choose a level.')
    if field not in FIELDS:
        raise ProfileError('Choose a field of study.')
    start_year = _check_year(start_year, 'start year')
    end_year = None if in_progress else _check_year(end_year, 'finish year')
    if start_year and end_year and end_year < start_year:
        raise ProfileError('The finish year is before the start year.')
    with session_scope() as session:
        if education_id is not None:
            row = session.get(Education, education_id)
            if row is None or row.user_id != user_id:
                raise ProfileError('That entry no longer exists.')
        else:
            count = len(session.exec(select(Education.id).where(Education.user_id == user_id)).all())
            if count >= get_settings().max_education:
                raise ProfileError('You have reached the limit for education entries.')
            row = Education(user_id=user_id, title=title)
        row.title, row.institution, row.level, row.field = title, institution, level, field
        row.degree, row.discipline = degree, discipline
        row.start_year, row.end_year, row.in_progress = start_year, end_year, in_progress
        session.add(row)
        session.flush()
        session.refresh(row)
        return EducationView(row.id or 0, row.title, row.institution, row.level, row.field, row.start_year,
                             row.end_year, row.in_progress, row.degree, row.discipline)


def delete_education(user_id: int, education_id: int) -> bool:
    with session_scope() as session:
        row = session.get(Education, education_id)
        if row is None or row.user_id != user_id:
            return False
        session.delete(row)
        return True


def set_target(user_id: int, occupation_key: str | None) -> None:
    catalog = get_catalog()
    with session_scope() as session:
        user = session.get(User, user_id)
        if user is None:
            return
        user.target_occupation_id = catalog.occupation_ids.get(occupation_key) if occupation_key else None
        session.add(user)


PLANS = {'job': 'Start a job', 'study': 'Study abroad', 'both': 'Both', 'unsure': 'Not sure yet'}
SEMESTERS = ('1st', '2nd', '3rd', '4th', '5th', '6th', '7th', '8th', 'Graduated')


def set_plan(user_id: int, plan: str | None, semester: str | None) -> None:
    """Save what the person wants to do after the bachelor's. Either value may be left empty."""
    if plan and plan not in PLANS:
        raise ProfileError('Choose one of the plans.')
    if semester and semester not in SEMESTERS:
        raise ProfileError('Choose your semester.')
    with session_scope() as session:
        user = session.get(User, user_id)
        if user is None:
            return
        user.plan = plan or ''
        user.semester = semester or ''
        user.onboarded = True
        session.add(user)


def target_key(user: User) -> str | None:
    if user.target_occupation_id is None:
        return None
    return get_catalog().occupation_keys_by_id.get(user.target_occupation_id)


def update_details(user_id: int, *, name: str | None = None, headline: str | None = None) -> None:
    with session_scope() as session:
        user = session.get(User, user_id)
        if user is None:
            return
        if name is not None:
            value = clean_label(name, 120)
            if len(value) < 2:
                raise ProfileError('Enter your full name.')
            user.name = value
        if headline is not None:
            user.headline = clean_label(headline, 160)
        session.add(user)


def update_preferences(user_id: int, *, theme: str | None = None, text_size: str | None = None,
                       reduce_motion: bool | None = None, balance: int | None = None) -> None:
    with session_scope() as session:
        user = session.get(User, user_id)
        if user is None:
            return
        if theme is not None and theme in THEMES:
            user.theme = theme
        if text_size is not None and text_size in TEXT_SIZES:
            user.text_size = text_size
        if reduce_motion is not None:
            user.reduce_motion = reduce_motion
        if balance is not None:
            user.balance = max(0, min(100, int(round(balance / 5) * 5)))
        session.add(user)


VOICE_GENDERS = ('female', 'male')


def update_ai(user_id: int, *, local_only: bool | None = None, use_profile: bool | None = None,
              chat_history: bool | None = None, voice: bool | None = None, voice_gender: str | None = None) -> None:
    """Ask Rukh privacy choices, whether voice recordings may be sent to be written down, and Rukh's voice."""
    with session_scope() as session:
        user = session.get(User, user_id)
        if user is None:
            return
        if local_only is not None:
            user.ai_local_only = local_only
        if use_profile is not None:
            user.ai_use_profile = use_profile
        if chat_history is not None:
            user.chat_history = chat_history
        if voice is not None:
            user.ai_voice = voice
        if voice_gender in VOICE_GENDERS:
            user.voice_gender = voice_gender
        session.add(user)


def interest_scores(user_id: int) -> dict[str, int] | None:
    with session_scope() as session:
        row = session.exec(select(InterestResult).where(InterestResult.user_id == user_id)).first()
        if row is None or row.completed_at is None or row.scores is None:
            return None
        return dict(row.scores)


def matching_profile(user_id: int) -> Profile:
    """Everything the matcher needs about a person, as plain domain objects."""
    catalog = get_catalog()
    skills = [s for s in list_skills(user_id) if s.key]
    education = [EducationItem(e.level, e.field, e.in_progress, e.title) for e in list_education(user_id)]
    interests = interest_scores(user_id)
    labels = {s.key: catalog.skills[s.key].inline for s in skills if s.key}
    return build_profile([s.key for s in skills if s.key], interests, education, labels)


@dataclass(frozen=True, slots=True)
class Strength:
    value: int
    missing: list[str]


def profile_strength(user_id: int) -> Strength:
    """How complete the profile is, from 0 to 100, with what is still missing."""
    skills = [s for s in list_skills(user_id) if s.matched]
    education = list_education(user_id)
    interests = interest_scores(user_id)
    with session_scope() as session:
        user = session.get(User, user_id)
        has_target = bool(user and user.target_occupation_id)
    parts = [
        (min(len(skills), 8) / 8 * 45, 'skills' if len(skills) < 8 else ''),
        (25.0 if interests else 0.0, 'interests' if not interests else ''),
        (20.0 if education else 0.0, 'education' if not education else ''),
        (10.0 if has_target else 0.0, 'target' if not has_target else ''),
    ]
    value = round(sum(p for p, _ in parts))
    return Strength(value, [m for _, m in parts if m])
