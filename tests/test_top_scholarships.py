"""Your top scholarships: CGPA minimums, subject rules, top-university tags and the ranked top five."""

from __future__ import annotations

import dataclasses
from datetime import date

from nicegui.testing import User

from rukh.services import scholarships
from test_study_abroad import check, details, fit
from test_ui import sign_in_demo

OCTOBER = date(2026, 10, 9)


def fit_map(d: scholarships.Details) -> dict[str, scholarships.Fit]:
    return {p.key: scholarships.evaluate(p, d) for p in scholarships.programmes()}


def test_published_cgpa_minimums_are_checked() -> None:
    good = fit('hec-overseas-phase-3', details(stage='graduated', graduation_year=OCTOBER.year - 1, cgpa=3.2))
    assert check(good, 'cgpa').status == 'ok' and 'meets the published minimum of 3.00' in check(good, 'cgpa').text
    low = fit('hec-overseas-phase-3', details(stage='graduated', graduation_year=OCTOBER.year - 1, cgpa=2.8))
    assert low.status == 'not' and low.reason == 'Needs a CGPA of at least 3.0 out of 4.00, or a first division.'
    missing = fit('gks-graduate', details(cgpa=None))
    assert check(missing, 'cgpa').status == 'unknown' and missing.status == 'yes'
    # A 5.0 scale is converted in proportion and the text says it is rough: 3.5 of 5 is 2.8 of 4, above 2.64.
    five = fit('gks-graduate', details(cgpa=3.5, cgpa_scale=5.0))
    assert check(five, 'cgpa').status == 'ok' and 'roughly' in check(five, 'cgpa').text
    assert fit('gks-graduate', details(cgpa=3.2, cgpa_scale=5.0)).status == 'not'  # 2.56 of 4
    # Programmes without a published minimum never invent one.
    assert all(c.key != 'cgpa' for c in fit('erasmus-mundus', details(cgpa=2.0)).checks)


def test_subject_rules_use_their_own_words() -> None:
    business = details(field='business')
    mbzuai = fit('mbzuai-scholarship', business)
    assert mbzuai.status == 'not' and check(mbzuai, 'subject').text.startswith('Only for STEM graduates')
    assert fit('mbzuai-scholarship', details()).status == 'yes'
    ictp = fit('ictp-postgraduate-diploma', details())
    assert check(ictp, 'subject').text == 'Only for physics, mathematics or a related field.'
    azhar = fit('al-azhar-scholarships-pakistan', details(stage='pre_bachelor', field='general'))
    assert check(azhar, 'subject').status == 'unknown' and 'Islamic education' in check(azhar, 'subject').text


def test_top_university_tags_name_the_ranking() -> None:
    assert scholarships.ranking_label() == 'QS World University Rankings 2027'
    tagged = {p.key: p.top_university for p in scholarships.programmes() if p.top_university}
    assert tagged['gates-cambridge'] == scholarships.TopUniversity('University of Cambridge', '6')
    assert tagged['clarendon-fund-oxford'].rank_label == '4th'
    assert tagged['knight-hennessy-scholars'].rank_label == 'joint 2nd'
    assert tagged['epfl-master-excellence'].rank_label == 'joint 22nd'
    assert scholarships.TopUniversity('X', '13').rank_label == '13th'
    assert scholarships.TopUniversity('X', '=41').rank_label == 'joint 41st'
    assert all(1 <= int(u.rank.lstrip('=')) <= 50 for u in tagged.values())
    assert 'erasmus-mundus' not in tagged  # programmes across many universities carry no tag


def test_best_matches_rank_five_programmes_with_reasons() -> None:
    d = details()
    fits = fit_map(d)
    picks = scholarships.best_matches(fits, d, 'Artificial intelligence', ('computing',), today=OCTOBER)
    assert [p.rank for p in picks] == [1, 2, 3, 4, 5]
    assert picks[0].programme.key == 'mbzuai-scholarship'
    assert 'Made for artificial intelligence careers' in [r.label for r in picks[0].reasons]
    scores = [p.score for p in picks]
    assert scores == sorted(scores, reverse=True) and all(0 < s <= 100 for s in scores)
    for pick in picks:
        assert pick.fit.status in ('yes', 'nearly')
        assert pick.score == sum(r.points for r in pick.reasons)
    # Every programme left out scores no higher than the fifth pick, or cannot be applied to yet.
    chosen = {p.programme.key for p in picks}
    everyone = scholarships.best_matches(fits, d, 'Artificial intelligence', ('computing',), limit=200, today=OCTOBER)
    assert all(p.score <= picks[-1].score for p in everyone if p.programme.key not in chosen)
    assert all(fits[p.programme.key].status in ('yes', 'nearly') for p in everyone)


def test_best_matches_follow_the_details() -> None:
    d = details()
    no_career = scholarships.best_matches(fit_map(d), d, today=OCTOBER)
    assert all('careers' not in r.label for p in no_career for r in p.reasons)
    # A low CGPA drops the programmes with a higher published minimum.
    low = details(stage='graduated', graduation_year=OCTOBER.year - 1, cgpa=2.5)
    keys = {p.programme.key for p in scholarships.best_matches(fit_map(low), low, limit=200, today=OCTOBER)}
    assert 'gks-graduate' not in keys and 'hec-overseas-phase-3' not in keys
    # Preferred regions come first.
    asia = dataclasses.replace(d, regions=('Asia',))
    picks = scholarships.best_matches(fit_map(asia), asia, today=OCTOBER)
    assert picks[0].programme.region == 'Asia'
    # A PhD target ranks programmes that offer a PhD.
    phd = details(target_level='phd')
    assert all(scholarships.has_level(p.programme, 'phd')
               for p in scholarships.best_matches(fit_map(phd), phd, today=OCTOBER))


async def test_scholarships_page_shows_the_top_five(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/scholarships?key=erasmus-mundus')
    await user.should_see('Your top 5 scholarships')
    await user.should_see('Every published rule is checked, including CGPA minimums.')
    user.find(marker='pick-1').click()
    await user.should_see('Your number 1 match')
