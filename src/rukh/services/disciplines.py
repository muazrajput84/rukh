"""Degree programmes offered by Pakistani universities (disciplines.json): the list a student picks their field of
study from, the broader field each one counts as for career and scholarship fit, and the course-outline skills
suggested for it, so a BS Mathematics student is offered Linear algebra and Real analysis rather than Git."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache

from rukh.db.seed import load_starter
from rukh.domain.education import FIELDS
from rukh.domain.text import normalise


@dataclass(frozen=True, slots=True)
class Discipline:
    key: str
    label: str
    field: str
    words: tuple[str, ...]
    skills: tuple[str, ...]


@cache
def _all() -> dict[str, Discipline]:
    data = load_starter('disciplines.json')
    found: dict[str, Discipline] = {}
    for item in data['disciplines']:
        field = item['field'] if item['field'] in FIELDS else 'other'
        found[item['key']] = Discipline(item['key'], item['label'], field, tuple(item.get('words', [])),
                                        tuple(item.get('skills', [])))
    return found


def get(key: str | None) -> Discipline | None:
    return _all().get(key or '')


def options() -> dict[str, str]:
    """Key to label, in the order they are listed: computing first, then engineering, sciences, health, business,
    social sciences, languages, law, education, arts and agriculture."""
    return {d.key: d.label for d in _all().values()}


def label(key: str | None, field: str = '') -> str:
    """The programme's name, or the broad field's name for an entry saved before programmes were listed."""
    found = get(key)
    if found is not None:
        return found.label
    return FIELDS.get(field, 'Other')


def guess(title: str) -> str | None:
    """The programme a degree name points to, for example 'BS Mathematics' to mathematics. The longest matching words
    win, so 'BS Software Engineering' is software engineering rather than any other engineering."""
    text = f' {normalise(re.sub(r"[()]", " ", title or ""))} '
    best: tuple[int, str] | None = None
    for discipline in _all().values():
        for word in discipline.words:
            if f' {normalise(word)} ' in text and (best is None or len(word) > best[0]):
                best = (len(word), discipline.key)
    return best[1] if best else None


def for_field(field: str) -> str | None:
    """The first programme listed under a broad field, for older entries that only have the field."""
    return next((d.key for d in _all().values() if d.field == field and d.key != 'other'), None)


def suggested_skills(key: str | None, catalogue: set[str]) -> list[str]:
    """The course-outline skills for a programme that the skills list in use knows, most useful first."""
    found = get(key)
    if found is None:
        return []
    return [skill for skill in found.skills if skill in catalogue]
