"""Pakistani education levels, fields of study and the Education fit score."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

LEVELS: dict[int, str] = {
    0: 'Below Matric',
    1: 'Matric or O Levels',
    2: 'Intermediate, A Levels or DAE',
    3: 'Associate degree (ADP) or two-year BA or BSc',
    4: 'Bachelor’s or 16-year master’s (BS, BBA, BE, MBBS, Pharm-D, LLB, MA, MSc)',
    5: 'MS or MPhil',
    6: 'PhD',
}

LEVEL_NAMES: dict[int, str] = {
    0: 'Below Matric',
    1: 'Matric',
    2: 'Intermediate or DAE',
    3: 'Associate degree',
    4: 'Bachelor’s degree',
    5: 'MS or MPhil',
    6: 'PhD',
}

# The degrees a student chooses from, in the order of Pakistan's higher education ladder. Rukh is for students
# working towards a bachelor's and beyond, so school levels are not offered. MS and MPhil are both 18-year degrees
# (level 5) but are named separately, as universities award them separately.
DEGREES: dict[str, tuple[int, str]] = {
    'associate': (3, 'Associate Degree'),
    'bachelor': (4, 'Bachelor’s Degree'),
    'ms': (5, 'MS'),
    'mphil': (5, 'MPhil'),
    'phd': (6, 'PhD'),
}
DEGREE_HINTS: dict[str, str] = {
    'associate': 'ADP, a two-year degree',
    'bachelor': 'BS, BBA, BE or BSc Engineering, MBBS, BDS, Pharm-D, DPT, LLB, B.Arch, or a 16-year MA or MSc',
    'ms': 'MS, MSc (Hons), or an MBA after a 16-year degree; 18 years of education',
    'mphil': 'MPhil; 18 years of education',
    'phd': 'Doctor of Philosophy',
}


def degree_for_level(level: int) -> str:
    """The degree a level stands for when an entry was saved before degrees were named (MS for level 5)."""
    return {3: 'associate', 4: 'bachelor', 5: 'ms', 6: 'phd'}.get(level, '')


def degree_label(degree: str, level: int) -> str:
    if degree in DEGREES:
        return DEGREES[degree][1]
    return LEVEL_NAMES.get(level, 'Other')


LEVEL_SHORT: dict[int, str] = {
    0: 'below Matric',
    1: 'Matric',
    2: 'Intermediate or DAE',
    3: 'an associate degree',
    4: 'a bachelor’s degree',
    5: 'an MS or MPhil',
    6: 'a PhD',
}

FIELDS: dict[str, str] = {
    'computing': 'Computer science, software and IT',
    'maths-stats': 'Mathematics and statistics',
    'business': 'Business, commerce and accounting',
    'economics': 'Economics',
    'eng-civil': 'Civil engineering',
    'eng-electrical': 'Electrical and electronic engineering',
    'eng-mechanical': 'Mechanical engineering',
    'eng-other': 'Other engineering and technology',
    'medicine': 'Medicine (MBBS)',
    'pharmacy': 'Pharmacy (Pharm-D)',
    'nursing': 'Nursing',
    'allied-health': 'Allied health sciences',
    'life-sciences': 'Biology and life sciences',
    'physical-sciences': 'Physical and earth sciences',
    'agriculture': 'Agriculture',
    'education': 'Education (B.Ed or M.Ed)',
    'law': 'Law (LLB)',
    'psychology': 'Psychology',
    'social-sciences': 'Social sciences',
    'languages-media': 'Languages, media and communication',
    'arts-design': 'Arts and design',
    'architecture': 'Architecture and planning',
    'dentistry': 'Dentistry (BDS)',
    'veterinary': 'Veterinary medicine (DVM)',
    'general': 'General studies (FA, BA, BSc)',
    'other': 'Other',
}

FIELD_SHORT: dict[str, str] = {
    'medicine': 'medicine (MBBS)',
    'pharmacy': 'pharmacy (Pharm-D)',
    'nursing': 'nursing',
    'law': 'law (LLB)',
    'eng-civil': 'civil engineering',
    'eng-electrical': 'electrical engineering',
    'eng-mechanical': 'mechanical engineering',
    'eng-other': 'engineering',
    'allied-health': 'allied health sciences',
    'agriculture': 'agriculture',
    'psychology': 'psychology',
    'architecture': 'architecture (B.Arch)',
    'dentistry': 'dentistry (BDS)',
    'veterinary': 'veterinary medicine (DVM)',
}

STEP = 25.0
IN_PROGRESS_PENALTY = 5.0
FIELD_PENALTY = 15.0


@dataclass(frozen=True, slots=True)
class EducationRequirement:
    level: int
    fields: tuple[str, ...] = ()
    regulated: bool = False


@dataclass(frozen=True, slots=True)
class EducationItem:
    level: int
    field: str = 'other'
    in_progress: bool = False
    title: str = ''


@dataclass(frozen=True, slots=True)
class EducationFit:
    value: float
    reason: str
    """One of: met, in_progress, below, field, regulated."""
    item: EducationItem
    gap: int


def _fit_one(item: EducationItem, req: EducationRequirement) -> EducationFit:
    gap = max(0, req.level - item.level)
    value = 100.0 - STEP * gap
    reason = 'below' if gap else 'met'
    if item.in_progress:
        value -= IN_PROGRESS_PENALTY
        if not gap:
            reason = 'in_progress'
    field_ok = not req.fields or item.field in req.fields
    if not field_ok:
        if req.regulated:
            value = 0.0
            reason = 'regulated'
        elif item.level >= 3:
            value -= FIELD_PENALTY
            if not gap:
                reason = 'field'
    return EducationFit(max(0.0, min(100.0, value)), reason, item, gap)


def education_fit(items: Sequence[EducationItem], req: EducationRequirement) -> EducationFit | None:
    """Best fit across everything the person has studied, or None when nothing is recorded."""
    if not items:
        return None
    fits = [_fit_one(item, req) for item in items]
    return max(fits, key=lambda f: (f.value, f.item.level))


def requirement_text(req: EducationRequirement) -> str:
    """Plain wording such as 'a bachelor’s degree in pharmacy (Pharm-D)'."""
    base = LEVEL_SHORT.get(req.level, 'a qualification')
    if req.regulated and req.fields:
        return f'{base} in {FIELD_SHORT.get(req.fields[0], FIELDS.get(req.fields[0], req.fields[0]).lower())}'
    return base
