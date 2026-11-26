"""Career matches for a person, with reasons, the Best Next Skill and feedback."""

from __future__ import annotations

from dataclasses import dataclass

from sqlmodel import select

from rukh.db.engine import session_scope
from rukh.db.models import MatchFeedback, User, utcnow
from rukh.domain import scoring
from rukh.domain.scoring import Factor, MatchResult, NextSkill, Profile, Weights
from rukh.services.catalog import get_catalog
from rukh.services.profiles import matching_profile


@dataclass(frozen=True, slots=True)
class Ranking:
    results: list[MatchResult]
    profile: Profile
    weights: Weights
    balance: int

    @property
    def has_interests(self) -> bool:
        return self.profile.interests is not None

    @property
    def has_education(self) -> bool:
        return bool(self.profile.education)

    @property
    def has_skills(self) -> bool:
        return bool(self.profile.skills)

    @property
    def ready(self) -> bool:
        """Matches mean something once there is at least one listed skill or a finished interest test."""
        return self.has_skills or self.has_interests

    def find(self, key: str) -> tuple[int, MatchResult] | None:
        for position, result in enumerate(self.results, start=1):
            if result.occupation.key == key:
                return position, result
        return None


def rank_for(profile: Profile, balance: int) -> Ranking:
    catalog = get_catalog()
    weights = Weights.from_balance(balance, has_interests=profile.interests is not None,
                                   has_education=bool(profile.education))
    results = scoring.rank(catalog.occupation_list(), profile, weights, catalog.related)
    return Ranking(results, profile, weights, balance)


def rank_for_user(user_id: int, balance: int | None = None) -> Ranking:
    profile = matching_profile(user_id)
    if balance is None:
        with session_scope() as session:
            user = session.get(User, user_id)
            balance = user.balance if user else scoring.DEFAULT_BALANCE
    return rank_for(profile, balance)


@dataclass(frozen=True, slots=True)
class Detail:
    result: MatchResult
    factors: list[Factor]
    next_skill: NextSkill | None


def detail(result: MatchResult, profile: Profile) -> Detail:
    catalog = get_catalog()
    return Detail(result, scoring.explain(result, profile), scoring.best_next_skill(result, profile, catalog.related))


def preview(result: MatchResult, profile: Profile, skill_key: str) -> MatchResult:
    """The same career scored as if the person had learned one more skill."""
    catalog = get_catalog()
    return scoring.score(result.occupation, profile.with_skill(skill_key), result.weights, catalog.related)


def get_vote(user_id: int, occupation_key: str) -> str | None:
    occupation_id = get_catalog().occupation_ids.get(occupation_key)
    if occupation_id is None:
        return None
    with session_scope() as session:
        row = session.exec(select(MatchFeedback).where(MatchFeedback.user_id == user_id,
                                                       MatchFeedback.occupation_id == occupation_id)).first()
        return row.vote if row else None


def set_vote(user_id: int, occupation_key: str, vote: str | None) -> None:
    """Store 'up' or 'down' for a career, or clear it with None. Used later to evaluate matches."""
    if vote not in (None, 'up', 'down'):
        raise ValueError('vote must be up, down or None')
    occupation_id = get_catalog().occupation_ids.get(occupation_key)
    if occupation_id is None:
        return
    with session_scope() as session:
        row = session.exec(select(MatchFeedback).where(MatchFeedback.user_id == user_id,
                                                       MatchFeedback.occupation_id == occupation_id)).first()
        if vote is None:
            if row is not None:
                session.delete(row)
            return
        if row is None:
            row = MatchFeedback(user_id=user_id, occupation_id=occupation_id, vote=vote)
        row.vote = vote
        row.created_at = utcnow()
        session.add(row)
