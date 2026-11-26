from __future__ import annotations

import pytest

from rukh.domain.education import EducationItem, EducationRequirement
from rukh.domain.scoring import (
    OccupationProfile,
    Profile,
    SkillRequirement,
    Weights,
    best_next_skill,
    explain,
    rank,
    score,
)

ANALYST = OccupationProfile(
    key='analyst', title='Data analyst', field='Data', isco08='2511', summary='',
    education=EducationRequirement(4),
    riasec={'R': 15, 'I': 85, 'A': 25, 'S': 30, 'E': 40, 'C': 80},
    skills=(
        SkillRequirement('sql', 'SQL', 1.0, True),
        SkillRequirement('excel', 'Microsoft Excel', 1.0, True),
        SkillRequirement('power-bi', 'Power BI', 0.8, True),
        SkillRequirement('python', 'Python', 0.5, False),
    ),
)
NURSE = OccupationProfile(
    key='nurse', title='Registered nurse', field='Health', isco08='2221', summary='',
    education=EducationRequirement(4, ('nursing',), regulated=True),
    riasec={'R': 55, 'I': 65, 'A': 20, 'S': 95, 'E': 30, 'C': 45},
    skills=(SkillRequirement('patient-care', 'Patient care', 1.0, True, 'patient care'),),
)
RELATED = {'tableau': {'power-bi': 0.6}}
ICE = {'R': 20, 'I': 90, 'A': 40, 'S': 60, 'E': 70, 'C': 80}


def profile(skills: set[str], interests: dict[str, int] | None = ICE, level: int | None = 4) -> Profile:
    education = (EducationItem(level, 'computing', title='BS Computer Science'),) if level is not None else ()
    return Profile(frozenset(skills), interests, education, {'tableau': 'Tableau'})


def test_default_weights_are_55_30_15() -> None:
    assert Weights.from_balance().percent() == (55, 30, 15)
    assert Weights.from_balance(0).percent() == (85, 0, 15)
    assert Weights.from_balance(100).percent() == (0, 85, 15)


def test_missing_parts_are_left_out_and_weights_still_sum_to_one() -> None:
    no_interests = Weights.from_balance(35, has_interests=False)
    assert no_interests.percent() == (85, 0, 15)
    nothing = Weights.from_balance(35, has_interests=False, has_education=False)
    assert nothing.percent() == (100, 0, 0)
    for w in (no_interests, nothing, Weights.from_balance(35, has_education=False)):
        assert w.skills + w.interests + w.education == pytest.approx(1.0)


def test_score_is_the_weighted_sum_of_the_three_fits() -> None:
    weights = Weights.from_balance()
    result = score(ANALYST, profile({'sql', 'excel'}), weights, RELATED)
    assert result.skill_fit == pytest.approx(100 * 2.0 / 3.3)
    expected = (weights.skills * result.skill_fit + weights.interests * (result.interest_fit or 0)
                + weights.education * 100)
    assert result.score == pytest.approx(expected)
    assert 0 <= result.score <= 100


def test_adding_a_skill_never_lowers_the_score() -> None:
    weights = Weights.from_balance()
    before = score(ANALYST, profile({'sql'}), weights, RELATED)
    for extra in ('excel', 'power-bi', 'python', 'unrelated'):
        after = score(ANALYST, profile({'sql', extra}), weights, RELATED)
        assert after.score >= before.score


def test_related_skill_gives_partial_credit() -> None:
    weights = Weights.from_balance()
    without = score(ANALYST, profile({'sql'}), weights, RELATED)
    with_tableau = score(ANALYST, profile({'sql', 'tableau'}), weights, RELATED)
    coverage = {c.requirement.key: c for c in with_tableau.coverage}
    assert coverage['power-bi'].credit == pytest.approx(0.6)
    assert coverage['power-bi'].via == 'tableau'
    assert with_tableau.skill_fit > without.skill_fit


def test_best_next_skill_is_the_largest_counterfactual_gain() -> None:
    weights = Weights.from_balance()
    person = profile({'sql'})
    result = score(ANALYST, person, weights, RELATED)
    best = best_next_skill(result, person, RELATED)
    assert best is not None and best.key == 'excel'  # heaviest missing essential skill
    rescored = score(ANALYST, person.with_skill('excel'), weights, RELATED)
    assert best.score_after == pytest.approx(rescored.score)
    for other in ('power-bi', 'python'):
        assert score(ANALYST, person.with_skill(other), weights, RELATED).score <= best.score_after


def test_no_next_skill_when_everything_is_listed() -> None:
    person = profile({'sql', 'excel', 'power-bi', 'python'})
    result = score(ANALYST, person, Weights.from_balance(), RELATED)
    assert result.skill_fit == pytest.approx(100)
    assert best_next_skill(result, person, RELATED) is None


def test_reasons_cover_skills_interests_and_education() -> None:
    person = profile({'sql', 'excel', 'tableau'})
    result = score(ANALYST, person, Weights.from_balance(), RELATED)
    factors = explain(result, person)
    texts = [f.text for f in factors]
    assert 'You have 2 of its 3 core skills: SQL and Microsoft Excel' in texts
    assert 'No Power BI yet, though your Tableau partly counts' in texts
    assert any('Investigative interest suits this work' in t for t in texts)
    assert 'Your BS Computer Science meets the usual entry level' in texts
    assert all(f.points > 0 for f in factors)
    assert len(factors) <= 5


def test_regulated_career_explains_the_degree_it_needs() -> None:
    person = profile({'sql'})
    result = score(NURSE, person, Weights.from_balance(), RELATED)
    assert result.education_fit == 0
    texts = [f.text for f in explain(result, person)]
    assert 'Needs a bachelor’s degree in nursing, a regulated profession in Pakistan' in texts
    assert 'No patient care yet' in texts


def test_ranking_is_sorted_by_score() -> None:
    results = rank([NURSE, ANALYST], profile({'sql', 'excel'}), Weights.from_balance(), RELATED)
    assert [r.occupation.key for r in results] == ['analyst', 'nurse']
    assert results[0].score >= results[1].score


def test_interest_weight_is_zero_without_a_test() -> None:
    weights = Weights.from_balance(35, has_interests=False)
    result = score(ANALYST, profile({'sql'}, interests=None), weights, RELATED)
    assert result.interest_fit is None
    assert result.score == pytest.approx(weights.skills * result.skill_fit + weights.education * 100)
