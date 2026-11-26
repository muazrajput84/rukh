"""Match Score, plain-language reasons and the Best Next Skill.

Match Score = w_skills x Skill fit + w_interests x Interest fit + w_education x Education fit, from 0 to 100.
With the default balance of 35 the weights are 55%, 30% and 15%. The score shows fit; it is not a probability.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace

from rukh.domain import riasec
from rukh.domain.education import (
    EducationFit,
    EducationItem,
    EducationRequirement,
    education_fit,
    requirement_text,
)
from rukh.domain.text import join_names

SKILLS_SHARE = 0.85
EDUCATION_SHARE = 0.15
DEFAULT_BALANCE = 35
INTEREST_POSITIVE_FROM = 60.0

Related = Mapping[str, Mapping[str, float]]


@dataclass(frozen=True, slots=True)
class SkillRequirement:
    key: str
    label: str
    weight: float
    essential: bool
    inline: str = ''

    @property
    def phrase(self) -> str:
        return self.inline or self.label


@dataclass(frozen=True, slots=True)
class OccupationProfile:
    key: str
    title: str
    field: str
    isco08: str
    summary: str
    education: EducationRequirement
    riasec: Mapping[str, float]
    skills: tuple[SkillRequirement, ...]
    tasks: tuple[str, ...] = ()

    @property
    def total_weight(self) -> float:
        return sum(s.weight for s in self.skills)


@dataclass(frozen=True, slots=True)
class Profile:
    skills: frozenset[str] = frozenset()
    interests: Mapping[str, float] | None = None
    education: tuple[EducationItem, ...] = ()
    skill_labels: Mapping[str, str] = field(default_factory=dict)

    def with_skill(self, key: str) -> Profile:
        return replace(self, skills=self.skills | {key})


@dataclass(frozen=True, slots=True)
class Weights:
    skills: float
    interests: float
    education: float

    @classmethod
    def from_balance(cls, balance: int = DEFAULT_BALANCE, *, has_interests: bool = True,
                     has_education: bool = True) -> Weights:
        """Balance runs from 0 (skills only) to 100 (interests only); education keeps its fixed share."""
        t = min(100, max(0, balance)) / 100.0
        skills = SKILLS_SHARE * (1.0 - t)
        interests = SKILLS_SHARE * t
        education = EDUCATION_SHARE
        if not has_interests:
            skills, interests = SKILLS_SHARE, 0.0
        if not has_education:
            education = 0.0
        total = skills + interests + education
        if total <= 0:
            return cls(1.0, 0.0, 0.0)
        return cls(skills / total, interests / total, education / total)

    def percent(self) -> tuple[int, int, int]:
        return round(self.skills * 100), round(self.interests * 100), round(self.education * 100)


@dataclass(frozen=True, slots=True)
class SkillCoverage:
    requirement: SkillRequirement
    credit: float
    via: str | None = None

    @property
    def complete(self) -> bool:
        return self.credit >= 1.0


@dataclass(frozen=True, slots=True)
class MatchResult:
    occupation: OccupationProfile
    score: float
    skill_fit: float
    interest_fit: float | None
    education: EducationFit | None
    weights: Weights
    coverage: tuple[SkillCoverage, ...]

    @property
    def education_fit(self) -> float | None:
        return None if self.education is None else self.education.value

    @property
    def rounded(self) -> int:
        return round(self.score)

    @property
    def have(self) -> list[SkillCoverage]:
        return [c for c in self.coverage if c.complete]

    @property
    def gaps(self) -> list[SkillCoverage]:
        """Skills still to learn, most important first."""
        missing = [c for c in self.coverage if not c.complete]
        return sorted(missing, key=lambda c: (not c.requirement.essential, -c.requirement.weight * (1 - c.credit),
                                              c.requirement.label))


@dataclass(frozen=True, slots=True)
class Factor:
    kind: str
    positive: bool
    text: str
    points: float


@dataclass(frozen=True, slots=True)
class NextSkill:
    key: str
    label: str
    essential: bool
    skill_fit_before: float
    skill_fit_after: float
    score_before: float
    score_after: float

    @property
    def gain(self) -> float:
        return self.score_after - self.score_before


def _reach(skills: Iterable[str], related: Related) -> dict[str, tuple[float, str]]:
    """Partial credit that owned skills give to other skills, keeping the strongest source."""
    reach: dict[str, tuple[float, str]] = {}
    for owned in skills:
        for target, strength in related.get(owned, {}).items():
            if strength > reach.get(target, (0.0, ''))[0]:
                reach[target] = (min(0.95, float(strength)), owned)
    return reach


def score(occupation: OccupationProfile, profile: Profile, weights: Weights, related: Related) -> MatchResult:
    reach = _reach(profile.skills, related)
    coverage: list[SkillCoverage] = []
    earned = 0.0
    for req in occupation.skills:
        if req.key in profile.skills:
            cov = SkillCoverage(req, 1.0)
        elif req.key in reach:
            strength, source = reach[req.key]
            cov = SkillCoverage(req, strength, source)
        else:
            cov = SkillCoverage(req, 0.0)
        coverage.append(cov)
        earned += req.weight * cov.credit
    total = occupation.total_weight
    skill_fit = 100.0 * earned / total if total > 0 else 0.0

    interest = None
    if profile.interests is not None and weights.interests > 0:
        interest = riasec.interest_fit(profile.interests, occupation.riasec)

    edu = education_fit(profile.education, occupation.education) if weights.education > 0 else None

    value = weights.skills * skill_fit
    value += weights.interests * (interest if interest is not None else 0.0)
    value += weights.education * (edu.value if edu is not None else 0.0)
    return MatchResult(occupation, max(0.0, min(100.0, value)), skill_fit, interest, edu, weights, tuple(coverage))


def rank(occupations: Iterable[OccupationProfile], profile: Profile, weights: Weights,
         related: Related) -> list[MatchResult]:
    results = [score(o, profile, weights, related) for o in occupations]
    return sorted(results, key=lambda r: (-round(r.score, 6), r.occupation.title))


def best_next_skill(result: MatchResult, profile: Profile, related: Related) -> NextSkill | None:
    """The missing skill that would raise this Match Score the most (a counterfactual). None when no missing skill
    would raise it, for example when the balance puts all the weight on interests."""
    best: tuple[float, bool, float, str] | None = None
    chosen: tuple[SkillRequirement, MatchResult] | None = None
    for cov in result.coverage:
        if cov.complete:
            continue
        req = cov.requirement
        after = score(result.occupation, profile.with_skill(req.key), result.weights, related)
        rank_key = (after.score - result.score, req.essential, req.weight, req.label)
        if best is None or rank_key[:3] > best[:3]:
            best = rank_key
            chosen = (req, after)
    if chosen is None or best is None or best[0] <= 1e-9:
        return None
    req, after = chosen
    return NextSkill(req.key, req.label, req.essential, result.skill_fit, after.skill_fit, result.score, after.score)


def _skill_factors(result: MatchResult, profile: Profile) -> tuple[list[Factor], list[Factor]]:
    positives: list[Factor] = []
    negatives: list[Factor] = []
    w = result.weights.skills
    total = result.occupation.total_weight
    if w <= 0 or total <= 0:
        return positives, negatives

    have = sorted(result.have, key=lambda c: (not c.requirement.essential, -c.requirement.weight))
    essentials = [c for c in result.coverage if c.requirement.essential]
    essential_have = [c for c in have if c.requirement.essential]
    earned_points = w * result.skill_fit
    if essential_have:
        names = [c.requirement.label for c in essential_have]
        if len(names) <= 2:
            text = f'You have {len(names)} of its {len(essentials)} core skills: {join_names(names)}'
        else:
            text = f'You have {len(names)} of its {len(essentials)} core skills, including {join_names(names[:2])}'
        positives.append(Factor('skills', True, text, earned_points))
    elif have:
        names = [c.requirement.label for c in have]
        verb = 'helps' if len(names) == 1 else 'help'
        positives.append(Factor('skills', True, f'{join_names(names, 2)} {verb} in this work', earned_points))
    elif result.skill_fit > 0:
        positives.append(Factor('skills', True, 'Some of your skills partly count toward this work', earned_points))

    gaps = [c for c in result.gaps if c.requirement.essential]
    for cov in gaps[:2]:
        lost = w * 100.0 * cov.requirement.weight * (1.0 - cov.credit) / total
        if cov.via:
            source = profile.skill_labels.get(cov.via, cov.via)
            text = f'No {cov.requirement.phrase} yet, though your {source} partly counts'
        else:
            text = f'No {cov.requirement.phrase} yet'
        negatives.append(Factor('skills', False, text, lost))
    rest = gaps[2:]
    if rest:
        lost = sum(w * 100.0 * c.requirement.weight * (1.0 - c.credit) / total for c in rest)
        count = len(rest)
        noun = 'core skill' if count == 1 else 'core skills'
        text = f'{count} other {noun} missing, such as {rest[0].requirement.phrase}'
        negatives.append(Factor('skills_rest', False, text, lost))
    return positives, negatives


def _interest_factor(result: MatchResult, profile: Profile) -> Factor | None:
    fit = result.interest_fit
    if fit is None or profile.interests is None:
        return None
    w = result.weights.interests
    user_top = riasec.holland_code(profile.interests)
    occ_code = riasec.holland_code(result.occupation.riasec)
    if fit >= INTEREST_POSITIVE_FROM:
        shared = next((a for a in occ_code if a in user_top), None)
        if shared:
            text = f'Your {riasec.NAMES[shared]} interest suits this work'
        else:
            text = 'Your interests broadly fit this work'
        return Factor('interests', True, text, w * fit)
    occ_top = occ_code[0]
    if occ_top not in user_top:
        text = f'This work is mostly {riasec.NAMES[occ_top]}, which is not among your top interests'
    else:
        text = 'Your overall interest pattern differs from this work'
    return Factor('interests', False, text, w * (100.0 - fit))


def _education_factor(result: MatchResult) -> Factor | None:
    edu = result.education
    if edu is None:
        return None
    w = result.weights.education
    req = result.occupation.education
    title = edu.item.title or 'qualification'
    if edu.reason == 'met':
        return Factor('education', True, f'Your {title} meets the usual entry level', w * edu.value)
    if edu.reason == 'in_progress':
        return Factor('education', True, f'Your {title} meets the usual entry level once you finish it',
                      w * edu.value)
    lost = w * (100.0 - edu.value)
    if edu.reason == 'regulated':
        return Factor('education', False, f'Needs {requirement_text(req)}, a regulated profession in Pakistan', lost)
    if edu.reason == 'field':
        return Factor('education', False, 'Your field of study is less common for this work', lost)
    return Factor('education', False, f'Usually needs {requirement_text(req)}', lost)


def explain(result: MatchResult, profile: Profile, limit: int = 5) -> list[Factor]:
    """Reasons for a Match Score. Points show how much each reason adds to or keeps from the score."""
    positives, negatives = _skill_factors(result, profile)
    for extra in (_interest_factor(result, profile), _education_factor(result)):
        if extra is None:
            continue
        (positives if extra.positive else negatives).append(extra)
    positives = [f for f in sorted(positives, key=lambda f: -f.points) if f.points >= 0.5]
    negatives = [f for f in sorted(negatives, key=lambda f: (f.kind == 'skills_rest', -f.points)) if f.points >= 0.5]
    shown_pos = positives[:3]
    shown_neg = negatives[:max(2, limit - len(shown_pos))]
    return (shown_pos + shown_neg)[:limit]


def build_profile(skills: Iterable[str], interests: Mapping[str, float] | None,
                  education: Sequence[EducationItem], skill_labels: Mapping[str, str] | None = None) -> Profile:
    return Profile(frozenset(skills), dict(interests) if interests else None, tuple(education),
                   dict(skill_labels or {}))
