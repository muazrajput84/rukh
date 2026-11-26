"""In-memory view of the reference data, loaded once from the database and shared by all requests."""

from __future__ import annotations

import threading
from dataclasses import dataclass

from sqlmodel import Session, col, select

from rukh.db.engine import session_scope
from rukh.db.models import Occupation, OccupationSkill, Skill
from rukh.domain.education import EducationRequirement
from rukh.domain.scoring import OccupationProfile, SkillRequirement
from rukh.domain.skills import SkillEntry, SkillIndex


def inline_label(label: str, proper: bool) -> str:
    """How a skill reads inside a sentence: 'machine learning' but 'Python', 'SQL' and 'AutoCAD'."""
    if proper or not label:
        return label
    first = label.split(' ', 1)[0]
    if first[:1].isupper() and first[1:] == first[1:].lower():
        return label[:1].lower() + label[1:]
    return label


@dataclass(frozen=True, slots=True)
class CatalogSkill:
    id: int
    key: str
    label: str
    kind: str
    inline: str


@dataclass(frozen=True, slots=True)
class Catalog:
    skills: dict[str, CatalogSkill]
    skill_keys_by_id: dict[int, str]
    occupations: dict[str, OccupationProfile]
    occupation_ids: dict[str, int]
    occupation_keys_by_id: dict[int, str]
    related: dict[str, dict[str, float]]
    index: SkillIndex
    new_keys: frozenset[str] = frozenset()

    def occupation_list(self) -> list[OccupationProfile]:
        return list(self.occupations.values())

    def skill_label(self, key: str) -> str:
        skill = self.skills.get(key)
        return skill.label if skill else key


def build_catalog(session: Session) -> Catalog:
    skills = session.exec(select(Skill).where(col(Skill.retired).is_(False))).all()
    catalog_skills: dict[str, CatalogSkill] = {}
    keys_by_id: dict[int, str] = {}
    entries: list[SkillEntry] = []
    related: dict[str, dict[str, float]] = {}
    for skill in skills:
        assert skill.id is not None
        catalog_skills[skill.key] = CatalogSkill(skill.id, skill.key, skill.label, skill.kind,
                                                 inline_label(skill.label, skill.proper))
        keys_by_id[skill.id] = skill.key
        entries.append(SkillEntry(skill.key, skill.label, skill.kind, tuple(skill.aliases), dict(skill.related)))
        if skill.related:
            related[skill.key] = dict(skill.related)

    links: dict[int, list[OccupationSkill]] = {}
    for link in session.exec(select(OccupationSkill)).all():
        links.setdefault(link.occupation_id, []).append(link)

    occupations: dict[str, OccupationProfile] = {}
    occupation_ids: dict[str, int] = {}
    new_keys: set[str] = set()
    for occ in session.exec(select(Occupation).where(col(Occupation.retired).is_(False))
                            .order_by(Occupation.title)).all():
        assert occ.id is not None
        reqs = []
        for link in sorted(links.get(occ.id, []), key=lambda x: (not x.essential, -x.weight)):
            key = keys_by_id[link.skill_id]
            info = catalog_skills[key]
            reqs.append(SkillRequirement(key, info.label, link.weight, link.essential, info.inline))
        occupations[occ.key] = OccupationProfile(
            key=occ.key,
            title=occ.title,
            field=occ.field,
            isco08=occ.isco08,
            summary=occ.summary,
            education=EducationRequirement(occ.education_level, tuple(occ.education_fields), occ.regulated),
            riasec={k: float(v) for k, v in occ.riasec.items()},
            skills=tuple(reqs),
            tasks=tuple(occ.tasks),
        )
        occupation_ids[occ.key] = occ.id
        if occ.is_new:
            new_keys.add(occ.key)
    return Catalog(
        skills=catalog_skills,
        skill_keys_by_id=keys_by_id,
        occupations=occupations,
        occupation_ids=occupation_ids,
        occupation_keys_by_id={v: k for k, v in occupation_ids.items()},
        related=related,
        index=SkillIndex(entries),
        new_keys=frozenset(new_keys),
    )


_lock = threading.Lock()
_catalog: Catalog | None = None


def get_catalog() -> Catalog:
    global _catalog
    if _catalog is None:
        with _lock:
            if _catalog is None:
                with session_scope() as session:
                    _catalog = build_catalog(session)
    return _catalog


def invalidate_catalog() -> None:
    global _catalog
    with _lock:
        _catalog = None
