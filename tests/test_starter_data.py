"""Checks on the starter catalogue files, so data edits cannot silently break matching."""

from __future__ import annotations

import re

from rukh.db.seed import load_starter
from rukh.domain.education import FIELDS, LEVELS
from rukh.domain.riasec import AREAS
from rukh.domain.skills import SkillEntry, SkillIndex


def _skills() -> list[dict]:
    return load_starter('skills.json')['skills']


def _occupations() -> list[dict]:
    return load_starter('occupations.json')['occupations']


def test_skill_keys_are_unique_and_aliases_do_not_collide() -> None:
    skills = _skills()
    keys = [s['key'] for s in skills]
    assert len(keys) == len(set(keys))
    index = SkillIndex(SkillEntry(s['key'], s['label'], s.get('kind', 'technical'), tuple(s.get('aliases', [])))
                       for s in skills)
    assert len(index) == len(skills)


def test_skill_kinds_and_related_links_are_valid() -> None:
    keys = {s['key'] for s in _skills()}
    for skill in _skills():
        assert skill.get('kind', 'technical') in {'technical', 'soft'}
        for target, strength in skill.get('related', {}).items():
            assert target in keys, (skill['key'], target)
            assert 0 < strength < 1


def test_occupations_are_complete() -> None:
    keys = {s['key'] for s in _skills()}
    seen = set()
    for occ in _occupations():
        assert occ['key'] not in seen
        seen.add(occ['key'])
        assert re.fullmatch(r'\d{4}', occ['isco08']), occ['key']
        assert occ['education']['level'] in LEVELS
        assert all(f in FIELDS for f in occ['education']['fields'])
        if occ['education']['regulated']:
            assert occ['education']['fields'], f'{occ["key"]} is regulated but lists no field'
        assert set(occ['riasec']) == set(AREAS)
        assert all(0 <= v <= 100 for v in occ['riasec'].values())
        skill_keys = [s['key'] for s in occ['skills']]
        assert len(skill_keys) == len(set(skill_keys)), occ['key']
        assert all(k in keys for k in skill_keys), occ['key']
        essentials = [s for s in occ['skills'] if s['essential']]
        assert len(essentials) >= 3, occ['key']
        assert all(0 < s['weight'] <= 1 for s in occ['skills'])
        assert occ['summary'] and len(occ['tasks']) >= 3


def test_interest_items_are_balanced() -> None:
    items = load_starter('interest_items.json')['items']
    assert len(items) == 30
    assert [i['number'] for i in items] == list(range(1, 31))
    for area in AREAS:
        assert sum(1 for i in items if i['area'] == area) == 5


def test_catalogue_covers_many_fields() -> None:
    fields = {occ['field'] for occ in _occupations()}
    assert len(_occupations()) >= 30
    assert len(fields) >= 12
