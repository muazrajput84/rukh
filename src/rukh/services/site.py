"""Numbers shown on the public landing page. They are counted from Rukh's own data each time, so the page always
matches what a student finds inside the app."""

from __future__ import annotations

from dataclasses import dataclass

from sqlmodel import col, func, select

from rukh.db.engine import session_scope
from rukh.db.models import LearningResource
from rukh.services import roadmap, scholarships
from rukh.services.admin import AI_FIELDS
from rukh.services.catalog import get_catalog


@dataclass(frozen=True, slots=True)
class SiteNumbers:
    careers: int
    ai_careers: int
    skills: int
    resources: int  # active learning resources: courses, documentation, practice sites and videos
    projects: int
    scholarships: int


def numbers() -> SiteNumbers:
    catalog = get_catalog()
    careers = catalog.occupation_list()
    ai_careers = sum(1 for occ in careers if occ.key in catalog.new_keys or occ.field in AI_FIELDS)
    with session_scope() as session:
        resources = session.exec(select(func.count()).select_from(LearningResource)
                                 .where(col(LearningResource.active).is_(True))).one()
    return SiteNumbers(careers=len(careers), ai_careers=ai_careers, skills=len(catalog.skills),
                       resources=int(resources), projects=len(roadmap._project_data()),
                       scholarships=len(scholarships.programmes()))
