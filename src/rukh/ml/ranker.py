"""An optional learning-to-rank model (LightGBM LambdaRank) trained on labelled profiles.

The live app always ranks with the transparent formula, because every Match Score must be explainable factor by
factor. This model exists to answer a research question for the project report: does a trained ranker built on the
same inputs order careers better than the formula? It is compared with the formula using cross-validation, so no
profile is scored by a model that saw it during training.

Features for each (profile, career) pair are the formula's own parts plus a few simple counts, so the comparison is
about how the parts are combined, not about extra information.

Needs the optional machine learning packages:  uv sync --extra ml
"""

from __future__ import annotations

import json
import random
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from rukh.domain.scoring import MatchResult, Weights, score
from rukh.ml.evaluate import LabelledProfile, formula, measure
from rukh.services.catalog import Catalog

FEATURES = (
    'skill_fit', 'interest_fit', 'has_interests', 'education_fit', 'has_education', 'core_share', 'extra_share',
    'core_missing', 'partial_share', 'skill_overlap', 'career_size',
)
PARAMS: dict[str, Any] = {
    'objective': 'lambdarank', 'metric': 'ndcg', 'ndcg_eval_at': [3, 5], 'learning_rate': 0.05, 'num_leaves': 15,
    'min_data_in_leaf': 10, 'feature_fraction': 0.9, 'verbose': -1,
}
ROUNDS = 150
MAX_CANDIDATES = 60


class RankerUnavailable(Exception):
    """LightGBM or NumPy is not installed."""


def _libraries() -> tuple[Any, Any]:
    try:
        import lightgbm
        import numpy
    except ImportError as error:
        raise RankerUnavailable('The trained ranker needs LightGBM and NumPy. Install them with: '
                                'uv sync --extra ml') from error
    return lightgbm, numpy


def features(result: MatchResult, owned: frozenset[str]) -> list[float]:
    coverage = result.coverage
    core = [c for c in coverage if c.requirement.essential]
    extra = [c for c in coverage if not c.requirement.essential]
    keys = {c.requirement.key for c in coverage}
    union = owned | keys
    return [
        result.skill_fit / 100,
        (result.interest_fit if result.interest_fit is not None else 50.0) / 100,
        1.0 if result.interest_fit is not None else 0.0,
        (result.education_fit if result.education_fit is not None else 50.0) / 100,
        1.0 if result.education_fit is not None else 0.0,
        sum(1 for c in core if c.complete) / len(core) if core else 0.0,
        sum(1 for c in extra if c.complete) / len(extra) if extra else 0.0,
        sum(1 for c in core if not c.complete) / 10,
        sum(1 for c in coverage if 0 < c.credit < 1) / len(coverage) if coverage else 0.0,
        len(owned & keys) / len(union) if union else 0.0,
        len(coverage) / 20,
    ]


def _all_parts(profile: LabelledProfile, catalog: Catalog) -> dict[str, MatchResult]:
    """Every part of the formula for every career, with each part available (weights only decide presence)."""
    p = profile.profile
    weights = Weights(1.0, 1.0 if p.interests is not None else 0.0, 1.0 if p.education else 0.0)
    return {o.key: score(o, p, weights, catalog.related) for o in catalog.occupation_list()}


def _candidates(profile: LabelledProfile, catalog: Catalog, rng: random.Random) -> list[str]:
    keys = list(catalog.occupations)
    if len(keys) <= MAX_CANDIDATES:
        return keys
    top = formula(profile, catalog)[:40]
    rest = [k for k in keys if k not in set(top)]
    chosen = set(top) | {k for k in profile.relevance if k in catalog.occupations}
    chosen |= set(rng.sample(rest, k=min(20, len(rest))))
    return sorted(chosen)


def _matrix(profiles: Sequence[LabelledProfile], catalog: Catalog, seed: int) -> tuple[list[list[float]], list[int],
                                                                                        list[int]]:
    rng = random.Random(seed)
    rows: list[list[float]] = []
    labels: list[int] = []
    groups: list[int] = []
    for profile in profiles:
        parts = _all_parts(profile, catalog)
        keys = _candidates(profile, catalog, rng)
        for key in keys:
            rows.append(features(parts[key], profile.profile.skills))
            labels.append(profile.relevance.get(key, 0))
        groups.append(len(keys))
    return rows, labels, groups


@dataclass
class TrainedRanker:
    booster: Any

    def order(self, profile: LabelledProfile, catalog: Catalog) -> list[str]:
        _, numpy = _libraries()
        parts = _all_parts(profile, catalog)
        keys = list(parts)
        scores = self.booster.predict(numpy.array([features(parts[k], profile.profile.skills) for k in keys]))
        return [k for _, k in sorted(zip(scores, keys, strict=True), key=lambda pair: (-pair[0], pair[1]))]


def train(profiles: Sequence[LabelledProfile], catalog: Catalog, *, seed: int = 7,
          rounds: int = ROUNDS) -> TrainedRanker:
    lightgbm, numpy = _libraries()
    rows, labels, groups = _matrix(profiles, catalog, seed)
    data = lightgbm.Dataset(numpy.array(rows), label=numpy.array(labels), group=groups, feature_name=list(FEATURES))
    booster = lightgbm.train({**PARAMS, 'seed': seed, 'deterministic': True, 'num_threads': 1}, data,
                             num_boost_round=rounds)
    return TrainedRanker(booster)


def cross_validate(profiles: Sequence[LabelledProfile], catalog: Catalog, *, folds: int = 5,
                   seed: int = 7) -> dict[str, float]:
    """Each profile is ranked by a model trained on the other folds."""
    items = list(profiles)
    random.Random(seed).shuffle(items)
    folds = max(2, min(folds, len(items)))
    runs = []
    for fold in range(folds):
        test = items[fold::folds]
        training = [p for i, p in enumerate(items) if i % folds != fold]
        model = train(training, catalog, seed=seed)
        runs += [(model.order(p, catalog), p.relevance) for p in test]
    return measure(runs)


def save(model: TrainedRanker, folder: Path, *, dataset: str, profiles: int, synthetic_data: bool,
         cv: dict[str, float] | None, formula_scores: dict[str, float] | None, seed: int) -> tuple[Path, Path]:
    """Write the model file and a model card that states what it was trained on and how it compares."""
    folder.mkdir(parents=True, exist_ok=True)
    model_path = folder / 'ranker.txt'
    model.booster.save_model(str(model_path))
    importance = dict(zip(FEATURES, (float(v) for v in model.booster.feature_importance('gain')), strict=True))
    total = sum(importance.values()) or 1.0
    lines = [
        '# Model Card: Rukh Career Ranker (LightGBM LambdaRank)',
        '',
        f'Trained {datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")} with seed {seed}.',
        '',
        '## Purpose',
        'Research comparison only. The Rukh app ranks careers with its transparent formula so that every Match Score '
        'can be explained. This model is never used to rank careers for students.',
        '',
        '## Training Data',
        f'{profiles} profiles ({dataset}).',
        'These profiles are synthetic, generated from the catalogue, so results show internal consistency only.'
        if synthetic_data else 'Profiles were labelled by the project team.',
        '',
        '## Features',
        'The formula\'s parts (skill, interest and education fit), whether interests and education were given, the '
        'share of core and extra skills covered, missing core skills, partial credit share, plain skill overlap and '
        'the number of skills the career lists.',
        '',
        '## Results (5-fold cross-validation)',
        '| Method | Hit@3 | NDCG@5 | MRR |',
        '| --- | --- | --- | --- |',
    ]
    for name, values in (('Rukh formula', formula_scores), ('Trained ranker', cv)):
        if values:
            lines.append(f'| {name} | {values["hit_at_3"]:.3f} | {values["ndcg_at_5"]:.3f} | {values["mrr"]:.3f} |')
    lines += ['', '## Feature Importance (share of total gain)']
    for name, value in sorted(importance.items(), key=lambda kv: -kv[1]):
        lines.append(f'- {name}: {100 * value / total:.1f}%')
    lines += ['', '## Limitations',
              'Small labelled sets give unstable results. The model inherits any bias in the labels and in the '
              'catalogue. It has not been checked for fairness across regions, genders or institutions.']
    card_path = folder / 'model_card.md'
    card_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    (folder / 'ranker.json').write_text(json.dumps({'features': list(FEATURES), 'params': PARAMS, 'seed': seed,
                                                    'rounds': ROUNDS}, indent=2), encoding='utf-8')
    return model_path, card_path
