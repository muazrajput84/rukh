from __future__ import annotations

import pytest

from rukh.domain.skills import DuplicateAliasError, SkillEntry, SkillIndex
from rukh.domain.text import clean_label, join_names, normalise


def test_normalise_keeps_programming_symbols() -> None:
    assert normalise('  C++ ') == 'c++'
    assert normalise('C#') == 'c#'
    assert normalise('A/B Testing') == 'a/b testing'
    assert normalise('Power-BI') == 'power bi'


def test_normalise_unifies_arabic_and_urdu_letters() -> None:
    arabic_keyboard = 'ڈيٹا'  # Arabic yeh
    urdu_keyboard = 'ڈیٹا'  # Farsi yeh used in Urdu
    assert normalise(arabic_keyboard) == normalise(urdu_keyboard)
    assert normalise('تجزِیہ') == normalise('تجزیہ')  # diacritic removed


def test_clean_label_and_join_names() -> None:
    assert clean_label('  Data    cleaning ') == 'Data cleaning'
    assert join_names(['A']) == 'A'
    assert join_names(['A', 'B']) == 'A and B'
    assert join_names(['A', 'B', 'C']) == 'A, B and C'
    assert join_names(['A', 'B', 'C', 'D', 'E']) == 'A, B, C and 2 more'


@pytest.fixture
def index() -> SkillIndex:
    return SkillIndex([
        SkillEntry('sql', 'SQL', aliases=('mysql', 'structured query language')),
        SkillEntry('power-bi', 'Power BI', aliases=('powerbi', 'پاور بی آئی')),
        SkillEntry('data-analysis', 'Data analysis', aliases=('ڈیٹا تجزیہ', 'data ka tajzia')),
        SkillEntry('data-entry', 'Data entry'),
        SkillEntry('excel', 'Microsoft Excel', aliases=('excel', 'ms excel')),
        SkillEntry('r', 'R programming', aliases=('r language',)),
    ])


def test_exact_and_alias_matches(index: SkillIndex) -> None:
    assert index.resolve('MySQL').key == 'sql'
    assert index.resolve('powerbi').key == 'power-bi'
    assert index.resolve('ڈیٹا تجزیہ').key == 'data-analysis'
    assert index.resolve('Data ka tajzia').key == 'data-analysis'


def test_typos_are_recognised(index: SkillIndex) -> None:
    assert index.resolve('excell').key == 'excel'
    assert index.resolve('Powr BI').key == 'power-bi'


def test_ambiguous_or_unknown_text_is_not_resolved(index: SkillIndex) -> None:
    assert index.resolve('data') is None  # could be analysis or entry
    assert index.resolve('kite flying') is None
    assert {m.key for m in index.search('data', limit=5)} >= {'data-analysis', 'data-entry'}


def test_short_queries_do_not_match_fuzzily(index: SkillIndex) -> None:
    assert index.search('q') == []
    assert index.resolve('sql').key == 'sql'


def test_exclude_skips_owned_skills(index: SkillIndex) -> None:
    assert index.search('sql', exclude=['sql']) == []


def test_duplicate_alias_is_rejected() -> None:
    with pytest.raises(DuplicateAliasError):
        SkillIndex([SkillEntry('a', 'Alpha', aliases=('shared',)), SkillEntry('b', 'Beta', aliases=('Shared',))])
