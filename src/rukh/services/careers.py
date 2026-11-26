"""Explore Careers: searching and filtering the catalogue, saved careers, comparison and related careers."""

from __future__ import annotations

from dataclasses import dataclass

from sqlmodel import col, delete, select

from rukh.db.engine import session_scope
from rukh.db.models import SavedCareer
from rukh.domain import riasec
from rukh.domain.scoring import MatchResult, OccupationProfile
from rukh.domain.text import normalise
from rukh.services import matching
from rukh.services.catalog import get_catalog

MAX_COMPARE = 3


@dataclass(frozen=True, slots=True)
class CareerRow:
    occupation: OccupationProfile
    result: MatchResult | None
    rank: int | None
    saved: bool

    @property
    def score(self) -> int | None:
        return self.result.rounded if self.result else None


def fields() -> list[str]:
    return sorted({o.field for o in get_catalog().occupation_list()})


def _matches_query(occupation: OccupationProfile, query: str) -> bool:
    if not query:
        return True
    haystack = normalise(' '.join([occupation.title, occupation.field, occupation.summary,
                                   ' '.join(s.label for s in occupation.skills)]))
    return all(word in haystack for word in normalise(query).split())


def explore(user_id: int, *, query: str = '', field: str = '', level: int | None = None, area: str = '',
            sort: str = 'match', saved_only: bool = False, ranking: matching.Ranking | None = None) -> list[CareerRow]:
    """Careers that pass the filters, with the person's Match Score when matches are available. Pass ``ranking``
    when it is already known, to save working it out again."""
    ranking = ranking or matching.rank_for_user(user_id)
    positions = {r.occupation.key: (i, r) for i, r in enumerate(ranking.results, start=1)} if ranking.ready else {}
    saved = saved_keys(user_id)
    rows: list[CareerRow] = []
    for occupation in get_catalog().occupation_list():
        if saved_only and occupation.key not in saved:
            continue
        if field and occupation.field != field:
            continue
        if level is not None and occupation.education.level > level:
            continue
        if area and area not in riasec.holland_code(occupation.riasec):
            continue
        if not _matches_query(occupation, query):
            continue
        rank, result = positions.get(occupation.key, (None, None))
        rows.append(CareerRow(occupation, result, rank, occupation.key in saved))
    if sort == 'match' and positions:
        rows.sort(key=lambda r: (r.rank or 10_000, r.occupation.title))
    else:
        rows.sort(key=lambda r: r.occupation.title.casefold())
    if query:
        # Careers named after what was typed come first, for example Pharmacist for "pharma".
        words = normalise(query).split()
        rows.sort(key=lambda r: not all(word in normalise(r.occupation.title) for word in words))
    return rows


def saved_keys(user_id: int) -> set[str]:
    catalog = get_catalog()
    with session_scope() as session:
        rows = session.exec(select(SavedCareer.occupation_id).where(SavedCareer.user_id == user_id)).all()
    return {catalog.occupation_keys_by_id[i] for i in rows if i in catalog.occupation_keys_by_id}


def set_saved(user_id: int, occupation_key: str, saved: bool) -> None:
    occupation_id = get_catalog().occupation_ids.get(occupation_key)
    if occupation_id is None:
        return
    with session_scope() as session:
        existing = session.exec(select(SavedCareer).where(SavedCareer.user_id == user_id,
                                                          SavedCareer.occupation_id == occupation_id)).first()
        if saved and existing is None:
            session.add(SavedCareer(user_id=user_id, occupation_id=occupation_id))
        elif not saved and existing is not None:
            session.delete(existing)


def clear_saved(user_id: int) -> None:
    with session_scope() as session:
        session.exec(delete(SavedCareer).where(col(SavedCareer.user_id) == user_id))


def related(occupation_key: str, limit: int = 4) -> list[OccupationProfile]:
    """Careers that share the most weighted skills with this one."""
    catalog = get_catalog()
    base = catalog.occupations.get(occupation_key)
    if base is None:
        return []
    base_weights = {s.key: s.weight for s in base.skills}
    scored: list[tuple[float, OccupationProfile]] = []
    for other in catalog.occupation_list():
        if other.key == base.key:
            continue
        other_weights = {s.key: s.weight for s in other.skills}
        shared = sum(min(base_weights[k], other_weights[k]) for k in base_weights.keys() & other_weights.keys())
        keys = base_weights.keys() | other_weights.keys()
        union = sum(max(base_weights.get(k, 0), other_weights.get(k, 0)) for k in keys)
        if union and shared:
            scored.append((shared / union, other))
    scored.sort(key=lambda pair: (-pair[0], pair[1].title))
    return [o for _, o in scored[:limit]]


@dataclass(frozen=True, slots=True)
class ComparisonColumn:
    occupation: OccupationProfile
    result: MatchResult | None
    rank: int | None


def compare(user_id: int, keys: list[str], ranking: matching.Ranking | None = None) -> list[ComparisonColumn]:
    ranking = ranking or matching.rank_for_user(user_id)
    catalog = get_catalog()
    columns = []
    for key in keys[:MAX_COMPARE]:
        occupation = catalog.occupations.get(key)
        if occupation is None:
            continue
        found = ranking.find(key) if ranking.ready else None
        columns.append(ComparisonColumn(occupation, found[1] if found else None, found[0] if found else None))
    return columns
