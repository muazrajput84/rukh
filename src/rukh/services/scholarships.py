"""Scholarships open to Pakistani students: the researched list, fit against the published rules, and tracking.

Programmes are kept as text only. Rukh shows no official links or logos and gives the usual months a round opens,
never exact dates, because those change every year. Fit compares the person's details with the published rules; it
says nothing about the chance of winning.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from functools import cache
from typing import Any

from sqlmodel import col, select

from rukh.db.engine import session_scope
from rukh.db.models import Education, SavedScholarship, ScholarshipReview, StudyProfile, utcnow
from rukh.db.seed import load_starter
from rukh.domain.education import FIELDS

MONTHS = ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
          'November', 'December')
SHORT_MONTHS = tuple(m[:3] for m in MONTHS)
REGIONS = ('UK and Europe', 'North America', 'Asia', 'Middle East', 'Australia and New Zealand', 'Worldwide',
           'HEC and Pakistan')
LEVELS = {'master': 'Master’s', 'phd': 'PhD', 'bachelor': 'Bachelor’s', 'postdoc': 'Postdoc', 'exchange': 'Exchange',
          'short': 'Short course', 'fellowship': 'Fellowship'}
STAGES = {'pre_bachelor': 'Associate degree, before a bachelor’s', 'studying': 'Studying for a bachelor’s',
          'graduated': 'Bachelor’s complete, or studying for an MS or MPhil', 'master': 'MS or MPhil complete'}
ENGLISH_TESTS = {'none': 'Not taken yet', 'ielts': 'IELTS Academic', 'toefl': 'TOEFL iBT', 'pte': 'PTE Academic',
                 'duolingo': 'Duolingo English Test'}
STATUSES = ('saved', 'preparing', 'applied', 'result')
STATUS_LABELS = {'saved': 'Saved', 'preparing': 'Preparing', 'applied': 'Applied', 'result': 'Result'}
FIT_LABELS = {'yes': 'You can apply', 'nearly': 'Nearly', 'not': 'Not yet', 'women': 'For women'}
REVIEW_MONTHS = 6
REVIEW_STATUSES = {'ok': 'Up to date', 'months': 'Confirm months', 'source': 'Re-check source',
                   'funding': 'Funding changed'}
# Level filters on the Scholarships page: key, label and the programme levels each one covers.
LEVEL_FILTERS = (('master', 'Master’s', ('master',)), ('phd', 'PhD', ('phd', 'postdoc')),
                 ('short', 'Short course or fellowship', ('short', 'fellowship', 'exchange')),
                 ('bachelor', 'Bachelor’s', ('bachelor',)))
TARGET_LEVELS = {'master': 'Master’s', 'phd': 'PhD', 'short': 'Short course or fellowship'}
LEVEL_NAMES = {'master': 'a master’s', 'phd': 'a PhD', 'short': 'a short course or fellowship',
               'bachelor': 'a bachelor’s'}
CGPA_SCALES = (4.0, 5.0)
FIT_ORDER = {'yes': 0, 'nearly': 1, 'not': 2}
# An entry test named in the programme's own words, when it is asked of everyone (not optional or conditional).
_ENTRY_TEST = re.compile(r'\b(HAT|USAT|GRE|SAT|GMAT)\b')
_CONDITIONAL = re.compile(r'\b(optional|only|if|for)\b', re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Document:
    name: str
    key: str


@dataclass(frozen=True, slots=True)
class TopUniversity:
    """A university in the top 50 of the world ranking named in the data, with its rank as published (=2 is a tie)."""
    name: str
    rank: str

    @property
    def rank_label(self) -> str:
        """'4th' or 'joint 2nd'."""
        number = int(self.rank.lstrip('='))
        suffix = 'th' if 10 <= number % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(number % 10, 'th')
        return ('joint ' if self.rank.startswith('=') else '') + f'{number}{suffix}'


@dataclass(frozen=True, slots=True)
class Programme:
    key: str
    name: str
    provider: str
    country: str
    region: str
    levels: tuple[str, ...]
    level: str
    funding: str
    covers: str
    who: str
    english: str
    tests: str
    age: str
    experience: str
    months: str
    open_months: tuple[int, ...]
    route: str
    pakistan: str
    tips: str
    documents: tuple[Document, ...]
    checked: str
    rules: dict[str, Any]
    # Subjects the programme is built for. Programmes that only accept some subjects list them in rules['fields'];
    # focus adds the ones built for a subject without ruling others out. Empty for programmes open to every subject.
    focus: tuple[str, ...] = ()
    # Career fields from the catalogue that a programme is made for, such as Artificial intelligence for MBZUAI.
    career_fields: tuple[str, ...] = ()
    top_university: TopUniversity | None = None

    @property
    def fully_funded(self) -> bool:
        return self.funding.lower().startswith('fully')

    @property
    def subjects(self) -> frozenset[str]:
        return frozenset(self.rules.get('fields') or ()) | frozenset(self.focus)


@cache
def _data() -> dict[str, Any]:
    return load_starter('scholarships.json')


@cache
def programmes() -> tuple[Programme, ...]:
    out = []
    for item in _data()['programmes']:
        out.append(Programme(
            key=item['key'], name=item['name'], provider=item['provider'], country=item['country'],
            region=item['region'], levels=tuple(item['levels']), level=item['level'], funding=item['funding'],
            covers=item['covers'], who=item['who'], english=item['english'], tests=item['tests'], age=item['age'],
            experience=item['experience'], months=item['months'], open_months=tuple(item['open_months']),
            route=item['route'], pakistan=item['pakistan'], tips=item['tips'],
            documents=tuple(Document(d['name'], d['key']) for d in item['documents']), checked=item['checked'],
            rules=dict(item['rules']), focus=tuple(item.get('focus') or ()),
            career_fields=tuple(item.get('career_fields') or ()),
            top_university=TopUniversity(**item['top_university']) if item.get('top_university') else None))
    return tuple(out)


def get(key: str) -> Programme | None:
    return next((p for p in programmes() if p.key == key), None)


def checked_label() -> str:
    return str(_data().get('checked', ''))


def ranking_label() -> str:
    """The world ranking the top-university tags come from, for example 'QS World University Rankings 2027'."""
    return str((_data().get('ranking') or {}).get('name', ''))


def not_listed() -> list[dict[str, str]]:
    """Programmes researched but left out, with the reason. Shown so people know they were considered."""
    rows = [{'name': e['name'], 'reason': e['reason']} for e in _data().get('excluded', [])]
    return rows + list(_data().get('not_listed', []))


def months_label(programme: Programme) -> str:
    return programme.months


def opens_soon(programme: Programme, today: date | None = None) -> int | None:
    """Months until the round is usually open (0 when it usually is open now), or None when unknown."""
    if not programme.open_months:
        return None
    now = (today or date.today()).month - 1
    return min((m - now) % 12 for m in programme.open_months)


def opens_label(programme: Programme, today: date | None = None) -> str:
    """'Usually open now', 'Usually opens in March', or the programme's own wording when the months vary."""
    wait = opens_soon(programme, today)
    if wait is None:
        return programme.months or 'Months vary'
    return window_label(wait, programme, today)


def level_filters() -> list[tuple[str, str]]:
    """The level filters that have at least one programme, in the order they are shown."""
    present = {level for p in programmes() for level in p.levels}
    return [(key, label) for key, label, covers in LEVEL_FILTERS if present & set(covers)]


def has_level(programme: Programme, level: str) -> bool:
    if level in ('', 'all'):
        return True
    covers = next((c for k, _, c in LEVEL_FILTERS if k == level), (level,))
    return bool(set(programme.levels) & set(covers))


def fit_group(fit: Fit) -> str:
    """yes, nearly or not. Women-only programmes count under not unless the person chose to see them."""
    return 'not' if fit.status == 'women' else fit.status


def browse(fit_map: dict[str, Fit], *, query: str = '', fit: str = 'all', level: str = 'all', region: str = '',
           saved_keys: set[str] | None = None) -> tuple[list[Programme], dict[str, int]]:
    """Programmes matching the filters, best fit first, and the count for each fit filter before it is applied."""
    words = query.casefold().split()
    base = []
    for p in programmes():
        if not has_level(p, level):
            continue
        if region and region != 'all' and p.region != region:
            continue
        if saved_keys is not None and p.key not in saved_keys:
            continue
        haystack = f'{p.name} {p.country} {p.provider} {p.region}'.casefold()
        if words and not all(w in haystack for w in words):
            continue
        base.append(p)
    groups = {p.key: fit_group(fit_map[p.key]) for p in base}
    tally = {'all': len(base), 'yes': 0, 'nearly': 0, 'not': 0}
    for group in groups.values():
        tally[group] += 1
    shown = [p for p in base if fit in ('', 'all') or groups[p.key] == fit]
    shown.sort(key=lambda p: FIT_ORDER[groups[p.key]])
    return shown, tally


def nearly_note(fit_map: dict[str, Fit]) -> str:
    """What most 'nearly' programmes are waiting for, in a few words."""
    gaps = Counter(next((c.key for c in f.checks if c.status == 'todo'), '') for f in fit_map.values()
                   if f.status == 'nearly')
    if not gaps:
        return 'One step away from the published rules'
    key = gaps.most_common(1)[0][0]
    return {'english': 'Mostly need an English test result', 'stage': 'Mostly open once you graduate',
            'tests': 'Mostly need another test score'}.get(key, 'One step away from the published rules')


# Study profile


@dataclass(frozen=True, slots=True)
class Details:
    degree: str
    stage: str
    graduation_year: int | None
    cgpa: float | None
    cgpa_scale: float
    field: str
    target_level: str
    english_test: str
    english_score: str
    english_date: date | None
    has_gre: bool
    birth_year: int | None
    experience_years: float
    show_women_only: bool
    regions: tuple[str, ...]
    name_passport: str
    name_documents: str
    saved: bool
    graduation_date: date | None = None
    discipline: str = ''

    @property
    def has_english(self) -> bool:
        return self.english_test != 'none'

    def english_valid_on(self, when: date) -> bool:
        """English results are usually accepted for two years from the test date."""
        if not self.has_english:
            return False
        if self.english_date is None:
            return True
        return _add_years(self.english_date, 2) >= when

    @property
    def intake_year(self) -> int:
        """The first September a course could start: after graduation, and never this year's intake."""
        this_year = date.today().year
        earliest = this_year + 1
        if self.stage == 'studying' and self.graduation_year:
            return max(earliest, self.graduation_year)
        return earliest


def _add_years(value: date, years: int) -> date:
    try:
        return value.replace(year=value.year + years)
    except ValueError:
        return value.replace(year=value.year + years, day=28)


def _default_details(session: Any, user_id: int) -> Details:
    rows = session.exec(select(Education).where(Education.user_id == user_id).order_by(col(Education.level).desc())
                        ).all()
    degree, stage, year, field_key, programme = '', 'studying', None, 'computing', ''
    for row in rows:
        if row.level >= 5 and not row.in_progress:
            degree, stage, year, field_key, programme = row.title, 'master', row.end_year, row.field, row.discipline
            break
        if row.level < 4:
            degree, stage, year, field_key, programme = (row.title, 'pre_bachelor', row.end_year, row.field,
                                                         row.discipline)
            break
        if row.level == 4:
            degree, field_key, programme = row.title, row.field, row.discipline
            if row.in_progress:
                stage, year = 'studying', row.end_year or ((row.start_year + 4) if row.start_year else None)
            else:
                stage, year = 'graduated', row.end_year
            break
    if field_key not in FIELDS:
        field_key = 'other'
    return Details(degree, stage, year, None, 4.0, field_key, 'master', 'none', '', None, False, None, 0.0, False,
                   (), '', '', False, None, programme or '')


def _programme_label(key: str, field: str) -> str:
    from rukh.services import disciplines

    return disciplines.label(key, field)


def follow_education(user_id: int) -> None:
    """Keep the degree name and field used for scholarship fit in step with the highest degree in the profile, after
    the student edits their education on the Profile page."""
    with session_scope() as session:
        row = session.exec(select(StudyProfile).where(StudyProfile.user_id == user_id)).first()
        top = session.exec(select(Education).where(Education.user_id == user_id)
                           .order_by(col(Education.level).desc())).first()
        if row is None or top is None:
            return
        row.degree = top.title
        row.field = top.field if top.field in FIELDS else 'other'
        row.discipline = top.discipline
        row.updated_at = utcnow()
        session.add(row)


def details(user_id: int) -> Details:
    with session_scope() as session:
        row = session.exec(select(StudyProfile).where(StudyProfile.user_id == user_id)).first()
        if row is None:
            return _default_details(session, user_id)
        return Details(row.degree, row.stage, row.graduation_year, row.cgpa, row.cgpa_scale, row.field,
                       row.target_level, row.english_test, row.english_score, row.english_date, row.has_gre,
                       row.birth_year, row.experience_years, row.show_women_only, tuple(row.regions),
                       row.name_passport, row.name_documents, True, row.graduation_date, row.discipline)


EDITABLE = {'degree', 'stage', 'graduation_year', 'graduation_date', 'discipline', 'cgpa', 'cgpa_scale', 'field',
            'target_level', 'english_test', 'english_score', 'english_date', 'has_gre', 'birth_year',
            'experience_years', 'show_women_only', 'regions', 'name_passport', 'name_documents'}


def save_details(user_id: int, **values: Any) -> Details:
    """Save some or all of the details. Values are checked so the fit stays meaningful."""
    unknown = set(values) - EDITABLE
    if unknown:
        raise ValueError(f'unknown fields: {", ".join(sorted(unknown))}')
    current = details(user_id)
    this_year = date.today().year
    if values.get('cgpa_scale') is not None:
        values['cgpa_scale'] = float(values['cgpa_scale'])
        if not 1 <= values['cgpa_scale'] <= 100:
            raise ValueError('Choose the scale your CGPA is out of.')
    scale = float(values.get('cgpa_scale') or current.cgpa_scale or 4.0)
    cgpa_value = values.get('cgpa', current.cgpa)
    if cgpa_value is not None:
        cgpa = float(cgpa_value)
        if not 0 <= cgpa <= scale:
            raise ValueError(f'Enter a CGPA between 0 and {scale:.2f}.')
        if 'cgpa' in values:
            values['cgpa'] = round(cgpa, 2)
    if isinstance(values.get('english_date'), str):
        try:
            values['english_date'] = date.fromisoformat(values['english_date']) if values['english_date'] else None
        except ValueError as error:
            raise ValueError('Check the test date.') from error
    if values.get('english_date') is not None:
        when = values['english_date']
        if not date(this_year - 10, 1, 1) <= when <= date(this_year + 1, 12, 31):
            raise ValueError('Check the test date.')
    if values.get('birth_year') is not None:
        year = int(values['birth_year'])
        if not this_year - 70 <= year <= this_year - 18:
            raise ValueError('Rukh is for people aged 18 or older. Check the year of birth.')
        values['birth_year'] = year
    if isinstance(values.get('graduation_date'), str):
        try:
            values['graduation_date'] = (date.fromisoformat(values['graduation_date'])
                                         if values['graduation_date'] else None)
        except ValueError as error:
            raise ValueError('Check the graduation date.') from error
    if values.get('graduation_date') is not None:
        when = values['graduation_date']
        if not date(this_year - 40, 1, 1) <= when <= date(this_year + 6, 12, 31):
            raise ValueError('Check the date you finish or finished your degree.')
        values['graduation_year'] = when.year  # the year always follows the chosen date
    elif 'graduation_year' in values and 'graduation_date' not in values:
        # A year typed on its own keeps an earlier date in that year, and replaces a date in another year.
        kept = current.graduation_date
        if kept is None or values['graduation_year'] is None or kept.year != int(values['graduation_year']):
            values['graduation_date'] = None
    if 'discipline' in values:
        from rukh.services import disciplines

        programme = disciplines.get(values['discipline'])
        if programme is None:
            raise ValueError('Choose your field of study.')
        values['field'] = programme.field  # the broad field always follows the programme
    if values.get('graduation_year') is not None:
        year = int(values['graduation_year'])
        if not this_year - 40 <= year <= this_year + 6:
            raise ValueError('Check the year you finish or finished your degree.')
        values['graduation_year'] = year
    if 'experience_years' in values:
        values['experience_years'] = max(0.0, min(40.0, float(values['experience_years'] or 0)))
    if values.get('stage') is not None and values['stage'] not in STAGES:
        raise ValueError('unknown stage')
    if values.get('english_test') is not None and values['english_test'] not in ENGLISH_TESTS:
        raise ValueError('unknown English test')
    if values.get('field') is not None and values['field'] not in FIELDS:
        raise ValueError('unknown field')
    if values.get('english_test') == 'none':
        values.setdefault('english_score', '')
        values.setdefault('english_date', None)
    if values.get('target_level') is not None and values['target_level'] not in LEVELS:
        raise ValueError('unknown level')
    for key in ('degree', 'name_passport', 'name_documents', 'english_score'):
        if key in values:
            values[key] = ' '.join(str(values[key] or '').split())[:16 if key == 'english_score' else 120]
    if 'regions' in values:
        values['regions'] = [r for r in values['regions'] or [] if r in REGIONS]
    with session_scope() as session:
        row = session.exec(select(StudyProfile).where(StudyProfile.user_id == user_id)).first()
        if row is None:
            base = _default_details(session, user_id)
            row = StudyProfile(user_id=user_id, degree=base.degree, stage=base.stage,
                               graduation_year=base.graduation_year, field=base.field)
        for key, value in values.items():
            setattr(row, key, value)
        row.updated_at = utcnow()
        session.add(row)
    return details(user_id)


# Fit


@dataclass(frozen=True, slots=True)
class Check:
    key: str
    label: str
    status: str  # ok, todo, no, unknown
    text: str


@dataclass(frozen=True, slots=True)
class Fit:
    status: str  # yes, nearly, not, women
    label: str
    reason: str
    checks: tuple[Check, ...] = field(default_factory=tuple)

    @property
    def tone(self) -> str:
        return {'yes': 'green', 'nearly': 'orange'}.get(self.status, '')


def _level_for(programme: Programme, d: Details) -> str:
    if d.stage == 'pre_bachelor' and 'bachelor' in programme.levels:
        return 'bachelor'
    if d.target_level in programme.levels:
        return d.target_level
    for level in ('master', 'phd'):
        if level in programme.levels:
            return level
    return programme.levels[0] if programme.levels else 'master'


def evaluate(programme: Programme, d: Details) -> Fit:
    """Compare the person's details with the programme's published rules, one check at a time."""
    r = programme.rules
    level = _level_for(programme, d)
    checks: list[Check] = [Check('nationality', 'Nationality', 'ok', 'Pakistani citizens can apply.')]
    final_year_only = False

    stage = r.get('stage', 'graduate')
    if d.stage == 'pre_bachelor':
        if 'bachelor' in programme.levels:
            checks.append(Check('stage', 'Degree stage', 'ok', 'Open at bachelor’s level to students who have finished '
                                'intermediate or an equivalent.'))
        else:
            checks.append(Check('stage', 'Degree stage', 'no', 'Needs a 16-year bachelor’s degree first.'))
    elif stage == 'bachelor':
        checks.append(Check('stage', 'Degree stage', 'no', r.get('stage_note') or
                            'For school leavers starting a bachelor’s degree.'))
    elif stage == 'research':
        if d.stage == 'master':
            checks.append(Check('stage', 'Degree stage', 'ok', 'Your master’s degree meets the entry level.'))
        else:
            checks.append(Check('stage', 'Degree stage', 'no', r.get('stage_note') or 'Needs a master’s degree first.'))
    elif d.stage == 'studying':
        if r.get('final_year_ok') is False:
            final_year_only = True
            checks.append(Check('stage', 'Degree stage', 'todo', 'Apply once your degree is complete.'))
        else:
            checks.append(Check('stage', 'Degree stage', 'ok', 'Final-year students can apply if the degree is '
                                'finished before the course starts.'))
    else:
        checks.append(Check('stage', 'Degree stage', 'ok', 'Your finished degree meets the entry level.'))

    fields = r.get('fields') or []
    if fields and d.field not in fields:
        checks.append(Check('subject', 'Subject', 'no', r.get('fields_note') or
                            'Only for some subjects: ' + ', '.join(FIELDS.get(f, f) for f in fields).lower() + '.'))
    if r.get('background'):
        # A background Rukh cannot see in the study details, such as madrasa education: shown, never assumed.
        checks.append(Check('subject', 'Subject', 'unknown', r['background']))

    minimum = r.get('min_cgpa')
    if minimum:
        checks.append(_cgpa_check(float(minimum), str(r.get('cgpa_note') or ''), d))

    intake = date(d.intake_year, 9, 1)
    if r.get('english_test'):
        if d.english_valid_on(intake):
            checks.append(Check('english', 'English', 'ok', f'Your {ENGLISH_TESTS[d.english_test]} result counts.'))
        elif d.has_english:
            checks.append(Check('english', 'English', 'todo', 'Your English result will be over two years old. '
                                'Book a new test.'))
        else:
            checks.append(Check('english', 'English', 'todo', 'Needs an English test result. Book a test date.'))
    else:
        checks.append(Check('english', 'English', 'ok', 'No test needed at this stage, or your English-taught degree '
                            'may count.'))

    test = r.get('test')
    if test == 'gre' and not d.has_gre:
        checks.append(Check('tests', 'Other tests', 'todo', r.get('test_note') or 'Needs a GRE score.'))
    elif test in ('german', 'hsk'):
        checks.append(Check('tests', 'Other tests', 'todo', r.get('test_note') or 'Needs a language test.'))
    elif (not test and _ENTRY_TEST.search(programme.tests) and not _CONDITIONAL.search(programme.tests)
          and not (d.has_gre and 'GRE' in programme.tests)):
        # Part of applying (for example HAT through HEC), so not a reason to wait, but not something Rukh can check.
        checks.append(Check('tests', 'Other tests', 'unknown', f'Also asks for {programme.tests.rstrip(".")}.'))
    else:
        note = programme.tests.rstrip('.') + '.' if programme.tests else 'None asked for.'
        checks.append(Check('tests', 'Other tests', 'ok', note))

    checks.append(_age_check(r, level, d))

    need = float(r.get('min_experience') or 0)
    if need > 0:
        if d.experience_years >= need:
            checks.append(Check('experience', 'Work experience', 'ok', f'You have the {need:g} years asked for.'))
        else:
            checks.append(Check('experience', 'Work experience', 'no', f'Needs {need:g} years of work experience.'))
    else:
        checks.append(Check('experience', 'Work experience', 'ok', 'None needed.'))

    if r.get('women_only') and not d.show_women_only:
        return Fit('women', FIT_LABELS['women'], 'This programme is for women only.', tuple(checks))
    blockers = [c for c in checks if c.status == 'no']
    gaps = [c for c in checks if c.status == 'todo']
    if blockers:
        label = 'Bachelor’s only' if stage == 'bachelor' and d.stage != 'pre_bachelor' else FIT_LABELS['not']
        return Fit('not', label, blockers[0].text, tuple(checks))
    if gaps:
        label = 'After you graduate' if final_year_only and len(gaps) == 1 else FIT_LABELS['nearly']
        return Fit('nearly', label, gaps[0].text, tuple(checks))
    unknown = [c for c in checks if c.status == 'unknown']
    reason = r.get('ready_note') or 'You meet the published rules.'
    if unknown:
        reason = f'{reason} {unknown[0].text}'
    return Fit('yes', FIT_LABELS['yes'], reason, tuple(checks))


def _cgpa_check(minimum: float, note: str, d: Details) -> Check:
    """Compare the CGPA with a minimum published on a 4.0 scale. Other scales are converted in proportion, which is
    only a rough guide, so the text says so."""
    if d.cgpa is None:
        return Check('cgpa', 'CGPA', 'unknown', f'Add your CGPA to check the published minimum of {minimum:.2f} '
                     'out of 4.00.')
    scale = d.cgpa_scale or 4.0
    on_four = d.cgpa if scale == 4.0 else d.cgpa / scale * 4.0
    rough = '' if scale == 4.0 else ' (converted to a 4.0 scale, roughly)'
    if on_four + 1e-9 >= minimum:
        return Check('cgpa', 'CGPA', 'ok', f'Your CGPA of {d.cgpa:.2f}{rough} meets the published minimum of '
                     f'{minimum:.2f}.')
    return Check('cgpa', 'CGPA', 'no', note or f'Needs a CGPA of at least {minimum:.2f} out of 4.00.')


def summary(d: Details) -> list[tuple[str, str]]:
    """The study details as short label and value pairs, for the 'Your details' card."""
    cgpa = 'Not added' if d.cgpa is None else f'{d.cgpa:.2f} of {d.cgpa_scale:.2f}'
    if d.stage == 'studying':
        stage = f'Final year, {d.graduation_year}' if d.graduation_year else 'Studying'
    elif d.stage == 'graduated':
        stage = f'Graduated, {d.graduation_year}' if d.graduation_year else 'Graduated'
    elif d.stage == 'pre_bachelor':
        stage = f'Before a bachelor’s, {d.graduation_year}' if d.graduation_year else 'Before a bachelor’s'
    else:
        stage = f'Master’s, {d.graduation_year}' if d.graduation_year else 'Master’s complete'
    english = 'Not taken yet'
    if d.has_english:
        english = f'{ENGLISH_TESTS[d.english_test]} {d.english_score}'.strip()
    years = d.experience_years
    experience = 'None yet' if years <= 0 else f'{years:g} year{"" if years == 1 else "s"}'
    return [('CGPA', cgpa), ('Degree', d.degree or 'Not added'), ('Graduation', stage), ('English test', english),
            ('Born', str(d.birth_year) if d.birth_year else 'Not added'), ('Work experience', experience)]


def _age_check(r: dict[str, Any], level: str, d: Details) -> Check:
    # Limits are published per level. For a level the data does not name, such as a fellowship or a short course,
    # the most generous published limit still applies rather than none at all.
    max_ages = r.get('max_age') or {}
    born_froms = r.get('born_from') or {}
    max_age = max_ages.get(level) or (max(max_ages.values()) if max_ages else None)
    born_from = born_froms.get(level) or (min(born_froms.values()) if born_froms else None)
    min_age = r.get('min_age')
    if not (max_age or born_from or min_age):
        return Check('age', 'Age', 'ok', 'No age limit published.')
    if d.birth_year is None:
        return Check('age', 'Age', 'unknown', 'Add your year of birth to check the age limit.')
    if born_from:
        if d.birth_year >= born_from:
            return Check('age', 'Age', 'ok', f'Born in {born_from} or later: you are within the limit.')
        return Check('age', 'Age', 'no', f'Only for people born in {born_from} or later.')
    age = d.intake_year - d.birth_year  # at the start of the course, give or take a year
    if min_age and age < min_age:
        return Check('age', 'Age', 'no', f'Only from age {min_age}.')
    if max_age:
        if age - 1 > max_age:
            return Check('age', 'Age', 'no', f'Up to age {max_age} for this level.')
        if age > max_age:
            return Check('age', 'Age', 'unknown', f'Right at the age limit of {max_age}. Check the exact rule.')
        return Check('age', 'Age', 'ok', f'Up to age {max_age}. You will be about {age} when the course starts.')
    return Check('age', 'Age', 'ok', 'Within the published age range.')


def fits(user_id: int) -> dict[str, Fit]:
    d = details(user_id)
    return {p.key: evaluate(p, d) for p in programmes()}


def counts(fit_map: dict[str, Fit]) -> dict[str, int]:
    out = {'yes': 0, 'nearly': 0, 'not': 0}
    for fit in fit_map.values():
        out['not' if fit.status == 'women' else fit.status] += 1
    return out


# Saved programmes


@dataclass(frozen=True, slots=True)
class Saved:
    key: str
    status: str
    note: str
    updated: Any


def saved(user_id: int) -> dict[str, Saved]:
    with session_scope() as session:
        rows = session.exec(select(SavedScholarship).where(SavedScholarship.user_id == user_id)
                            .order_by(col(SavedScholarship.created_at))).all()
    known = {p.key for p in programmes()}
    return {r.key: Saved(r.key, r.status, r.note, r.updated_at) for r in rows if r.key in known}


def set_status(user_id: int, key: str, status: str | None) -> None:
    """Save a programme with a status, or remove it with None."""
    if get(key) is None:
        raise ValueError('unknown scholarship')
    if status is not None and status not in STATUSES:
        raise ValueError('unknown status')
    with session_scope() as session:
        row = session.exec(select(SavedScholarship).where(SavedScholarship.user_id == user_id,
                                                          SavedScholarship.key == key)).first()
        if status is None:
            if row is not None:
                session.delete(row)
            return
        if row is None:
            row = SavedScholarship(user_id=user_id, key=key)
        row.status = status
        row.updated_at = utcnow()
        session.add(row)


def next_window(user_id: int, today: date | None = None) -> tuple[Programme, int] | None:
    """The saved programme whose round usually opens soonest, with the months to wait (0 means usually open now)."""
    best: tuple[Programme, int] | None = None
    for key, row in saved(user_id).items():
        if row.status in ('applied', 'result'):
            continue
        programme = get(key)
        if programme is None:
            continue
        wait = opens_soon(programme, today)
        if wait is not None and (best is None or wait < best[1]):
            best = (programme, wait)
    return best


def window_label(wait: int, programme: Programme, today: date | None = None) -> str:
    if wait == 0:
        return 'Usually open now'
    month = MONTHS[((today or date.today()).month - 1 + wait) % 12]
    return f'Usually opens in {month}'


def in_progress(saved_map: dict[str, Saved]) -> int:
    return sum(1 for s in saved_map.values() if s.status in ('preparing', 'applied'))


# Top matches

TOP_PICKS = 5
# Points for each part of the ranking, out of 100. Fit with the published rules counts most; the rest orders the
# programmes a student can actually apply to. None of it is a chance of winning.
PICK_POINTS = {'yes': 40, 'nearly': 20, 'level': 20, 'career': 15, 'subject': 12, 'any_subject': 10, 'fully': 15,
               'partly': 5, 'soon': 10, 'later': 5}


@dataclass(frozen=True, slots=True)
class Reason:
    label: str
    points: int


@dataclass(frozen=True, slots=True)
class Pick:
    rank: int
    programme: Programme
    fit: Fit
    score: int
    reasons: tuple[Reason, ...]


def wanted_level(d: Details) -> str:
    """The level filter key for what the person wants to study next."""
    return 'bachelor' if d.stage == 'pre_bachelor' else d.target_level


def best_matches(fit_map: dict[str, Fit], d: Details, career_field: str = '', target_fields: tuple[str, ...] = (), *,
                 limit: int = TOP_PICKS, today: date | None = None) -> list[Pick]:
    """The programmes that suit the person best, from their details, degree subject and target career.

    Only programmes they can apply to now, or are one step away from, are ranked, so the CGPA, English test, age and
    every other published rule already count. Each pick carries the points it earned, so the order is explained the
    same way as a Match Score. Regions the person prefers come first; ties go to the higher-ranked university, then
    to the round that opens sooner."""
    subjects = {d.field, *target_fields} - {'', 'other', 'general'}
    level = wanted_level(d)
    ranked: list[tuple[bool, int, int, int, str, Programme, Fit, tuple[Reason, ...]]] = []
    for p in programmes():
        fit = fit_map.get(p.key)
        if fit is None or fit.status not in ('yes', 'nearly'):
            continue
        reasons = [Reason('You can apply now', PICK_POINTS['yes']) if fit.status == 'yes'
                   else Reason(fit.label if fit.label != FIT_LABELS['nearly'] else 'One step away',
                               PICK_POINTS['nearly'])]
        if has_level(p, level):
            reasons.append(Reason(f'Offers {LEVEL_NAMES.get(level, level)}', PICK_POINTS['level']))
        if career_field and career_field in p.career_fields:
            reasons.append(Reason(f'Made for {career_field.lower()} careers', PICK_POINTS['career']))
        elif not p.subjects:
            reasons.append(Reason('No subject limit', PICK_POINTS['any_subject']))
        elif p.subjects & subjects:
            reasons.append(Reason('Built for your subject', PICK_POINTS['subject']))
        reasons.append(Reason('Fully funded', PICK_POINTS['fully']) if p.fully_funded
                       else Reason('Partly funded', PICK_POINTS['partly']))
        wait = opens_soon(p, today)
        if wait is not None and wait <= 2:
            reasons.append(Reason(window_label(wait, p, today), PICK_POINTS['soon']))
        elif wait is not None and wait <= 5:
            reasons.append(Reason(window_label(wait, p, today), PICK_POINTS['later']))
        score = sum(r.points for r in reasons)
        preferred = not d.regions or p.region in d.regions
        rank = int(p.top_university.rank.lstrip('=')) if p.top_university else 999
        ranked.append((not preferred, -score, rank, 99 if wait is None else wait, p.name, p, fit, tuple(reasons)))
    ranked.sort(key=lambda row: row[:5])
    return [Pick(i + 1, row[5], row[6], -row[1], row[7]) for i, row in enumerate(ranked[:limit])]


def export(user_id: int) -> dict[str, Any]:
    """Everything this feature stores about a person: study details and saved programmes."""
    d = details(user_id)
    study: dict[str, Any] | None = None
    if d.saved:
        study = {
            'degree': d.degree, 'stage': STAGES.get(d.stage, d.stage), 'graduation_year': d.graduation_year,
            'graduation_date': d.graduation_date.isoformat() if d.graduation_date else None,
            'field_of_study': _programme_label(d.discipline, d.field),
            'cgpa': d.cgpa, 'cgpa_scale': d.cgpa_scale, 'field': FIELDS.get(d.field, d.field),
            'target_level': LEVELS.get(d.target_level, d.target_level),
            'english_test': ENGLISH_TESTS.get(d.english_test, d.english_test), 'english_score': d.english_score,
            'english_test_date': d.english_date.isoformat() if d.english_date else None, 'has_gre': d.has_gre,
            'birth_year': d.birth_year, 'experience_years': d.experience_years,
            'show_women_only': d.show_women_only, 'regions': list(d.regions),
            'name_on_passport': d.name_passport, 'name_on_degree_documents': d.name_documents,
        }
    rows = []
    for key, row in saved(user_id).items():
        programme = get(key)
        rows.append({'programme': programme.name if programme else key, 'key': key,
                     'status': STATUS_LABELS.get(row.status, row.status), 'note': row.note,
                     'updated_at': row.updated.isoformat() if hasattr(row.updated, 'isoformat') else None})
    return {'study_details': study, 'saved_scholarships': rows}


# Admin review


@dataclass(frozen=True, slots=True)
class Review:
    programme: Programme
    status: str
    checked_on: date
    due: bool
    note: str


def _parse_checked(value: str) -> date:
    try:
        day, month, year = value.split()
        return date(int(year), SHORT_MONTHS.index(month[:3]) + 1, int(day))
    except (ValueError, IndexError):
        return date.today()


def reviews(today: date | None = None) -> list[Review]:
    now = today or date.today()
    with session_scope() as session:
        rows = {r.key: r for r in session.exec(select(ScholarshipReview)).all()}
    out = []
    for p in programmes():
        row = rows.get(p.key)
        checked = row.checked_on if row and row.checked_on else _parse_checked(p.checked)
        status = row.status if row else 'ok'
        due = _add_months(checked, REVIEW_MONTHS) <= now
        out.append(Review(p, status, checked, due, row.note if row else ''))
    return out


def _add_months(value: date, months: int) -> date:
    month = value.month - 1 + months
    year = value.year + month // 12
    return date(year, month % 12 + 1, min(value.day, 28))


def set_review(key: str, status: str, note: str = '', checked_on: date | None = None) -> None:
    if get(key) is None:
        raise ValueError('unknown scholarship')
    if status not in REVIEW_STATUSES:
        raise ValueError('unknown review status')
    with session_scope() as session:
        row = session.get(ScholarshipReview, key) or ScholarshipReview(key=key)
        row.status = status
        row.note = note[:300]
        if status == 'ok':
            row.checked_on = checked_on or date.today()
        session.add(row)
