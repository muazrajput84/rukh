"""Holland (RIASEC) interest scoring and interest fit."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

AREAS: tuple[str, ...] = ('R', 'I', 'A', 'S', 'E', 'C')

NAMES: dict[str, str] = {
    'R': 'Realistic',
    'I': 'Investigative',
    'A': 'Artistic',
    'S': 'Social',
    'E': 'Enterprising',
    'C': 'Conventional',
}

DESCRIPTIONS: dict[str, str] = {
    'R': 'Hands-on work with tools, machines or plants',
    'I': 'Ideas, research and working out problems',
    'A': 'Creating, designing and self-expression',
    'S': 'Helping, teaching and caring for people',
    'E': 'Leading, persuading and starting things',
    'C': 'Organising data, records and procedures',
}

PHRASES: dict[str, str] = {
    'R': 'enjoy hands-on work with tools, machines or plants (Realistic)',
    'I': 'enjoy working with ideas and data (Investigative)',
    'A': 'enjoy creating, designing and expressing yourself (Artistic)',
    'S': 'enjoy helping, teaching and caring for people (Social)',
    'E': 'are comfortable leading and persuading others (Enterprising)',
    'C': 'like clear procedures and well-kept records (Conventional)',
}

ANSWER_LABELS: tuple[str, ...] = ('Strongly dislike', 'Dislike', 'Unsure', 'Like', 'Strongly like')
MAX_ANSWER = len(ANSWER_LABELS) - 1


@dataclass(frozen=True, slots=True)
class InterestItem:
    number: int
    area: str
    text: str


def score_answers(items: Sequence[InterestItem], answers: Sequence[int | None]) -> dict[str, int]:
    """Scores from 0 to 100 per area. Each area is the mean of its answered items, scaled."""
    totals: dict[str, list[int]] = {area: [] for area in AREAS}
    for item, answer in zip(items, answers, strict=False):
        if answer is None:
            continue
        if not 0 <= answer <= MAX_ANSWER:
            raise ValueError(f'answer out of range: {answer}')
        totals[item.area].append(answer)
    scores: dict[str, int] = {}
    for area, values in totals.items():
        scores[area] = round(100 * sum(values) / (MAX_ANSWER * len(values))) if values else 0
    return scores


def holland_code(scores: Mapping[str, float], length: int = 3) -> str:
    """Top areas by score. Ties keep the R, I, A, S, E, C order."""
    ordered = sorted(AREAS, key=lambda a: (-scores.get(a, 0), AREAS.index(a)))
    return ''.join(ordered[:length])


def summary_sentence(code: str) -> str:
    phrases = [PHRASES[letter] for letter in code if letter in PHRASES]
    if not phrases:
        return ''
    if len(phrases) == 1:
        return f'You {phrases[0]}.'
    return f'You {", ".join(phrases[:-1])}, and {phrases[-1]}.'


def pearson(a: Sequence[float], b: Sequence[float]) -> float | None:
    """Pearson correlation, or None when either profile is flat."""
    n = len(a)
    if n != len(b) or n < 2:
        return None
    mean_a = sum(a) / n
    mean_b = sum(b) / n
    da = [x - mean_a for x in a]
    db = [y - mean_b for y in b]
    var_a = sum(x * x for x in da)
    var_b = sum(y * y for y in db)
    if var_a <= 1e-9 or var_b <= 1e-9:
        return None
    return sum(x * y for x, y in zip(da, db, strict=True)) / math.sqrt(var_a * var_b)


def interest_fit(user: Mapping[str, float], occupation: Mapping[str, float]) -> float:
    """Profile correlation mapped to 0 to 100, where 50 means no relationship."""
    r = pearson([user.get(a, 0) for a in AREAS], [occupation.get(a, 0) for a in AREAS])
    if r is None:
        return 50.0
    return max(0.0, min(100.0, (r + 1.0) * 50.0))


def top_area(profile: Mapping[str, float]) -> str:
    return holland_code(profile, 1)
