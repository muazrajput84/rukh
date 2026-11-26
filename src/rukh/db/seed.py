"""Loads the starter catalogue into the database and creates the optional demo account."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

from sqlmodel import Session, col, delete, select

from rukh.config import STARTER_DATA_DIR, catalog_dir
from rukh.db.models import LearningResource, Meta, Occupation, OccupationSkill, Skill

CATALOG_KEY = 'catalog_version'


@cache
def load_starter(name: str, directory: Path = STARTER_DATA_DIR) -> dict[str, Any]:
    with (directory / name).open(encoding='utf-8') as handle:
        data: dict[str, Any] = json.load(handle)
    return data


def load_catalog(name: str) -> dict[str, Any]:
    """skills.json or occupations.json from the catalogue in use: an import when present, else the starter files."""
    return load_starter(name, catalog_dir())


def catalog_version() -> str:
    return f'skills {load_catalog("skills.json")["version"]}, occupations {load_catalog("occupations.json")["version"]}'


def catalog_label() -> str:
    """How pages name the catalogue, for example 'Rukh’s starter catalogue'."""
    return str(load_catalog('occupations.json').get('label', 'Rukh’s starter catalogue'))


def catalog_source() -> str:
    return str(load_catalog('occupations.json').get('source', 'Rukh starter catalogue'))


@dataclass(frozen=True, slots=True)
class SeedReport:
    changed: bool
    skills: int
    occupations: int
    version: str


def _get_meta(session: Session, key: str) -> str | None:
    row = session.get(Meta, key)
    return row.value if row else None


def _set_meta(session: Session, key: str, value: str) -> None:
    row = session.get(Meta, key)
    if row is None:
        session.add(Meta(key=key, value=value))
    else:
        row.value = value
        session.add(row)


def seed_catalog(session: Session, *, force: bool = False) -> SeedReport:
    """Insert or update skills and occupations by key. User data is never touched."""
    version = catalog_version()
    skills_data = load_catalog('skills.json')['skills']
    occupations_data = load_catalog('occupations.json')['occupations']
    if not force and _get_meta(session, CATALOG_KEY) == version:
        return SeedReport(False, len(skills_data), len(occupations_data), version)

    existing_skills = {s.key: s for s in session.exec(select(Skill)).all()}
    for item in skills_data:
        skill = existing_skills.get(item['key']) or Skill(key=item['key'], label=item['label'])
        skill.label = item['label']
        skill.kind = item.get('kind', 'technical')
        skill.proper = bool(item.get('proper', False))
        skill.aliases = list(item.get('aliases', []))
        skill.related = {k: float(v) for k, v in item.get('related', {}).items()}
        skill.source = str(item.get('source', 'starter'))
        skill.retired = False
        session.add(skill)
        existing_skills[skill.key] = skill
    wanted_skills = {item['key'] for item in skills_data}
    for key, skill in existing_skills.items():
        if key not in wanted_skills and not skill.retired:
            skill.retired = True  # from an earlier catalogue: kept for profiles, no longer suggested or counted
            session.add(skill)
    session.flush()
    skill_ids = {key: skill.id for key, skill in existing_skills.items()}

    existing_occupations = {o.key: o for o in session.exec(select(Occupation)).all()}
    wanted = {item['key'] for item in occupations_data}
    for key, occupation in existing_occupations.items():
        if key in wanted:
            continue
        if _in_use(session, occupation.id):
            occupation.retired = True
            session.add(occupation)
        else:
            session.delete(occupation)
    for item in occupations_data:
        occupation = existing_occupations.get(item['key']) or Occupation(key=item['key'], title=item['title'],
                                                                           field=item['field'], isco08=item['isco08'])
        occupation.title = item['title']
        occupation.field = item['field']
        occupation.isco08 = item['isco08']
        occupation.summary = item.get('summary', '')
        occupation.tasks = list(item.get('tasks', []))
        occupation.education_level = int(item['education']['level'])
        occupation.education_fields = list(item['education'].get('fields', []))
        occupation.regulated = bool(item['education'].get('regulated', False))
        occupation.riasec = {k: int(v) for k, v in item['riasec'].items()}
        occupation.source = item.get('source', 'starter') if isinstance(item.get('source'), str) else 'starter'
        occupation.is_new = bool(item.get('new', False))
        occupation.retired = False
        session.add(occupation)
        session.flush()
        occupation_id = occupation.id
        assert occupation_id is not None
        session.exec(delete(OccupationSkill).where(col(OccupationSkill.occupation_id) == occupation_id))
        for req in item['skills']:
            skill_id = skill_ids[req['key']]
            assert skill_id is not None
            session.add(OccupationSkill(occupation_id=occupation_id, skill_id=skill_id,
                                        weight=float(req['weight']), essential=bool(req['essential'])))
    _set_meta(session, CATALOG_KEY, version)
    session.flush()
    return SeedReport(True, len(skills_data), len(occupations_data), version)


def _in_use(session: Session, occupation_id: int | None) -> bool:
    """Whether any student's data points at this career."""
    from rukh.db.models import MatchFeedback, RoadmapTask, SavedCareer, User

    if occupation_id is None:
        return False
    checks = (select(User.id).where(User.target_occupation_id == occupation_id),
              select(SavedCareer.id).where(SavedCareer.occupation_id == occupation_id),
              select(RoadmapTask.id).where(RoadmapTask.occupation_id == occupation_id),
              select(MatchFeedback.id).where(MatchFeedback.occupation_id == occupation_id))
    return any(session.exec(query.limit(1)).first() is not None for query in checks)


RESOURCES_KEY = 'resources_version'


def seed_resources(session: Session) -> int:
    """Add curated learning resources that are not in the database yet. Existing rows, including any edits made
    in the admin console, are left alone."""
    data = load_starter('resources.json')
    if _get_meta(session, RESOURCES_KEY) == data['version']:
        return 0
    existing = {r.key for r in session.exec(select(LearningResource)).all()}
    added = 0
    for item in data['resources']:
        if item['key'] in existing:
            continue
        session.add(LearningResource(key=item['key'], skill_key=item['skill'], title=item['title'],
                                     provider=item['provider'], url=item['url'], kind=item.get('kind', 'course'),
                                     hours=float(item.get('hours', 4)), pakistan=bool(item.get('pakistan', False)),
                                     source='curated'))
        added += 1
    _set_meta(session, RESOURCES_KEY, data['version'])
    session.flush()
    return added
