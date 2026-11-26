"""Roadmap: the steps from today's profile to a career, with free resources, progress and project ideas."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING
from urllib.parse import quote

from nicegui import events, ui

from rukh.domain.text import join_names, with_article
from rukh.services import documents, profiles
from rukh.services import roadmap as service
from rukh.services.catalog import get_catalog
from rukh.ui.components import box, button, icon, link_button, text, text_button, toast
from rukh.ui.safety import attr

if TYPE_CHECKING:
    from rukh.ui.shell import AppShell

KIND_NAMES = {'course': 'Course', 'docs': 'Guide', 'video': 'Videos', 'practice': 'Practice', 'search': 'Search'}


def _wave(x: float) -> float:
    """Height of the journey line at x (0 to 1000), inside a 44 unit tall box."""
    return 22 + 7 * math.sin(x / 1000 * 2 * math.pi * 1.2 + 0.5)


def _x(fraction: float) -> float:
    return 20 + 950 * max(0.0, min(1.0, fraction))


def journey(plan: service.Roadmap, previous: float | None = None) -> float:
    """A drawn path from Start to the career, with a marker for how far the person has come.

    On the first visit the line draws itself and the marker pops in. After a step is ticked, the line and the marker
    move from where they were (previous, 0 to 1) to the new place. Returns the progress shown, for the next redraw."""
    total = plan.total or 1
    progress = plan.done / total
    stops: list[tuple[float, str, bool]] = [(0.0, 'Start', True)]
    running = 0
    for stage in plan.stages[:-1]:
        running += len(stage.tasks)
        stops.append((running / total, stage.title, stage.done == len(stage.tasks)))
    stops.append((1.0, plan.occupation.title, plan.done >= plan.total))
    points = ' '.join(f'{"M" if i == 0 else "L"}{x:.0f},{_wave(x):.2f}' for i, x in enumerate(range(20, 971, 10)))
    here = _x(progress)
    start = progress if previous is None else max(0.0, min(1.0, previous))
    was = _x(start)
    moving = previous is not None
    svg = (f'<svg class="rz-journey__svg" viewBox="0 0 1000 44" preserveAspectRatio="none" aria-hidden="true" '
           f'focusable="false"><path d="{points}" class="rz-journey__track"></path>'
           f'<path d="{points}" class="rz-journey__done" pathLength="1"></path></svg>')
    label = f'{plan.done} of {plan.total} steps done on the way to {plan.occupation.title}'
    style = (f'--rz-p: {progress:.4f}; --rz-p0: {0 if not moving else start:.4f}; '
             f'--rz-x0: {was / 10:.2f}%; --rz-y0: {14 + _wave(was):.1f}px')
    cls = 'rz-journey' + (' is-moving' if moving else '')
    with box(cls).props(f'role=img aria-label="{attr(label)}"').style(style):
        ui.html(svg, sanitize=False, tag='div').classes('rz-journey__line')
        last = len(stops) - 1
        for i, (fraction, _name, reached) in enumerate(stops):
            x = _x(fraction)
            cls = 'rz-journey__stop' + (' is-done' if reached else '') + (' is-end' if i == last else '')
            box(cls, 'span').style(f'left: {x / 10:.2f}%; top: {14 + _wave(x):.1f}px')
        # Start and the career sit under the ends; each stage's name sits under the stretch of line it covers.
        text('Start', 'rz-journey__label is-first').style(f'left: {_x(0) / 10:.2f}%')
        bounds = [fraction for fraction, _, _ in stops]
        for stage, a, b in zip(plan.stages, bounds, bounds[1:], strict=False):
            if b - a > 0.08:
                text(stage.title, 'rz-journey__label is-stage').style(f'left: {_x((a + b) / 2) / 10:.2f}%')
        text(plan.occupation.title, 'rz-journey__label is-last').style(f'left: {_x(1) / 10:.2f}%')
        if progress < 1:
            box('rz-journey__here', 'span').style(f'left: {here / 10:.2f}%; top: {14 + _wave(here):.1f}px')
            text('You are here', 'rz-journey__you' + (' is-first' if progress == 0 else '')).style(
                f'left: {here / 10:.2f}%')
    return progress


class RoadmapPage:
    def __init__(self, shell: AppShell, career: str = '') -> None:
        self.shell = shell
        self.user_id = shell.user_id
        self.career = career if career in get_catalog().occupations else None
        self.plan = service.build(self.user_id, self.career)
        self._shown: float | None = None  # progress the journey line last showed, so a tick animates from there

    def build(self) -> None:
        ui.page_title('Roadmap · Rukh')
        with box('rz-page'):
            self.content()

    def _reload(self) -> None:
        self.plan = service.build(self.user_id, self.plan.occupation.key if self.plan else self.career)

    # Layout

    @ui.refreshable_method
    def content(self) -> None:
        plan = self.plan
        with box('rz-head rz-in', 'header'):
            with box('rz-head__text'):
                text('Roadmap', 'rz-title', 'h1')
                if plan is None:
                    text('Steps from your profile today to a career, using free resources.', 'rz-subtitle', 'p')
                else:
                    goal = with_article(plan.occupation.title)
                    text(f'Your plan to become {goal}, using free resources.', 'rz-subtitle', 'p')
            if plan is not None:
                with box('rz-row rz-row--wrap rz-gap-8'):
                    choices = dict(service.career_choices(self.user_id))
                    choices.setdefault(plan.occupation.key, plan.occupation.title)
                    ui.select(choices, value=plan.occupation.key, on_change=self._change_career).props(
                        'borderless dense hide-bottom-space options-dense aria-label=Career').classes(
                        'rz-field rz-field--select').style('min-width: 210px').mark('roadmap-career')
                    if not plan.is_target:
                        button('Set as Target Career', self._set_target, variant='tinted')
                    button('Export PDF', self._export, variant='secondary', icon_name='download')
        if plan is None:
            self._empty()
            return
        with box('rz-card rz-road-summary rz-in rz-d1', 'section').props('aria-label=Progress'):
            self.summary()
        with box('rz-in rz-d2'):
            self.stages()
        with box('rz-in rz-d3'):
            self.projects()
        text('Resources are free at the time of writing. Search links are marked as not reviewed. '
             'Time estimates are rough guides.', 'rz-caption', 'p')

    def _empty(self) -> None:
        with box('rz-card rz-in rz-d1', 'section'), box('rz-empty'):
            with box('rz-empty__icon'):
                icon('roadmap', 26, 1.8)
            text('Your roadmap appears here', 'rz-h2', 'h2')
            text('Add a few skills or take the Interest Test. Rukh then plans the steps to your best match or '
                 'your target career.', 'rz-note', 'p').style('max-width: 440px')
            with box('rz-row rz-gap-10'):
                link_button('Add Skills', '/profile')
                link_button('Take the Interest Test', '/interests', variant='secondary')

    # Summary

    @ui.refreshable_method
    def summary(self) -> None:
        plan = self.plan
        if plan is None:
            return
        essential = round(100 * plan.essential_have / plan.essential_total) if plan.essential_total else 100
        with box('rz-road-stats'):
            with box('rz-road-stat'):
                text('Steps done', 'rz-note')
                text(f'{plan.done} of {plan.total}', 'rz-road-stat__value')
                text(f'{plan.percent}%', 'rz-note rz-num')
            with box('rz-road-stat'):
                text('Core skills', 'rz-note')
                text(f'{plan.essential_have} of {plan.essential_total}', 'rz-road-stat__value')
                text(f'{essential}%', 'rz-note rz-num')
            with box('rz-road-stat'):
                text('Time left', 'rz-note')
                weeks = plan.weeks_left
                text('All steps done' if weeks == 0 else f'About {weeks} week{"s" if weeks != 1 else ""}',
                     'rz-road-stat__value')
                with box('rz-row rz-gap-6 rz-note'):
                    text('at')
                    hours = {h: str(h) for h in sorted({*service.HOURS_CHOICES, plan.weekly_hours})}
                    ui.select(hours, value=plan.weekly_hours, on_change=self._set_hours).props(
                        'borderless dense hide-bottom-space options-dense aria-label="Hours a week"').classes(
                        'rz-field rz-field--select rz-field--mini')
                    text('hours a week')
        self._shown = journey(plan, self._shown)

    def _set_hours(self, e: events.ValueChangeEventArguments) -> None:
        service.set_weekly_hours(self.user_id, int(e.value))
        self._reload()
        self.summary.refresh()

    # Stages

    @ui.refreshable_method
    def stages(self) -> None:
        plan = self.plan
        if plan is None:
            return
        with box('rz-road-grid'):
            for number, stage in enumerate(plan.stages, start=1):
                complete = stage.done == len(stage.tasks)
                with box('rz-card rz-stage', 'section').props(f'aria-labelledby=rz-stage-{stage.key}'):
                    with box('rz-row rz-gap-10'):
                        with box('rz-stage__num' + (' is-done' if complete else ''), 'span'):
                            if complete:
                                icon('check', 12, 3)
                            else:
                                text(str(number))
                        text(stage.title, 'rz-h3 rz-grow', 'h2').props(f'id=rz-stage-{stage.key}')
                        text(f'{stage.done} of {len(stage.tasks)}', 'rz-note rz-num')
                    with box('rz-col', 'ul'):
                        for task in stage.tasks:
                            self._task(task)
                    if stage.key == 'extra' and plan.optional_later:
                        text(f'Later, when you have time: {join_names(list(plan.optional_later), 4)}.', 'rz-caption',
                             'p').style('margin-top: auto; padding-top: 8px')

    def _task(self, task: service.Task) -> None:
        with box('rz-task' + (' is-done' if task.done else ''), 'li'):
            if task.automatic:
                with box('rz-tick' + (' is-done' if task.done else ''), 'span').props(
                        f'role=img aria-label="{"Done" if task.done else "Not done yet"}"'):
                    icon('check', 11, 3.2)
            else:
                tick = ui.element('button').classes('rz-tick' + (' is-done' if task.done else '')).props(
                    f'type=button role=checkbox aria-checked={"true" if task.done else "false"} '
                    f'aria-label="{attr(task.title)}"').mark(f'task-{task.key}')
                tick.on('click', lambda _, t=task: self._toggle(t))
                with tick:
                    icon('check', 11, 3.2)
            with box('rz-col rz-gap-2 rz-grow'):
                with box('rz-row rz-gap-8'):
                    if task.link and task.link.startswith('/'):
                        ui.link(task.title, task.link).classes('rz-task__title rz-plain')
                    elif task.link == '#projects':
                        text_button(task.title, self._scroll_projects, 'rz-task__title rz-task__btn')
                    else:
                        text(task.title, 'rz-task__title')
                    if task.best_next:
                        text('Best next', 'rz-pill rz-pill--blue rz-push')
                if task.resources:
                    self._resources(task)
                else:
                    text(task.detail, 'rz-caption')

    def _resources(self, task: service.Task) -> None:
        first, others = task.resources[0], task.resources[1:]
        with box('rz-row rz-gap-4 rz-caption rz-row--wrap'):
            ui.link(first.provider, first.url, new_tab=True).classes('rz-res-link').props(
                f'rel="noopener noreferrer" title="{attr(first.title)}"')
            cost = 'Free' if first.reviewed else 'Search results, not reviewed'
            text(f'· {cost} · {task.hours:g} h')
        if others:
            with box('rz-more', 'details'):
                text(f'{len(others)} more option{"s" if len(others) != 1 else ""}', 'rz-more__summary', 'summary')
                with box('rz-col rz-gap-4', 'ul'):
                    for res in others:
                        with box('rz-row rz-gap-4 rz-caption rz-row--wrap', 'li'):
                            ui.link(res.provider, res.url, new_tab=True).classes('rz-res-link').props(
                                'rel="noopener noreferrer"')
                            text(f'· {res.title} · {KIND_NAMES.get(res.kind, res.kind)} · {res.hours:g} h')

    def _toggle(self, task: service.Task) -> None:
        if self.plan is None:
            return
        service.set_task(self.user_id, self.plan.occupation.key, task.key, not task.done)
        if task.kind == 'learn' and task.skill_key:
            label = get_catalog().skill_label(task.skill_key)
            toast(f'Added {label} to your profile' if not task.done else f'Removed {label} from your profile')
        else:
            toast('Step done' if not task.done else 'Step marked as not done')
        self._refresh_parts()

    def _refresh_parts(self) -> None:
        self._reload()
        self.summary.refresh()
        self.stages.refresh()
        self.projects.refresh()

    def _scroll_projects(self) -> None:
        ui.run_javascript('document.getElementById("rz-projects")'
                          '?.scrollIntoView({behavior: "smooth", block: "start"})')

    # Projects

    @ui.refreshable_method
    def projects(self) -> None:
        plan = self.plan
        if plan is None or not plan.projects:
            return
        with box('rz-card rz-card--pad', 'section').props('id=rz-projects aria-labelledby=h-proj'):
            with box('rz-row rz-row--between rz-row--wrap rz-row--baseline'):
                text('Portfolio Project Ideas', 'rz-h2', 'h2').props('id=h-proj')
                text('Chosen to practise the skills you are missing', 'rz-note')
            with box('rz-ideas'):
                for idea in plan.projects:
                    with box('rz-idea'):
                        text(idea.title, 'rz-strong').style('font-size: 14px')
                        text(idea.summary, 'rz-note', 'p')
                        with box('rz-row rz-gap-8 rz-idea__foot'):
                            text(f'{join_names(list(idea.skills), 3)} · {idea.hours:g} h', 'rz-caption rz-grow')
                            self._idea_actions(idea)

    def _idea_actions(self, idea: service.ProjectIdea) -> None:
        if idea.done:
            text('Done', 'rz-pill rz-pill--green')
            text_button('Undo', lambda: self._set_project(idea, True, False)).style('font-size: 13px')
        elif idea.added:
            text_button('Mark Done', lambda: self._set_project(idea, True, True)).style('font-size: 13px')
            button('Added', lambda: self._set_project(idea, False, False), variant='tinted', size='sm',
                   icon_name='check', aria_label=f'Remove {idea.title} from your plan')
        else:
            button('Add', lambda: self._set_project(idea, True, False), variant='surface', size='sm', icon_name='plus',
                   aria_label=f'Add {idea.title} to your plan')

    def _set_project(self, idea: service.ProjectIdea, added: bool, done: bool) -> None:
        if self.plan is None:
            return
        service.set_project(self.user_id, self.plan.occupation.key, idea.key, added=added, done=done)
        if done:
            toast('Project marked as done. Add it to your resume under Projects.')
        elif added:
            toast('Project added to your plan')
        else:
            toast('Project removed from your plan')
        self._refresh_parts()

    # Header actions

    def _change_career(self, e: events.ValueChangeEventArguments) -> None:
        key = str(e.value)
        if self.plan is not None and key == self.plan.occupation.key:
            return
        self.plan = service.build(self.user_id, key)
        self._shown = None
        ui.navigate.history.replace(f'/roadmap?career={quote(key)}')
        self.content.refresh()

    def _set_target(self) -> None:
        if self.plan is None:
            return
        profiles.set_target(self.user_id, self.plan.occupation.key)
        toast(f'{self.plan.occupation.title} is now your target career')
        self._reload()
        self._shown = None
        self.content.refresh()

    def _export(self) -> None:
        if self.plan is None:
            return
        pdf = documents.to_pdf(service.pdf_blocks(self.plan), 'report', f'Roadmap: {self.plan.occupation.title}')
        name = f'Rukh_Roadmap_{self.plan.occupation.key}.pdf'
        ui.download.content(pdf, name, 'application/pdf')
        toast(f'Your roadmap is downloading as {name}')


def page(shell: AppShell, career: str = '') -> None:
    RoadmapPage(shell, career).build()
