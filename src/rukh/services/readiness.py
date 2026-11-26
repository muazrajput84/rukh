"""Readiness Index: how ready someone is for their target career, from skills, resume and interview practice."""

from __future__ import annotations

from dataclasses import dataclass

from rukh.services import ats, interview, matching, profiles
from rukh.services.auth import get_user

WEIGHTS = {'skills': 0.6, 'resume': 0.2, 'interview': 0.2}


@dataclass(frozen=True, slots=True)
class Readiness:
    value: int
    career: str
    parts: dict[str, float | None]

    @property
    def missing(self) -> list[str]:
        return [k for k, v in self.parts.items() if v is None]


def readiness(user_id: int) -> Readiness | None:
    """Skill fit for the target (or top) career counts 60%, the last ATS score 20% and interview practice 20%.
    Parts not yet started are left out and the rest are scaled up."""
    ranking = matching.rank_for_user(user_id)
    if not ranking.ready or not ranking.results:
        return None
    user = get_user(user_id)
    key = profiles.target_key(user) if user else None
    found = ranking.find(key) if key else None
    result = found[1] if found else ranking.results[0]
    last = ats.latest(user_id)
    average = interview.average_score(user_id)
    parts: dict[str, float | None] = {
        'skills': result.skill_fit,
        'resume': float(last[0].score) if last else None,
        'interview': average * 20 if average is not None else None,
    }
    used = {k: v for k, v in parts.items() if v is not None}
    total_weight = sum(WEIGHTS[k] for k in used)
    value = round(sum(WEIGHTS[k] * v for k, v in used.items()) / total_weight) if total_weight else 0
    return Readiness(value, result.occupation.title, parts)
