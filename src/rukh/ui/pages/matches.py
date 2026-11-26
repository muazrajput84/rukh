"""Matches: ranked careers, the reasons behind each score and the Best Next Skill."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING
from urllib.parse import quote

from nicegui import events, ui

from rukh.db.seed import catalog_label
from rukh.domain.education import requirement_text
from rukh.domain.scoring import MatchResult
from rukh.services import admin, matching, profiles
from rukh.services.catalog import get_catalog
from rukh.ui.components import (
    box,
    button,
    count,
    fit_band,
    fit_legend,
    icon,
    link_button,
    score_fill,
    score_text,
    text,
    toast,
    track,
)
from rukh.ui.safety import attr

FIT_WORDS = {'strong': 'Strong fit', 'good': 'Good fit', 'building': 'Still building'}

if TYPE_CHECKING:
    from rukh.ui.shell import AppShell

LIST_SIZE = 10


class MatchesPage:
    def __init__(self, shell: AppShell, career: str = '') -> None:
        self.shell = shell
        self.user_id = shell.user_id
        user = shell.user
        self.balance = user.balance
        self.target = profiles.target_key(user)
        started = time.perf_counter()
        self.ranking = matching.rank_for_user(self.user_id, self.balance)
        if self.ranking.ready:
            admin.record('matches', round((time.perf_counter() - started) * 1000, 1))
        catalog = get_catalog()
        if career in catalog.occupations:
            self.selected = career
        elif self.target and self.ranking.ready:
            self.selected = self.target
        else:
            self.selected = self.ranking.results[0].occupation.key if self.ranking.results else ''
        self.preview_key: str | None = None
        self.swaps = 0

    def build(self) -> None:
        ui.page_title('Matches · Rukh')
        catalog = get_catalog()
        with box('rz-page'):
            with box('rz-head rz-in', 'header'):
                with box('rz-head__text'):
                    text('Your Matches', 'rz-title', 'h1')
                    text(f'Ranked from the {len(catalog.occupations)} careers in {catalog_label()}.',
                         'rz-subtitle', 'p')
                if self.ranking.ready:
                    self.balance_control()
            if not self.ranking.ready:
                self._empty()
                return
            with box('rz-grid-list rz-in rz-d1'):
                with box('rz-card rz-card--list', 'section').props('aria-label="Ranked careers"'):
                    self.ranked_list()
                    fit_legend().style('padding: 10px 8px 2px 8px')
                    text('Match Scores run from 0 to 100. They show fit, not the chance of getting a job.',
                         'rz-caption', 'p').style('margin-top: auto; padding: 12px')
                with box('rz-card', 'section').props('aria-labelledby=rz-sel').style('padding: 26px 28px 22px 28px'):
                    self.detail()

    def _empty(self) -> None:
        with box('rz-card rz-in rz-d1', 'section'), box('rz-empty'):
            with box('rz-empty__icon'):
                icon('matches', 26, 1.8)
            text('Your matches appear here', 'rz-h2', 'h2')
            text('Add a few skills or take the Interest Test. Rukh compares them with every career in the catalogue.',
                 'rz-note', 'p').style('max-width: 420px')
            with box('rz-row rz-gap-10'):
                link_button('Add Skills', '/profile')
                link_button('Take the Interest Test', '/interests', variant='secondary')

    # Balance

    def balance_control(self) -> None:
        enabled = self.ranking.has_interests
        with box('rz-col rz-gap-6').style('width: 380px; max-width: 100%'):
            self.weights_label()
            slider = ui.element('input').classes('rz-range').props(
                f'type=range min=0 max=100 step=5 value={self.balance} '
                f'aria-label="Balance between skills and interests"')
            if not enabled:
                slider.props('disabled')
            slider.on('input', self._balance_input, throttle=0.08,
                      js_handler='(e) => emit(Number(e.target.value))')
            slider.on('change', self._balance_saved, js_handler='(e) => emit(Number(e.target.value))')
            self.slider = slider
            if not enabled:
                text('Take the Interest Test to balance skills against interests.', 'rz-caption')
            elif not self.ranking.has_education:
                text('Add your education to include Education fit (15%).', 'rz-caption')
            else:
                text('Education always counts 15%.', 'rz-caption')

    @ui.refreshable_method
    def weights_label(self) -> None:
        skills, interest, _ = self.ranking.weights.percent()
        with box('rz-row rz-row--between rz-note'):
            with text('Skills '):
                text(f'{skills}%', 'rz-num').style('font-weight: 600; color: var(--rz-text)')
            with text('Interests '):
                text(f'{interest}%', 'rz-num').style('font-weight: 600; color: var(--rz-text)')

    def _balance_input(self, e: events.GenericEventArguments) -> None:
        value = int(e.args) if isinstance(e.args, (int, float)) else self.balance
        self._apply_balance(value)

    def _balance_saved(self, e: events.GenericEventArguments) -> None:
        value = int(e.args) if isinstance(e.args, (int, float)) else self.balance
        self._apply_balance(value)
        profiles.update_preferences(self.user_id, balance=value)

    def _apply_balance(self, value: int) -> None:
        value = max(0, min(100, round(value / 5) * 5))
        if value == self.balance and self.ranking.balance == value:
            return
        self.balance = value
        self.ranking = matching.rank_for(self.ranking.profile, value)
        skills, interest, education = self.ranking.weights.percent()
        self.slider.props(f'value={value} aria-valuetext="Skills {attr(skills)}%, interests {attr(interest)}%, '
                          f'education {attr(education)}%"')
        self.weights_label.refresh()
        self.ranked_list.refresh()
        self.detail.refresh()

    # List

    def _shown(self) -> list[tuple[int, MatchResult]]:
        shown = list(enumerate(self.ranking.results[:LIST_SIZE], start=1))
        if not any(r.occupation.key == self.selected for _, r in shown):
            found = self.ranking.find(self.selected)
            if found:
                shown.append(found)
        return shown

    @ui.refreshable_method
    def ranked_list(self) -> None:
        with box('rz-col rz-gap-2', 'ol'):
            for position, result in self._shown():
                on = result.occupation.key == self.selected
                with box('', 'li'), ui.element('button').classes('rz-match-btn').props(
                        f'type=button data-fk="m-{result.occupation.key}" aria-current={"true" if on else "false"}').on(
                        'click', lambda _, k=result.occupation.key: self.select(k)):
                    text(str(position), 'rz-num rz-match-btn__rank')
                    text(result.occupation.title, 'rz-grow').style('font-size: 14px; font-weight: 500')
                    if result.occupation.key == self.target:
                        text('Target', 'rz-pill').style(
                            'background: rgba(255,255,255,0.2); color: inherit' if on else '')
                    text(str(result.rounded), 'rz-num' + ('' if on else f' {score_text(result.score)}')).style(
                        'font-size: 17px; font-weight: 600')

    def select(self, key: str) -> None:
        if key == self.selected:
            return
        self.selected = key
        self.preview_key = None
        self.swaps += 1
        ui.navigate.history.replace(f'/matches?career={quote(key)}')
        self.ranked_list.refresh()
        self.detail.refresh()

    # Detail

    @ui.refreshable_method
    def detail(self) -> None:
        found = self.ranking.find(self.selected)
        if found is None:
            return
        position, base = found
        profile = self.ranking.profile
        info = matching.detail(base, profile)
        result = matching.preview(base, profile, self.preview_key) if self.preview_key else base
        weights = result.weights
        skill_w, int_w, edu_w = weights.percent()
        occupation = result.occupation

        with box('rz-col rz-gap-22 rz-swap rz-grow'):
            with box('rz-row rz-row--between').style('align-items: flex-start; gap: 24px'):
                with box('rz-col rz-gap-6'):
                    text(f'{occupation.field} · ISCO-08 {occupation.isco08} · Rank {position}', 'rz-note')
                    text(occupation.title, '', 'h2').props('id=rz-sel').style(
                        'font-size: 28px; line-height: 1.15; font-weight: 700; letter-spacing: -0.02em')
                    text(occupation.summary, 'rz-note', 'p').style('max-width: 560px')
                with box('rz-col').style('align-items: flex-end; gap: 3px; flex-shrink: 0; white-space: nowrap'):
                    count(result.rounded, score_text(result.score)).style(
                        'font-size: 48px; line-height: 1; font-weight: 700; letter-spacing: -0.02em')
                    with text('Match Score', 'rz-caption'):
                        text(f' {result.rounded}', 'rz-sr')
                    text(FIT_WORDS[fit_band(result.score)], f'rz-pill rz-fit-pill--{fit_band(result.score)}')

            with box('rz-parts'):
                self._part('Skill fit', result.skill_fit, f'{skill_w}%', None)
                self._part('Interest fit', result.interest_fit, f'{int_w}%', 'Take the Interest Test')
                self._part('Education fit', result.education_fit, f'{edu_w}%', 'Add your education')

            with box('rz-col rz-gap-12'):
                text('Why This Match', 'rz-h3', 'h3')
                factors = matching.detail(result, profile).factors if self.preview_key else info.factors
                biggest = max((f.points for f in factors), default=1.0) or 1.0
                with box('rz-col rz-gap-10', 'ul'):
                    for factor in factors:
                        with box('rz-factor', 'li'):
                            sign = 'rz-factor__sign' + ('' if factor.positive else ' rz-factor__sign--minus')
                            with box(sign, 'span'):
                                icon('plus' if factor.positive else 'minus', 10, 3.6)
                            with text(factor.text):
                                verb = 'adds' if factor.positive else 'keeps'
                                tail = 'to the score' if factor.positive else 'from the score'
                                text(f', {verb} about {round(factor.points)} points {tail}', 'rz-sr')
                            track(factor.points / biggest * 92, '' if factor.positive else 'rz-fill--orange')
                text('Bar sizes show how many points each reason adds to the score or keeps from it.',
                     'rz-caption rz-factor-note')

            self._core_skills(result)
            self._best_next(base, info.next_skill)

        self._footer(occupation.key)

    def _part(self, label: str, value: float | None, weight: str, missing: str | None) -> None:
        with box('rz-part'):
            with box('rz-row rz-row--between rz-note'):
                text(label)
                text(f'counts {weight}')
            if value is None:
                text('Not yet', '').style('font-size: 20px; font-weight: 700')
                text(missing or '', 'rz-caption')
            else:
                text(str(round(value)), 'rz-num').style('font-size: 24px; font-weight: 700; letter-spacing: -0.01em')
                track(value, score_fill(value))

    def _core_skills(self, result: MatchResult) -> None:
        core = [c for c in result.coverage if c.requirement.essential]
        if not core:
            return
        with box('rz-col rz-gap-10'):
            with box('rz-row rz-row--baseline rz-gap-8'):
                text('Core Skills', 'rz-h3', 'h3')
                text(f'{sum(1 for c in core if c.complete)} of {len(core)} in your profile', 'rz-note')
            with box('rz-chips', 'ul'):
                for cov in core:
                    have = cov.complete
                    partly = not have and cov.credit > 0
                    cls = 'rz-pill rz-pill--blue' if have else ('rz-pill rz-pill--orange' if partly else 'rz-pill')
                    with box(cls, 'li').style('height: 26px; padding: 0 10px; font-weight: 500; gap: 5px'):
                        if have:
                            icon('check', 12, 2.6)
                        text(cov.requirement.label)
                        text(', in your profile' if have else (', partly covered' if partly else ', missing'), 'rz-sr')
            requirement = result.occupation.education
            if requirement.regulated:
                text(f'Entry needs {requirement_text(requirement)}. This is a regulated profession in Pakistan.',
                     'rz-caption', 'p')

    def _best_next(self, base: MatchResult, next_skill: matching.NextSkill | None) -> None:
        if next_skill is None:
            with box('rz-alert rz-alert--ok'):
                icon('check', 15, 2.2)
                text('You list every skill this career asks for.')
            return
        previewing = self.preview_key == next_skill.key
        with box('rz-whatif'):
            with box('rz-whatif__badge', 'span'):
                icon('trend', 18, 2.2)
            with box('rz-col rz-gap-2 rz-grow'):
                text('What-If Preview' if previewing else 'Best Next Skill', 'rz-whatif__kicker')
                text(next_skill.label, '').style('font-size: 16px; font-weight: 600')
                if previewing:
                    note = ('Showing your scores as if you had learned it. '
                            f'Skill fit {round(next_skill.skill_fit_before)} to {round(next_skill.skill_fit_after)}.')
                else:
                    note = (f'Skill fit {round(next_skill.skill_fit_before)} to {round(next_skill.skill_fit_after)}, '
                            f'Match Score {round(next_skill.score_before)} to {round(next_skill.score_after)}.')
                text(note, 'rz-note')
            preview = button('Reset' if previewing else 'Preview', lambda: self._toggle_preview(next_skill.key),
                             variant='surface', size='sm')
            preview.props(f'data-fk=m-preview aria-pressed={"true" if previewing else "false"}')
            button('Add to Profile', lambda: self._add_skill(next_skill.key), variant='tinted', size='sm')

    def _toggle_preview(self, key: str) -> None:
        self.preview_key = None if self.preview_key == key else key
        self.detail.refresh()

    def _add_skill(self, key: str) -> None:
        try:
            result = profiles.add_skill(self.user_id, get_catalog().skill_label(key), key=key, source='suggested')
        except profiles.ProfileError as error:
            toast(str(error))
            return
        toast(result.message)
        self.preview_key = None
        self.ranking = matching.rank_for_user(self.user_id, self.balance)
        self.ranked_list.refresh()
        self.detail.refresh()

    # Footer

    def _footer(self, key: str) -> None:
        vote = matching.get_vote(self.user_id, key)
        with box('rz-row rz-row--wrap rz-gap-10').style(
                'margin-top: 20px; padding-top: 18px; border-top: 1px solid var(--rz-sep)'):
            if key == self.target:
                with box('rz-pill rz-pill--blue rz-pill--lg', 'span'):
                    icon('check', 13, 2.6)
                    text('Your target career')
                button('Remove as Target', self._clear_target, variant='secondary').props('data-fk=m-target')
            else:
                button('Set as Target Career', lambda: self._set_target(key)).props('data-fk=m-target')
            link_button('Update Profile', '/profile', variant='secondary')
            text('Was this helpful?', 'rz-note rz-push')
            for value, label in (('up', 'Helpful'), ('down', 'Not helpful')):
                pressed = vote == value
                with ui.element('button').classes('rz-btn rz-btn--round ' + (
                        'rz-btn--pressed' if pressed else 'rz-btn--secondary')).props(
                        f'type=button data-fk="m-vote-{value}" aria-label="{attr(label)}" '
                        f'aria-pressed={"true" if pressed else "false"}').on(
                        'click', lambda _, v=value, k=key, p=pressed: self._vote(k, None if p else v)):
                    icon('thumb', 15, 1.9).style('transform: rotate(180deg)' if value == 'down' else '')

    def _set_target(self, key: str) -> None:
        profiles.set_target(self.user_id, key)
        self.target = key
        toast(f'{get_catalog().occupations[key].title} is now your target career')
        self.ranked_list.refresh()
        self.detail.refresh()

    def _clear_target(self) -> None:
        profiles.set_target(self.user_id, None)
        self.target = None
        toast('Target career cleared')
        self.ranked_list.refresh()
        self.detail.refresh()

    def _vote(self, key: str, vote: str | None) -> None:
        matching.set_vote(self.user_id, key, vote)
        if vote == 'up':
            toast('Thanks for your feedback')
        elif vote == 'down':
            toast('Thanks. This helps us check the matches.')
        self.detail.refresh()


def page(shell: AppShell, career: str = '') -> None:
    MatchesPage(shell, career).build()
