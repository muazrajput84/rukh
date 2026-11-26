"""Roadmap: the steps from today's profile to a target career, with free resources and progress."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import cache
from urllib.parse import quote_plus

from sqlmodel import col, func, select

from rukh.db.engine import session_scope
from rukh.db.models import ATSCheck, InterviewAnswer, LearningResource, Resume, RoadmapTask, User, UserSkill, utcnow
from rukh.db.seed import load_starter
from rukh.domain.scoring import MatchResult, OccupationProfile
from rukh.services import matching, profiles
from rukh.services.catalog import get_catalog

DEFAULT_SKILL_HOURS = 8.0
EXTRA_SKILLS = 4
HOURS_CHOICES = (2, 4, 6, 8, 10, 15, 20)


@dataclass(frozen=True, slots=True)
class Resource:
    title: str
    provider: str
    url: str
    kind: str
    hours: float
    pakistan: bool = False
    reviewed: bool = True


@dataclass(frozen=True, slots=True)
class ProjectIdea:
    key: str
    title: str
    summary: str
    skills: tuple[str, ...]
    hours: float
    generated: bool = False
    added: bool = False
    done: bool = False


@dataclass(frozen=True, slots=True)
class Task:
    key: str
    title: str
    detail: str
    hours: float
    done: bool
    kind: str
    skill_key: str | None = None
    link: str | None = None
    automatic: bool = False
    best_next: bool = False
    resources: tuple[Resource, ...] = ()


@dataclass(frozen=True, slots=True)
class Stage:
    key: str
    title: str
    tasks: tuple[Task, ...]

    @property
    def done(self) -> int:
        return sum(1 for t in self.tasks if t.done)


@dataclass(frozen=True, slots=True)
class Roadmap:
    occupation: OccupationProfile
    result: MatchResult
    stages: tuple[Stage, ...]
    projects: tuple[ProjectIdea, ...]
    weekly_hours: int
    is_target: bool
    essential_have: int
    essential_total: int
    optional_later: tuple[str, ...] = field(default_factory=tuple)

    @property
    def tasks(self) -> list[Task]:
        return [t for s in self.stages for t in s.tasks]

    @property
    def done(self) -> int:
        return sum(1 for t in self.tasks if t.done)

    @property
    def total(self) -> int:
        return len(self.tasks)

    @property
    def percent(self) -> int:
        return round(100 * self.done / self.total) if self.total else 0

    @property
    def hours_left(self) -> float:
        return sum(t.hours for t in self.tasks if not t.done)

    @property
    def weeks_left(self) -> int:
        if self.hours_left <= 0:
            return 0
        return max(1, math.ceil(self.hours_left / max(1, self.weekly_hours)))


def _active_resources(skill_keys: list[str]) -> dict[str, list[Resource]]:
    """Active hand-picked resources for several skills, in one query."""
    out: dict[str, list[Resource]] = {}
    if not skill_keys:
        return out
    with session_scope() as session:
        rows = session.exec(select(LearningResource).where(col(LearningResource.skill_key).in_(skill_keys),
                                                           col(LearningResource.active).is_(True))).all()
    for r in rows:
        out.setdefault(r.skill_key, []).append(Resource(r.title, r.provider, r.url, r.kind, r.hours, r.pakistan))
    return out


def resources_for(skill_key: str, label: str, loaded: dict[str, list[Resource]] | None = None) -> list[Resource]:
    """Active hand-picked resources for a skill, or search links marked as not reviewed. Pass ``loaded`` from
    _active_resources to avoid a query per skill."""
    found = list((loaded if loaded is not None else _active_resources([skill_key])).get(skill_key, []))
    if found:
        return sorted(found, key=lambda r: (not r.pakistan, r.hours))
    query = quote_plus(label)
    return [
        Resource(f'Courses about {label}', 'Coursera search', f'https://www.coursera.org/search?query={query}',
                 'search', DEFAULT_SKILL_HOURS, reviewed=False),
        Resource(f'Videos about {label}', 'YouTube search', f'https://www.youtube.com/results?search_query={query}',
                 'search', DEFAULT_SKILL_HOURS, reviewed=False),
    ]


@cache
def _project_data() -> tuple[dict, ...]:
    return tuple(load_starter('projects.json')['projects'])


def _task_rows(user_id: int, occupation_id: int) -> dict[str, RoadmapTask]:
    with session_scope() as session:
        rows = session.exec(select(RoadmapTask).where(RoadmapTask.user_id == user_id,
                                                      RoadmapTask.occupation_id == occupation_id)).all()
    return {r.task_key: r for r in rows}


def _progress(user_id: int) -> tuple[bool, int, int]:
    with session_scope() as session:
        has_resume = session.exec(select(Resume.id).where(Resume.user_id == user_id)).first() is not None
        checks = session.exec(select(func.count()).select_from(ATSCheck).where(ATSCheck.user_id == user_id)).one()
        answers = session.exec(select(func.count()).select_from(InterviewAnswer)
                               .where(InterviewAnswer.user_id == user_id,
                                      col(InterviewAnswer.skipped).is_(False))).one()
    return has_resume, int(checks), int(answers)


def _roadmap_skills(user_id: int) -> set[str]:
    catalog = get_catalog()
    with session_scope() as session:
        rows = session.exec(select(UserSkill.skill_id).where(UserSkill.user_id == user_id,
                                                             UserSkill.source == 'roadmap')).all()
    return {catalog.skill_keys_by_id[i] for i in rows if i in catalog.skill_keys_by_id}


def projects_for(occupation: OccupationProfile, result: MatchResult, rows: dict[str, RoadmapTask]) -> list[ProjectIdea]:
    catalog = get_catalog()
    missing = [c.requirement.key for c in result.gaps]
    ideas: list[ProjectIdea] = []
    for item in _project_data():
        if occupation.key in item['careers']:
            ideas.append(ProjectIdea(item['key'], item['title'], item['summary'],
                                     tuple(catalog.skill_label(k) for k in item['skills']), float(item['hours'])))
    # Prefer ideas that practise skills still missing.
    ideas.sort(key=lambda p: -sum(1 for s in p.skills if s in {catalog.skill_label(k) for k in missing}))
    if len(ideas) < 2 and missing:
        labels = [catalog.skills[k].inline for k in missing[:2] if k in catalog.skills]
        topic = ' and '.join(labels)
        ideas.append(ProjectIdea(
            f'generated-{occupation.key}', f'A small {occupation.title.lower()} project',
            f'Choose a real problem from your city or university and solve it using {topic}. '
            'Write up what you did and what you would improve.',
            tuple(catalog.skill_label(k) for k in missing[:2]), 10.0, generated=True))
    result_ideas = []
    for idea in ideas[:3]:
        row = rows.get(f'project:{idea.key}')
        result_ideas.append(ProjectIdea(idea.key, idea.title, idea.summary, idea.skills, idea.hours, idea.generated,
                                        added=row is not None, done=bool(row and row.done)))
    return result_ideas


def _resource_detail(resources: list[Resource], hours: float) -> str:
    first = resources[0]
    cost = 'Free' if first.reviewed else 'Search results, not reviewed'
    return f'{first.provider} · {cost} · {hours:g} h'


def build(user_id: int, occupation_key: str | None = None) -> Roadmap | None:
    """The roadmap for the given career, the target career, or else the top match."""
    catalog = get_catalog()
    with session_scope() as session:
        user = session.get(User, user_id)
        weekly = user.weekly_hours if user else 6
    target = profiles.target_key(user) if user else None
    key = occupation_key or target
    ranking = matching.rank_for_user(user_id)
    if key is None:
        if not ranking.ready or not ranking.results:
            return None
        key = ranking.results[0].occupation.key
    found = ranking.find(key)
    if found is None:
        return None
    result = found[1]
    occupation = result.occupation
    occupation_id = catalog.occupation_ids[key]
    rows = _task_rows(user_id, occupation_id)
    learned = _roadmap_skills(user_id)
    best = matching.detail(result, ranking.profile).next_skill

    loaded = _active_resources([c.requirement.key for c in result.coverage])

    def skill_task(cov_key: str, label: str, done: bool) -> Task:
        resources = resources_for(cov_key, label, loaded)
        hours = resources[0].hours if resources[0].reviewed else DEFAULT_SKILL_HOURS
        return Task(f'skill:{cov_key}', label, _resource_detail(resources, hours), hours, done, 'learn',
                    skill_key=cov_key, best_next=bool(best and best.key == cov_key and not done),
                    resources=tuple(resources))

    core: list[Task] = []
    extra: list[Task] = []
    for cov in result.coverage:
        req = cov.requirement
        row = rows.get(f'skill:{req.key}')
        done = cov.complete and (req.key in learned or bool(row and row.done))
        if cov.complete and not done:
            continue  # already in the profile before the roadmap, so not a step
        task = skill_task(req.key, req.label, done)
        (core if req.essential else extra).append(task)
    core.sort(key=lambda t: (not t.done, not t.best_next))
    extra_open = [t for t in extra if not t.done]
    extra_done = [t for t in extra if t.done]
    extra_shown = extra_done + extra_open[:EXTRA_SKILLS]
    later = tuple(t.title for t in extra_open[EXTRA_SKILLS:])

    has_resume, checks, answers = _progress(user_id)
    ideas = projects_for(occupation, result, rows)
    project_done = any(i.done for i in ideas)
    ready = [
        Task('ready:project', 'Finish a portfolio project', 'Pick one of the ideas below', 12.0, project_done,
             'ready', link='#projects', automatic=True),
        Task('ready:resume', 'Build your resume', 'Resume · pre-filled from your profile', 3.0, has_resume, 'ready',
             link='/resume', automatic=True),
        Task('ready:ats', 'Check your resume against a job post', 'ATS Check · 1 h', 1.0, checks > 0, 'ready',
             link='/ats', automatic=True),
        Task('ready:interview', 'Practise five interview questions', f'Interview Room · {min(answers, 5)} of 5',
             3.0, answers >= 5, 'ready', link='/interview', automatic=True),
    ]
    if any(s.key == 'freelancing' for s in occupation.skills):
        row = rows.get('ready:freelance')
        ready.insert(1, Task('ready:freelance', 'Set up a freelancing profile', 'DigiSkills Freelancing course · Free',
                             6.0, bool(row and row.done), 'ready'))

    stages = (Stage('core', 'Core Skills', tuple(core)), Stage('extra', 'Extra Skills', tuple(extra_shown)),
              Stage('ready', 'Job Ready', tuple(ready)))
    essentials = [c for c in result.coverage if c.requirement.essential]
    return Roadmap(occupation, result, tuple(s for s in stages if s.tasks), tuple(ideas), weekly, key == target,
                   sum(1 for c in essentials if c.complete), len(essentials), later)


def set_task(user_id: int, occupation_key: str, task_key: str, done: bool) -> None:
    """Tick or untick a task. Finishing a skill step adds the skill to the profile; unticking removes it again."""
    catalog = get_catalog()
    occupation_id = catalog.occupation_ids.get(occupation_key)
    if occupation_id is None:
        return
    with session_scope() as session:
        row = session.exec(select(RoadmapTask).where(RoadmapTask.user_id == user_id,
                                                     RoadmapTask.occupation_id == occupation_id,
                                                     RoadmapTask.task_key == task_key)).first()
        if row is None:
            row = RoadmapTask(user_id=user_id, occupation_id=occupation_id, task_key=task_key)
        row.done = done
        row.done_at = utcnow() if done else None
        session.add(row)
    if task_key.startswith('skill:'):
        skill_key = task_key.split(':', 1)[1]
        info = catalog.skills.get(skill_key)
        if info is None:
            return
        if done:
            profiles.add_skill(user_id, info.label, key=skill_key, source='roadmap')
        else:
            with session_scope() as session:
                added = session.exec(select(UserSkill).where(UserSkill.user_id == user_id,
                                                             UserSkill.skill_id == info.id,
                                                             UserSkill.source == 'roadmap')).first()
                if added is not None:
                    session.delete(added)


def set_project(user_id: int, occupation_key: str, project_key: str, *, added: bool, done: bool = False) -> None:
    occupation_id = get_catalog().occupation_ids.get(occupation_key)
    if occupation_id is None:
        return
    task_key = f'project:{project_key}'
    with session_scope() as session:
        row = session.exec(select(RoadmapTask).where(RoadmapTask.user_id == user_id,
                                                     RoadmapTask.occupation_id == occupation_id,
                                                     RoadmapTask.task_key == task_key)).first()
        if not added:
            if row is not None:
                session.delete(row)
            return
        if row is None:
            row = RoadmapTask(user_id=user_id, occupation_id=occupation_id, task_key=task_key)
        row.done = done
        row.done_at = utcnow() if done else None
        session.add(row)


def set_weekly_hours(user_id: int, hours: int) -> None:
    with session_scope() as session:
        user = session.get(User, user_id)
        if user is not None:
            user.weekly_hours = max(1, min(40, int(hours)))
            session.add(user)


def career_choices(user_id: int) -> list[tuple[str, str]]:
    """Careers offered in the roadmap's career menu: the target, saved careers and the top matches."""
    from rukh.services import careers

    catalog = get_catalog()
    with session_scope() as session:
        user = session.get(User, user_id)
    keys: list[str] = []
    target = profiles.target_key(user) if user else None
    if target:
        keys.append(target)
    ranking = matching.rank_for_user(user_id)
    if ranking.ready:
        keys += [r.occupation.key for r in ranking.results[:6]]
    keys += sorted(careers.saved_keys(user_id))
    seen: set[str] = set()
    choices = []
    for key in keys:
        if key in catalog.occupations and key not in seen:
            seen.add(key)
            choices.append((key, catalog.occupations[key].title))
    return choices


def pdf_blocks(plan: Roadmap) -> list:
    """The roadmap as document blocks for the PDF export."""
    from rukh.services.documents import Block

    out = [Block('title', f'Roadmap: {plan.occupation.title}'),
           Block('subtitle', f'{plan.done} of {plan.total} steps done · about {plan.weeks_left} weeks left at '
                             f'{plan.weekly_hours} hours a week · Match Score {plan.result.rounded}')]
    for stage in plan.stages:
        out.append(Block('heading', f'{stage.title} ({stage.done} of {len(stage.tasks)})'))
        for task in stage.tasks:
            mark = 'Done' if task.done else 'To do'
            out.append(Block('row', task.title, mark))
            out.append(Block('small', task.detail))
            for res in task.resources[:2]:
                out.append(Block('small', f'{res.title}: {res.url}'))
    if plan.projects:
        out.append(Block('heading', 'Portfolio Project Ideas'))
        for idea in plan.projects:
            out.append(Block('row', idea.title, f'{idea.hours:g} h'))
            out.append(Block('para', idea.summary))
    if plan.optional_later:
        out += [Block('heading', 'Later'), Block('para', ', '.join(plan.optional_later))]
    out += [Block('space'), Block('small', 'Resources are free at the time of writing. Links marked as search results '
                                           'have not been reviewed by the Rukh team.')]
    return out
