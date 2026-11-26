"""The first sign-in: what the student wants to do, their degree, their skills and a target career. Each step is
saved as soon as it is finished, so nothing is lost if they stop half way and come back later."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlmodel import col, select

from rukh.db.engine import session_scope
from rukh.db.models import Education, User
from rukh.domain.education import DEGREES, FIELDS, degree_for_level
from rukh.services import disciplines, matching, profiles, scholarships
from rukh.services.catalog import get_catalog

# Associate Degree, Bachelor's Degree, MS, MPhil and PhD, in the order of Pakistan's higher education ladder.
DEGREE_OPTIONS: dict[str, str] = {key: name for key, (_, name) in DEGREES.items()}
CGPA_SCALES: dict[float, str] = {4.0: 'out of 4.00', 5.0: 'out of 5.00'}
# Quick picks under the CGPA box, so most students tap instead of typing.
CGPA_PICKS: tuple[float, ...] = (2.0, 2.5, 2.75, 3.0, 3.25, 3.5, 3.75, 4.0)
CGPA_PICKS_5: tuple[float, ...] = (2.5, 3.0, 3.5, 4.0, 4.5, 5.0)
MIN_SKILLS = 3
TOP_CAREERS = 5
SUGGESTED_SKILLS = 18


class OnboardingError(Exception):
    """A problem the student can fix, with a message safe to show on screen."""


@dataclass(frozen=True, slots=True)
class Degree:
    degree: str = 'bachelor'
    title: str = ''
    discipline: str = ''
    institution: str = ''
    semester: str = ''
    graduation_date: date | None = None
    cgpa: float | None = None
    cgpa_scale: float = 4.0
    education_id: int | None = None  # the profile entry this step shows and updates

    @property
    def level(self) -> int:
        return DEGREES.get(self.degree, (4, ''))[0]

    @property
    def field(self) -> str:
        found = disciplines.get(self.discipline)
        return found.field if found else ''

    @property
    def graduation_year(self) -> int | None:
        return self.graduation_date.year if self.graduation_date else None


@dataclass(frozen=True, slots=True)
class CareerPick:
    key: str
    title: str
    score: int
    reason: str


def graduation_years(today: date | None = None) -> list[int]:
    year = (today or date.today()).year
    return list(range(year + 5, year - 11, -1))


def date_range(today: date | None = None) -> tuple[date, date]:
    """The graduation dates a student can choose: up to ten years ago, or up to five years ahead."""
    years = graduation_years(today)
    return date(years[-1], 1, 1), date(years[0], 12, 31)


def current_degree(user_id: int) -> Degree:
    """What the student has entered so far, so going back to the step shows it again."""
    with session_scope() as session:
        user = session.get(User, user_id)
        rows = session.exec(select(Education).where(Education.user_id == user_id)
                            .order_by(col(Education.level).desc())).all()
        row = next((r for r in rows if r.degree in DEGREES or degree_for_level(r.level)), None)
        semester = user.semester if user else ''
    study = scholarships.details(user_id)
    when = study.graduation_date
    if when is None and study.saved and study.graduation_year:
        when = date(study.graduation_year, 6, 30)  # saved before dates were asked for: the usual end of a session
    if row is None:
        return Degree(semester=semester, graduation_date=when, cgpa=study.cgpa, cgpa_scale=study.cgpa_scale or 4.0)
    if when is None and row.end_year:
        when = date(row.end_year, 6, 30)
    discipline = row.discipline if disciplines.get(row.discipline) else (
        disciplines.guess(row.title) or (disciplines.for_field(row.field) if row.field in FIELDS else None) or '')
    return Degree(degree=row.degree if row.degree in DEGREES else degree_for_level(row.level), title=row.title,
                  discipline=discipline, institution=row.institution, semester=semester, graduation_date=when,
                  cgpa=study.cgpa, cgpa_scale=study.cgpa_scale or 4.0, education_id=row.id)


def study_stage(level: int, graduated: bool) -> str:
    """Where the student stands for scholarship entry rules. A master's still in progress means the bachelor's is
    already complete; anything below a bachelor's is before one."""
    if level < 4:
        return 'pre_bachelor'
    if level == 4:
        return 'graduated' if graduated else 'studying'
    if level == 5:
        return 'master' if graduated else 'graduated'
    return 'master'


def save_degree(user_id: int, degree: Degree) -> None:
    """Check everything first, then save the degree to the profile, the semester to the account and the CGPA and
    graduation date to the study details used for scholarship fit."""
    if degree.degree not in DEGREES:
        raise OnboardingError('Choose your degree level.')
    programme = disciplines.get(degree.discipline)
    if programme is None:
        raise OnboardingError('Choose your field of study.')
    if len(' '.join(degree.title.split())) < 2:
        raise OnboardingError('Type your degree name.')
    if degree.semester not in profiles.SEMESTERS:
        raise OnboardingError('Choose your semester, or Graduated if you have finished.')
    graduated = degree.semester == 'Graduated'
    today = date.today()
    if degree.graduation_date is not None:
        first, last = date_range()
        if not first <= degree.graduation_date <= last:
            raise OnboardingError('Choose the date you finish or finished your degree.')
        if graduated and degree.graduation_date > today:
            raise OnboardingError('You chose Graduated, so choose the date you finished, today or earlier.')
        if not graduated and degree.graduation_date < today:
            raise OnboardingError('Choose the date you expect to finish, today or later, or choose Graduated.')
    if degree.cgpa_scale not in CGPA_SCALES:
        raise OnboardingError('Choose the scale your CGPA is out of.')
    if degree.cgpa is not None and not 0 < degree.cgpa <= degree.cgpa_scale:
        raise OnboardingError(f'Enter a CGPA between 0 and {degree.cgpa_scale:.2f}, or leave it empty.')
    with session_scope() as session:
        rows = session.exec(select(Education).where(Education.user_id == user_id)).all()
        # Update the entry this step showed, so correcting the degree does not leave the old one behind. If another
        # entry already holds the chosen degree, update that one instead of making a second one.
        same = next((r for r in rows if (r.degree or degree_for_level(r.level)) == degree.degree), None)
        shown = next((r for r in rows if r.id == degree.education_id), None)
        row = same or shown
        existing = row.id if row else None
        start_year = row.start_year if row else None
    year = degree.graduation_year
    if start_year is not None and year is not None and start_year > year:
        start_year = None  # the old start year no longer fits the date chosen here
    try:
        profiles.save_education(user_id, title=degree.title, institution=degree.institution, level=degree.level,
                                field=programme.field, degree=degree.degree, discipline=programme.key,
                                start_year=start_year, end_year=year if graduated else None,
                                in_progress=not graduated, education_id=existing)
    except profiles.ProfileError as error:
        raise OnboardingError(str(error)) from error
    with session_scope() as session:
        user = session.get(User, user_id)
        if user is not None:
            user.semester = degree.semester
            session.add(user)
    stage = study_stage(degree.level, graduated)
    scholarships.save_details(user_id, degree=degree.title, stage=stage, graduation_year=year,
                              graduation_date=degree.graduation_date, discipline=programme.key, cgpa=degree.cgpa,
                              cgpa_scale=degree.cgpa_scale)


def suggested_skills(user_id: int, field: str, limit: int = SUGGESTED_SKILLS,
                     discipline: str = '') -> list[tuple[str, str]]:
    """Skills for the student's degree, leaving out ones already added: first the course-outline skills of their
    programme (Linear algebra and Real analysis for BS Mathematics), then the skills asked for most often by careers
    that suit their field. Core skills count a little more than the others."""
    catalog = get_catalog()
    owned = {s.key for s in profiles.list_skills(user_id) if s.key}
    course = disciplines.suggested_skills(discipline, set(catalog.skills))
    picks: list[str] = [key for key in course if key not in owned]
    careers = [o for o in catalog.occupation_list() if field in o.education.fields] or catalog.occupation_list()
    if picks and not any(field in o.education.fields for o in catalog.occupation_list()):
        careers = []  # no career in the catalogue is tied to this field, so career-wide skills would not fit it
    weights: dict[str, float] = {}
    for occupation in careers:
        for requirement in occupation.skills:
            weight = requirement.weight * (1.5 if requirement.essential else 1.0)
            weights[requirement.key] = weights.get(requirement.key, 0.0) + weight
    for key in sorted(weights, key=lambda k: (-weights[k], k)):
        if key not in owned and key not in picks and key in catalog.skills:
            picks.append(key)
    return [(key, catalog.skills[key].label) for key in picks[:limit]]


def matched_skill_count(user_id: int) -> int:
    return sum(1 for s in profiles.list_skills(user_id) if s.matched)


def top_careers(user_id: int, limit: int = TOP_CAREERS) -> list[CareerPick]:
    """The best matches for what the student has entered, best first, each with a one-line reason."""
    ranking = matching.rank_for_user(user_id)
    if not ranking.ready:
        return []
    picks = []
    for result in ranking.results[:limit]:
        total = len(result.coverage)
        have = sum(1 for c in result.coverage if c.complete)
        reason = f'You have {have} of {total} skills it needs'
        gaps = result.gaps
        reason += f'. Next to learn: {gaps[0].requirement.label}.' if gaps else ', so you are ready to apply.'
        picks.append(CareerPick(result.occupation.key, result.occupation.title, result.rounded, reason))
    return picks


def save_plan(user_id: int, plan: str) -> None:
    """Keep the plan chosen on the first step. The student is not marked as onboarded until they finish or skip."""
    if plan not in profiles.PLANS:
        raise OnboardingError('Choose one of the plans.')
    with session_scope() as session:
        user = session.get(User, user_id)
        if user is not None:
            user.plan = plan
            session.add(user)


def finish(user_id: int, plan: str | None, career: str | None) -> None:
    """Save the plan and, when chosen, the target career. The student then counts as onboarded."""
    if career is not None and career not in get_catalog().occupations:
        raise OnboardingError('Choose one of the careers shown, or Decide Later.')
    with session_scope() as session:
        user = session.get(User, user_id)
        semester = user.semester if user else ''
    profiles.set_plan(user_id, plan, semester or None)
    if career is not None:
        profiles.set_target(user_id, career)
