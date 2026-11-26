from __future__ import annotations

import pytest

from rukh.domain import riasec
from rukh.domain.education import EducationItem, EducationRequirement, education_fit, requirement_text
from rukh.domain.riasec import InterestItem

BS = EducationRequirement(level=4)
PHARM_D = EducationRequirement(level=4, fields=('pharmacy',), regulated=True)
ANALYST = EducationRequirement(level=4, fields=('computing', 'maths-stats'))


def test_no_education_gives_no_fit() -> None:
    assert education_fit([], BS) is None


def test_meeting_the_level_gives_full_fit() -> None:
    fit = education_fit([EducationItem(4, 'computing')], BS)
    assert fit is not None and fit.value == 100 and fit.reason == 'met'


def test_each_missing_level_costs_25_points() -> None:
    fit = education_fit([EducationItem(2, 'computing')], BS)
    assert fit is not None and fit.value == 50 and fit.reason == 'below' and fit.gap == 2


def test_in_progress_degree_is_slightly_lower() -> None:
    fit = education_fit([EducationItem(4, 'computing', in_progress=True)], BS)
    assert fit is not None and fit.value == 95 and fit.reason == 'in_progress'


def test_best_of_several_qualifications_is_used() -> None:
    fit = education_fit([EducationItem(2, 'computing'), EducationItem(4, 'computing', in_progress=True)], BS)
    assert fit is not None and fit.value == 95


def test_regulated_profession_needs_its_own_degree() -> None:
    fit = education_fit([EducationItem(4, 'computing')], PHARM_D)
    assert fit is not None and fit.value == 0 and fit.reason == 'regulated'
    assert education_fit([EducationItem(4, 'pharmacy')], PHARM_D).value == 100  # type: ignore[union-attr]
    assert requirement_text(PHARM_D) == 'a bachelor’s degree in pharmacy (Pharm-D)'


def test_unusual_field_costs_15_points() -> None:
    fit = education_fit([EducationItem(4, 'law')], ANALYST)
    assert fit is not None and fit.value == 85 and fit.reason == 'field'


ITEMS = [InterestItem(i + 1, area, f'item {i}') for i, area in enumerate(riasec.AREAS * 5)]


def test_scores_scale_to_100() -> None:
    answers = [4 if item.area == 'I' else 0 for item in ITEMS]
    scores = riasec.score_answers(ITEMS, answers)
    assert scores['I'] == 100
    assert scores['R'] == 0


def test_partial_answers_use_answered_items_only() -> None:
    answers: list[int | None] = [None] * len(ITEMS)
    answers[0] = 2  # one Realistic item, answered "Unsure"
    assert riasec.score_answers(ITEMS, answers)['R'] == 50


def test_out_of_range_answer_is_rejected() -> None:
    with pytest.raises(ValueError):
        riasec.score_answers(ITEMS, [5] * len(ITEMS))


def test_holland_code_order_and_ties() -> None:
    assert riasec.holland_code({'R': 10, 'I': 90, 'A': 20, 'S': 30, 'E': 70, 'C': 80}) == 'ICE'
    assert riasec.holland_code({a: 50 for a in riasec.AREAS}) == 'RIA'


def test_interest_fit_behaviour() -> None:
    user = {'R': 10, 'I': 90, 'A': 20, 'S': 30, 'E': 70, 'C': 80}
    assert riasec.interest_fit(user, user) == pytest.approx(100)
    opposite = {a: 100 - v for a, v in user.items()}
    assert riasec.interest_fit(user, opposite) == pytest.approx(0)
    assert riasec.interest_fit({a: 50 for a in riasec.AREAS}, user) == 50


def test_summary_sentence_reads_naturally() -> None:
    sentence = riasec.summary_sentence('ICE')
    assert sentence.startswith('You enjoy working with ideas and data (Investigative), like clear procedures')
    assert sentence.endswith('and are comfortable leading and persuading others (Enterprising).')
