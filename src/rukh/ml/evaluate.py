"""Offline evaluation of the career ranking.

Each labelled profile lists the careers that suit it, with a grade (1 relevant, 2 very relevant, 3 best fit).
A ranking method orders every career in the catalogue for the profile, and three standard measures compare the
order with the labels:

    Hit@3    share of profiles with at least one relevant career in the top 3
    NDCG@5   normalised discounted cumulative gain over the top 5, which rewards putting the best careers first
    MRR      mean reciprocal rank of the first relevant career

Labelled profiles come from a JSON Lines file, one profile per line:

    {"id": "p01", "skills": ["Python", "SQL"], "interests": {"R": 20, "I": 80, "A": 30, "S": 40, "E": 50, "C": 70},
     "education": [{"level": 4, "field": "computing", "in_progress": true}],
     "relevant": {"data-analyst": 3, "data-scientist": 2}}

Skills may be catalogue keys or any name Rukh recognises. "interests" and "education" may be left out.
"relevant" may also be a plain list of career keys, each counted as grade 1.

Without real labels, synthetic profiles can be generated from the catalogue itself. They check that the ranking
behaves sensibly; they cannot show how well it works for real students, because they are built from the same data
the formula reads.
"""

from __future__ import annotations

import json
import math
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from rukh.domain import riasec
from rukh.domain.education import FIELDS, EducationItem
from rukh.domain.scoring import Profile, Weights, build_profile, rank
from rukh.services.catalog import Catalog

HIT_K = 3
NDCG_K = 5
RANDOM_REPEATS = 20
SYNTHETIC_NOTE = ('Synthetic profiles are generated from the catalogue itself, so they check that the ranking behaves '
                  'sensibly; they do not measure accuracy for real students. Labelled profiles from a pilot study are '
                  'needed for that.')


class EvaluationError(Exception):
    """The labelled data could not be read."""


@dataclass(frozen=True, slots=True)
class LabelledProfile:
    id: str
    profile: Profile
    relevance: dict[str, int] = field(default_factory=dict)


Ranker = Callable[[LabelledProfile, Catalog], list[str]]


# Measures


def hit_at(ranked: Sequence[str], relevance: dict[str, int], k: int = HIT_K) -> float:
    return 1.0 if any(relevance.get(key, 0) > 0 for key in ranked[:k]) else 0.0


def ndcg_at(ranked: Sequence[str], relevance: dict[str, int], k: int = NDCG_K) -> float:
    gains = [(2 ** relevance.get(key, 0) - 1) / math.log2(i + 2) for i, key in enumerate(ranked[:k])]
    ideal_grades = sorted((g for g in relevance.values() if g > 0), reverse=True)[:k]
    ideal = sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(ideal_grades))
    return sum(gains) / ideal if ideal > 0 else 0.0


def reciprocal_rank(ranked: Sequence[str], relevance: dict[str, int]) -> float:
    for position, key in enumerate(ranked, start=1):
        if relevance.get(key, 0) > 0:
            return 1.0 / position
    return 0.0


def measure(rankings: Sequence[tuple[Sequence[str], dict[str, int]]]) -> dict[str, float]:
    if not rankings:
        return {'hit_at_3': 0.0, 'ndcg_at_5': 0.0, 'mrr': 0.0}
    n = len(rankings)
    return {'hit_at_3': round(sum(hit_at(r, rel) for r, rel in rankings) / n, 4),
            'ndcg_at_5': round(sum(ndcg_at(r, rel) for r, rel in rankings) / n, 4),
            'mrr': round(sum(reciprocal_rank(r, rel) for r, rel in rankings) / n, 4)}


# Ranking methods


def formula(profile: LabelledProfile, catalog: Catalog, balance: int = 35) -> list[str]:
    p = profile.profile
    weights = Weights.from_balance(balance, has_interests=p.interests is not None, has_education=bool(p.education))
    return [r.occupation.key for r in rank(catalog.occupation_list(), p, weights, catalog.related)]


def skills_only(profile: LabelledProfile, catalog: Catalog) -> list[str]:
    return [r.occupation.key for r in rank(catalog.occupation_list(), profile.profile, Weights(1.0, 0.0, 0.0),
                                           catalog.related)]


def interests_only(profile: LabelledProfile, catalog: Catalog) -> list[str]:
    interests = profile.profile.interests
    occupations = catalog.occupation_list()
    if interests is None:
        return sorted(o.key for o in occupations)
    return [o.key for o in sorted(occupations, key=lambda o: (-riasec.interest_fit(interests, o.riasec), o.title))]


def skill_overlap(profile: LabelledProfile, catalog: Catalog) -> list[str]:
    """Plain Jaccard overlap of skill sets, with no weights, related skills, interests or education."""
    owned = profile.profile.skills

    def jaccard(keys: set[str]) -> float:
        union = owned | keys
        return len(owned & keys) / len(union) if union else 0.0

    occupations = catalog.occupation_list()
    return [o.key for o in sorted(occupations, key=lambda o: (-jaccard({s.key for s in o.skills}), o.title))]


BASELINES: dict[str, Ranker] = {
    'Rukh formula': formula,
    'Skills only': skills_only,
    'Interests only': interests_only,
    'Skill overlap (Jaccard)': skill_overlap,
}


def random_order(profiles: Sequence[LabelledProfile], catalog: Catalog, seed: int) -> dict[str, float]:
    """Expected scores of a random order, averaged over repeated shuffles."""
    rng = random.Random(seed)
    keys = list(catalog.occupations)
    totals = {'hit_at_3': 0.0, 'ndcg_at_5': 0.0, 'mrr': 0.0}
    for _ in range(RANDOM_REPEATS):
        runs = []
        for profile in profiles:
            order = keys[:]
            rng.shuffle(order)
            runs.append((order, profile.relevance))
        for name, value in measure(runs).items():
            totals[name] += value / RANDOM_REPEATS
    return {name: round(value, 4) for name, value in totals.items()}


def evaluate(profiles: Sequence[LabelledProfile], catalog: Catalog, *, seed: int = 7,
             extra: dict[str, dict[str, float]] | None = None) -> dict[str, dict[str, float]]:
    results = {name: measure([(ranker(p, catalog), p.relevance) for p in profiles])
               for name, ranker in BASELINES.items()}
    results['Random order'] = random_order(profiles, catalog, seed)
    results.update(extra or {})
    return results


# Data


def _skill_keys(values: Sequence[str], catalog: Catalog) -> set[str]:
    keys = set()
    for value in values:
        if value in catalog.skills:
            keys.add(value)
            continue
        match = catalog.index.resolve(str(value))
        if match is not None:
            keys.add(match.key)
    return keys


def parse(record: dict[str, Any], catalog: Catalog, line: int = 0) -> LabelledProfile:
    try:
        skills = _skill_keys(record.get('skills', []), catalog)
        interests = record.get('interests')
        if interests is not None:
            interests = {letter: float(interests[letter]) for letter in 'RIASEC'}
        education = tuple(EducationItem(int(e['level']), str(e.get('field', 'other')), bool(e.get('in_progress')))
                          for e in record.get('education', []))
        relevant = record['relevant']
        relevance = {str(k): 1 for k in relevant} if isinstance(relevant, list) else \
            {str(k): int(v) for k, v in relevant.items()}
    except (KeyError, TypeError, ValueError) as error:
        raise EvaluationError(f'Line {line}: {error.__class__.__name__} in the profile ({error}).') from error
    relevance = {k: v for k, v in relevance.items() if k in catalog.occupations and v > 0}
    labels = {k: catalog.skills[k].label for k in skills}
    return LabelledProfile(str(record.get('id', line)), build_profile(skills, interests, education, labels), relevance)


def load_jsonl(path: Path, catalog: Catalog) -> list[LabelledProfile]:
    if not path.exists():
        raise EvaluationError(f'{path} does not exist.')
    profiles = []
    for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as error:
            raise EvaluationError(f'Line {number} is not valid JSON: {error.msg}.') from error
        profile = parse(record, catalog, number)
        if profile.relevance:
            profiles.append(profile)
    if not profiles:
        raise EvaluationError('No profile in the file names a career from the catalogue as relevant.')
    return profiles


def _weighted_jaccard(a: dict[str, float], b: dict[str, float]) -> float:
    keys = a.keys() | b.keys()
    union = sum(max(a.get(k, 0.0), b.get(k, 0.0)) for k in keys)
    return sum(min(a.get(k, 0.0), b.get(k, 0.0)) for k in keys) / union if union else 0.0


def synthetic(catalog: Catalog, count: int = 300, seed: int = 7) -> list[LabelledProfile]:
    """Noisy student profiles built around catalogue careers. The source career is the best fit (grade 2);
    careers that share most of its skills count as relevant (grade 1)."""
    rng = random.Random(seed)
    occupations = catalog.occupation_list()
    rng.shuffle(occupations)
    all_skills = list(catalog.skills)
    weights = {o.key: {s.key: s.weight for s in o.skills} for o in occupations}
    profiles = []
    for i in range(count):
        occ = occupations[i % len(occupations)]
        skills = {s.key for s in occ.skills if rng.random() < (0.45 if s.essential else 0.2)}
        skills |= set(rng.sample(all_skills, k=min(3, len(all_skills))))
        interests = None
        if rng.random() > 0.2:
            interests = {k: max(0.0, min(100.0, v + rng.gauss(0, 15))) for k, v in occ.riasec.items()}
        education: tuple[EducationItem, ...] = ()
        if rng.random() > 0.1:
            req = occ.education
            level = req.level if rng.random() < 0.7 else max(0, req.level - 1)
            fields = list(req.fields)
            study = fields[0] if fields and rng.random() < 0.8 else rng.choice(list(FIELDS))
            education = (EducationItem(level, study, rng.random() < 0.3),)
        relevance = {occ.key: 2}
        for other in occupations:
            if other.key != occ.key and _weighted_jaccard(weights[occ.key], weights[other.key]) >= 0.5:
                relevance[other.key] = 1
        labels = {k: catalog.skills[k].label for k in skills if k in catalog.skills}
        profiles.append(LabelledProfile(f'synthetic-{i + 1}', build_profile(skills, interests, education, labels),
                                        relevance))
    return profiles


def report(results: dict[str, dict[str, float]], *, dataset: str, profiles: int, synthetic_data: bool,
           seed: int) -> dict[str, Any]:
    return {
        'created_at': datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'dataset': {'name': dataset, 'profiles': profiles, 'synthetic': synthetic_data, 'seed': seed},
        'measures': {'hit_at_3': 'Hit@3', 'ndcg_at_5': 'NDCG@5', 'mrr': 'MRR'},
        'methods': results,
        'note': SYNTHETIC_NOTE if synthetic_data else 'Measured on labelled profiles supplied by the team.',
    }


def write_report(data: dict[str, Any], folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / 'evaluation.json'
    path.write_text(json.dumps(data, indent=2), encoding='utf-8')
    return path


def table(results: dict[str, dict[str, float]]) -> str:
    """A plain text table for the command line."""
    width = max(len(name) for name in results) + 2
    lines = [f'{"Method":<{width}}{"Hit@3":>8}{"NDCG@5":>9}{"MRR":>8}']
    for name, values in results.items():
        lines.append(f'{name:<{width}}{values["hit_at_3"]:>8.3f}{values["ndcg_at_5"]:>9.3f}{values["mrr"]:>8.3f}')
    return '\n'.join(lines)
