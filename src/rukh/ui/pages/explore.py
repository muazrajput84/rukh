"""Explore Careers: browse the catalogue, filter, save and compare careers."""

from __future__ import annotations

from typing import TYPE_CHECKING
from urllib.parse import quote

from nicegui import ui

from rukh.db.seed import catalog_label, catalog_source
from rukh.domain import riasec
from rukh.domain.education import FIELDS, LEVEL_NAMES, requirement_text
from rukh.domain.scoring import MatchResult, OccupationProfile
from rukh.services import careers, matching
from rukh.services.catalog import get_catalog
from rukh.ui import session
from rukh.ui.components import (
    Segmented,
    box,
    button,
    count,
    field,
    icon,
    link_button,
    score_fill,
    score_text,
    text,
    text_button,
    toast,
    track,
)

if TYPE_CHECKING:
    from rukh.ui.shell import AppShell

TABS = (('overview', 'Overview'), ('skills', 'Skills'), ('education', 'Education'), ('related', 'Related'))


class ExplorePage:
    def __init__(self, shell: AppShell, career: str = '', q: str = '') -> None:
        self.shell = shell
        self.user_id = shell.user_id
        self.query = q
        self.field = ''
        self.level: int | None = None
        self.area = ''
        self.sort = 'match'
        self.saved_only = False
        self.tab = 'overview'
        self.compare: list[str] = []
        catalog = get_catalog()
        self.selected = career if career in catalog.occupations else ''
        self._ranking: matching.Ranking | None = None

    @property
    def ranking(self) -> matching.Ranking:
        """The person's matches, worked out once per visit: nothing on this page changes the profile."""
        if self._ranking is None:
            self._ranking = matching.rank_for_user(self.user_id)
        return self._ranking

    def rows(self) -> list[careers.CareerRow]:
        return careers.explore(self.user_id, query=self.query, field=self.field, level=self.level, area=self.area,
                               sort=self.sort, saved_only=self.saved_only, ranking=self.ranking)

    def build(self) -> None:
        ui.page_title('Explore Careers · Rukh')
        total = len(get_catalog().occupations)
        with box('rz-page'):
            with box('rz-head rz-in', 'header'):
                with box('rz-head__text'):
                    text('Explore Careers', 'rz-title', 'h1')
                    text(f'The {total} careers in {catalog_label()}, with ISCO-08 occupation codes.',
                         'rz-subtitle', 'p')
                self.scope = Segmented((('all', 'All Careers'), ('saved', 'Saved')), 'all', self._set_scope,
                                       label='Which careers', cls='rz-seg--wide')
                self._update_saved_label()
            with box('rz-grid-explore rz-in rz-d1'):
                with box('rz-card rz-card--list', 'section').props('aria-label=Careers').style('padding: 14px'):
                    self.filters()
                    self.career_list()
                    self.tray()
                with box('rz-card rz-card--detail', 'section').props('aria-labelledby=rz-career'):
                    self.detail()
        self._compare_dialog()

    # Filters

    def filters(self) -> None:
        with box('rz-col rz-gap-10').style('padding-bottom: 10px'):
            search = field(placeholder='Filter careers', value=self.query).props(
                'debounce=200 type=search aria-label="Filter careers"').classes('rz-field--search')
            search.mark('explore-query')
            with search.add_slot('prepend'):
                icon('search', 14, 2.1)
            search.on_value_change(lambda e: self._set('query', e.value or ''))
            with box('rz-row rz-gap-6 rz-row--wrap'):
                fields = {'': 'All fields', **{f: f for f in careers.fields()}}
                ui.select(fields, value='', on_change=lambda e: self._set('field', e.value or '')).props(
                    'borderless dense hide-bottom-space options-dense aria-label="Field"').classes(
                    'rz-field rz-field--select rz-grow').style('min-width: 140px')
                levels: dict[int | None, str] = {None: 'Any education'}
                levels.update({k: f'Up to {v}' for k, v in LEVEL_NAMES.items() if k >= 1})
                ui.select(levels, value=None, on_change=lambda e: self._set('level', e.value)).props(
                    'borderless dense hide-bottom-space options-dense aria-label="Education needed"').classes(
                    'rz-field rz-field--select rz-grow').style('min-width: 140px')
                areas = {'': 'Any interest', **{a: riasec.NAMES[a] for a in riasec.AREAS}}
                ui.select(areas, value='', on_change=lambda e: self._set('area', e.value or '')).props(
                    'borderless dense hide-bottom-space options-dense aria-label="Interest area"').classes(
                    'rz-field rz-field--select rz-grow').style('min-width: 140px')
            with box('rz-row rz-row--between'):
                text('Sort by', 'rz-note')
                Segmented((('match', 'Best Match'), ('az', 'A to Z')), self.sort, lambda v: self._set('sort', v),
                          label='Sort careers').element.style('width: 190px')

    def _set(self, name: str, value: object) -> None:
        setattr(self, name, value)
        self.career_list.refresh()

    def _set_scope(self, value: str) -> None:
        self.saved_only = value == 'saved'
        self.career_list.refresh()

    def _update_saved_label(self) -> None:
        self.scope.set_label('saved', f'Saved ({len(careers.saved_keys(self.user_id))})')

    # List

    @ui.refreshable_method
    def career_list(self) -> None:
        rows = self.rows()
        if not self.selected and rows:
            self.selected = rows[0].occupation.key
        with box('rz-col rz-gap-2 rz-scroll-list', 'ul'):
            if not rows:
                text('No saved careers yet. Use Save on a career to keep it here.' if self.saved_only else
                     'No careers match these filters.', 'rz-note', 'li').style('padding: 16px 8px')
            for row in rows:
                on = row.occupation.key == self.selected
                with box('', 'li'):
                    btn = text(row.occupation.title, 'rz-career-btn', 'button').props(
                        f'type=button data-fk="ex-{row.occupation.key}" aria-current={"true" if on else "false"}')
                    btn.on('click', lambda _, k=row.occupation.key: self.select(k))
                    with btn:
                        text(row.occupation.field, 'rz-career-btn__field')
                        with box('rz-career-btn__end', 'span'):
                            if row.saved:
                                icon('bookmark', 13, 2.2).props('aria-hidden=true')
                                text(', saved', 'rz-sr')
                            if row.score is not None:
                                text(str(row.score), f'rz-num {score_text(row.score)}').style(
                                    'font-size: 16px; font-weight: 600')
        shown = len(rows)
        total = len(get_catalog().occupations)
        text(f'Showing {shown} of {total} careers', 'rz-caption', 'p').style('padding: 10px 4px 0 4px')

    def select(self, key: str) -> None:
        self.selected = key
        self.tab = 'overview'
        ui.navigate.history.replace(f'/explore?career={quote(key)}')
        self.career_list.refresh()
        self.detail.refresh()

    # Compare tray

    @ui.refreshable_method
    def tray(self) -> None:
        if not self.compare:
            return
        with box('rz-tray'):
            n = len(self.compare)
            text(f'{n} career{"s" if n != 1 else ""} selected', 'rz-grow').style('font-size: 13px')
            button('Clear', self._clear_compare, variant='plain', size='sm', cls='rz-link')
            compare = button('Compare', self._open_compare, size='sm')
            compare.set_disabled(n < 2)

    def _toggle_compare(self, key: str) -> None:
        if key in self.compare:
            self.compare.remove(key)
        elif len(self.compare) >= careers.MAX_COMPARE:
            toast(f'You can compare up to {careers.MAX_COMPARE} careers')
            return
        else:
            self.compare.append(key)
        self.tray.refresh()
        self.detail.refresh()

    def _clear_compare(self) -> None:
        self.compare.clear()
        self.tray.refresh()
        self.detail.refresh()

    # Detail

    @ui.refreshable_method
    def detail(self) -> None:
        catalog = get_catalog()
        occ = catalog.occupations.get(self.selected)
        if occ is None:
            text('Choose a career to see its details.', 'rz-note')
            return
        ranking = self.ranking
        found = ranking.find(occ.key) if ranking.ready else None
        result = found[1] if found else None
        saved = occ.key in careers.saved_keys(self.user_id)
        with box('rz-col rz-gap-16 rz-swap rz-grow'):
            with box('rz-row rz-row--between').style('align-items: flex-start; gap: 20px'):
                with box('rz-col rz-gap-4'):
                    text(f'{occ.field} · ISCO-08 {occ.isco08}', 'rz-note')
                    text(occ.title, '', 'h2').props('id=rz-career').style(
                        'font-size: 28px; line-height: 1.15; font-weight: 700; letter-spacing: -0.02em')
                if result is not None:
                    with box('rz-col').style('align-items: flex-end; gap: 3px; flex-shrink: 0; white-space: nowrap'):
                        count(result.rounded, score_text(result.score)).style('font-size: 44px; line-height: 1; '
                                                                            'font-weight: 700')
                        with text('Match Score', 'rz-caption'):
                            text(f' {result.rounded}', 'rz-sr')
            with box('rz-row rz-row--wrap rz-gap-8'):
                button('Saved' if saved else 'Save', lambda: self._toggle_saved(occ.key, not saved),
                       variant='tinted' if saved else 'secondary', size='sm', icon_name='bookmark').props(
                    f'data-fk=ex-save aria-pressed={"true" if saved else "false"}').mark('save-career')
                in_compare = occ.key in self.compare
                button('In Compare' if in_compare else 'Add to Compare', lambda: self._toggle_compare(occ.key),
                       variant='tinted' if in_compare else 'secondary', size='sm',
                       icon_name='check' if in_compare else 'compare').props(
                    f'data-fk=ex-compare aria-pressed={"true" if in_compare else "false"}')
                text_button('Ask Rukh About This Career',
                            lambda: session.ask_rukh(f'Tell me about the {occ.title} career')).style(
                    'font-size: 14px; margin-left: 6px')
            Segmented(TABS, self.tab, self._set_tab, label='Career details').element.style('max-width: 460px')
            with box('rz-explore-body'):
                {'overview': self._overview, 'skills': self._skills, 'education': self._education,
                 'related': self._related}[self.tab](occ, result)
            with box('rz-row rz-row--wrap rz-gap-10').style(
                    'margin-top: auto; padding-top: 18px; border-top: 1px solid var(--rz-sep)'):
                if result is not None:
                    link_button('See Match Details', f'/matches?career={quote(occ.key)}')
                    link_button('View Roadmap', f'/roadmap?career={quote(occ.key)}', variant='secondary')
                else:
                    link_button('Add Skills to See Your Match', '/profile')
                text(f'Source: {catalog_source()}', 'rz-caption rz-push')

    def _set_tab(self, tab: str) -> None:
        self.tab = tab
        self.detail.refresh()

    def _toggle_saved(self, key: str, saved: bool) -> None:
        careers.set_saved(self.user_id, key, saved)
        toast('Saved to your careers' if saved else 'Removed from saved careers')
        self._update_saved_label()
        self.career_list.refresh()
        self.detail.refresh()

    def _overview(self, occ: OccupationProfile, result: MatchResult | None) -> None:
        with box('rz-grid-fit'):
            with box('rz-col rz-gap-12'):
                text(occ.summary, '', 'p').style('font-size: 15px; line-height: 1.55')
                text('Typical Tasks', 'rz-note rz-strong', 'h3')
                with box('rz-col rz-gap-6', 'ul').classes('rz-dots'):
                    for task in occ.tasks:
                        text(task, '', 'li')
                text('Work Style', 'rz-note rz-strong', 'h3')
                with box('rz-row rz-row--wrap rz-gap-6'):
                    for letter in riasec.holland_code(occ.riasec):
                        text(riasec.NAMES[letter], 'rz-pill').style('height: 28px; padding: 0 12px; font-size: 13px; '
                                                                    'font-weight: 500; color: var(--rz-text)')
            with box('rz-fitbox'):
                text('How You Fit', 'rz-note rz-strong', 'h3')
                if result is None:
                    text('Add skills or take the Interest Test to see how you fit.', 'rz-caption', 'p')
                    return
                for label, value in (('Skill fit', result.skill_fit), ('Interest fit', result.interest_fit),
                                     ('Education fit', result.education_fit)):
                    with box('rz-col rz-gap-6'):
                        with box('rz-row rz-row--between').style('font-size: 14px'):
                            text(label)
                            text('Not yet' if value is None else str(round(value)), 'rz-num rz-strong')
                        track(value or 0, score_fill(value or 0))
                skills, interest, education = result.weights.percent()
                text(f'Skills count {skills}%, interests {interest}% and education {education}% for you right now. '
                     'You can change the balance on Matches.', 'rz-caption', 'p')

    def _skills(self, occ: OccupationProfile, result: MatchResult | None) -> None:
        have = {c.requirement.key for c in result.coverage if c.complete} if result else set()
        for title, essential in (('Core Skills', True), ('Useful Extras', False)):
            items = [s for s in occ.skills if s.essential == essential]
            text(title, 'rz-note rz-strong', 'h3')
            with box('rz-chips', 'ul').style('margin-bottom: 8px'):
                for skill in items:
                    owned = skill.key in have
                    with box('rz-pill rz-pill--blue' if owned else 'rz-pill', 'li').style(
                            'height: 28px; padding: 0 12px; font-size: 13px; font-weight: 500; gap: 5px'):
                        if owned:
                            icon('check', 12, 2.6)
                        text(skill.label)
                        text(', in your profile' if owned else '', 'rz-sr')
        text('Blue skills are in your profile.', 'rz-caption', 'p')

    def _education(self, occ: OccupationProfile, result: MatchResult | None) -> None:
        req = occ.education
        with box('rz-group'):
            with box('rz-group__row'):
                text('Usual entry level', 'rz-grow')
                text(requirement_text(req)[:1].upper() + requirement_text(req)[1:], 'rz-muted')
            with box('rz-group__row'):
                text('Fields of study', 'rz-grow')
                names = [FIELDS[f] for f in req.fields] if req.fields else ['Any field']
                text(', '.join(names), 'rz-muted').style('text-align: right')
            with box('rz-group__row'):
                text('Your Education fit', 'rz-grow')
                value = result.education_fit if result else None
                text('Not yet' if value is None else f'{round(value)} out of 100', 'rz-muted')
        if req.regulated:
            text('This is a regulated profession in Pakistan: it needs the specific degree and registration with the '
                 'professional council.', 'rz-caption', 'p').style('padding-top: 10px')

    def _related(self, occ: OccupationProfile, result: MatchResult | None) -> None:
        related = careers.related(occ.key)
        if not related:
            text('No closely related careers in the catalogue yet.', 'rz-note', 'p')
            return
        text('Careers that share the most skills with this one.', 'rz-note', 'p')
        with box('rz-group').style('margin-top: 10px'):
            for other in related:
                row = text(other.title, 'rz-group__row rz-related', 'button').props('type=button')
                row.on('click', lambda _, k=other.key: self.select(k))
                with row:
                    text(other.field, 'rz-note rz-push')
                    icon('chevron', 13, 2.4, 'rz-muted')

    # Compare dialog

    def _compare_dialog(self) -> None:
        with ui.dialog() as self.compare_dialog, box('rz-sheet rz-sheet--wide'):
            text('Compare Careers', 'rz-sheet__title', 'h2')
            self.compare_table()
            with box('rz-sheet__actions'):
                button('Done', self.compare_dialog.close)

    def _open_compare(self) -> None:
        self.compare_table.refresh()
        self.compare_dialog.open()

    @ui.refreshable_method
    def compare_table(self) -> None:
        columns = careers.compare(self.user_id, self.compare, self.ranking)
        if not columns:
            return
        rows: list[tuple[str, list[str]]] = [
            ('Match Score', [str(c.result.rounded) if c.result else 'Not yet' for c in columns]),
            ('Skill fit', [str(round(c.result.skill_fit)) if c.result else 'Not yet' for c in columns]),
            ('Interest fit', [str(round(c.result.interest_fit)) if c.result and c.result.interest_fit is not None
                              else 'Not yet' for c in columns]),
            ('Education fit', [str(round(c.result.education_fit)) if c.result and c.result.education_fit is not None
                               else 'Not yet' for c in columns]),
            ('Usual entry', [requirement_text(c.occupation.education).capitalize() for c in columns]),
            ('Core skills you have', [f'{sum(1 for x in c.result.coverage if x.requirement.essential and x.complete)} '
                                      f'of {sum(1 for x in c.result.coverage if x.requirement.essential)}'
                                      if c.result else 'Not yet' for c in columns]),
            ('Work style', [', '.join(riasec.NAMES[a] for a in riasec.holland_code(c.occupation.riasec, 2))
                            for c in columns]),
        ]
        with box('rz-compare').style(f'grid-template-columns: 130px repeat({len(columns)}, minmax(120px, 1fr))'):
            text('', 'rz-compare__head')
            for c in columns:
                text(c.occupation.title, 'rz-compare__head rz-strong')
            for label, values in rows:
                text(label, 'rz-compare__label')
                for value in values:
                    text(value, 'rz-compare__cell')


def page(shell: AppShell, career: str = '', q: str = '') -> None:
    ExplorePage(shell, career, q).build()
