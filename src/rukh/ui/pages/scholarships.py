"""Scholarships: major programmes open to Pakistani students in plain words, a fit check against each programme's
published rules, and a tracker for the ones the person saves.

Text only: no official links or logos, and usual opening months instead of exact dates.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from nicegui import ui

from rukh.domain.education import FIELDS
from rukh.services import admin, auth, disciplines, profiles, scholarships, vault
from rukh.services.catalog import get_catalog
from rukh.ui.components import (
    Segmented,
    Switch,
    alert,
    box,
    button,
    card,
    field,
    icon,
    link,
    page_header,
    select,
    text,
    text_button,
    toast,
)
from rukh.ui.safety import attr

if TYPE_CHECKING:
    from rukh.ui.shell import AppShell

FIT_FILTERS = (('all', 'All'), ('yes', 'You can apply'), ('nearly', 'Nearly'), ('not', 'Not yet'))
TRACK = (('none', 'Not saved'), ('saved', 'Saved'), ('preparing', 'Preparing'), ('applied', 'Applied'),
         ('result', 'Result'))
PILL = {'green': 'rz-pill rz-pill--green', 'orange': 'rz-pill rz-pill--orange', 'blue': 'rz-pill rz-pill--blue',
        'red': 'rz-pill rz-pill--red', '': 'rz-pill'}
DOT = {'green': 'rz-dot rz-dot--green', 'orange': 'rz-dot rz-dot--orange', 'blue': 'rz-dot rz-dot--blue',
       'red': 'rz-dot rz-dot--red', '': 'rz-dot'}
MARKS = {'ok': ('rz-mark rz-mark--ok', 'check', 'Meets the rule'),
         'todo': ('rz-mark rz-mark--warn rz-flip', 'info', 'To do'),
         'no': ('rz-mark rz-mark--no', 'close', 'Not yet'),
         'unknown': ('rz-mark rz-mark--info', 'info', 'Worth checking')}


def mark(status: str) -> None:
    """A round status mark (tick, exclamation, cross or i) with a label for screen readers."""
    cls, name, label = MARKS.get(status, MARKS['unknown'])
    with box(cls, 'span').props(f'role=img aria-label="{attr(label)}"'):
        icon(name, 13, 3)


def fit_pill(fit: scholarships.Fit, cls: str = '') -> None:
    text(fit.label, f'{PILL.get(fit.tone, "rz-pill")} {cls}'.strip())


# Study details dialog


class DetailsDialog:
    """Edit the study details that the fit is worked out from. The Documents page opens the English part only."""

    def __init__(self, user_id: int, on_saved: Callable[[], Any]) -> None:
        self.user_id = user_id
        self.on_saved = on_saved
        self.section = 'all'
        years = {0.0: 'None yet', 0.5: 'Under a year', **{float(n): f'{n} year{"s" if n != 1 else ""}'
                                                          for n in range(1, 11)}}
        self.experience_options = years
        with ui.dialog() as self.dialog, box('rz-sheet rz-sch-sheet'):
            self.title = text('Your study details', 'rz-sheet__title', 'h2')
            self.lead = text('Used only to check your fit against each programme’s published rules. Never shared.',
                             'rz-note', 'p')
            with box('rz-col rz-gap-12') as self.degree_box, box('rz-form-grid'):
                self.degree = self._input('Degree name', 'degree', 'Type your degree name', 'maxlength=120')
                with box('rz-col rz-gap-6'):
                    text('Field of study', 'rz-label')
                    self.field_of = ui.select(disciplines.options(), value=None, with_input=True).props(
                        'borderless dense hide-bottom-space options-dense input-debounce=0 behavior=menu '
                        'placeholder="Choose or type your field" aria-label="Field of study"').classes(
                        'rz-field rz-field--select').mark('study-field')
                with box('rz-col rz-gap-6'):
                    text('Where you are now', 'rz-label')
                    self.stage = select(dict(scholarships.STAGES), 'studying', label='Where you are now').mark(
                        'study-stage')
                self.grad = self._input('Year you finish or finished', 'grad', 'Year',
                                        'inputmode=numeric maxlength=4')
                self.cgpa = self._input('CGPA', 'cgpa', 'Type your CGPA', 'inputmode=decimal maxlength=5')
                with box('rz-col rz-gap-6'):
                    text('Out of', 'rz-label')
                    self.scale = select({s: f'{s:.2f}' for s in scholarships.CGPA_SCALES}, 4.0,
                                        label='CGPA out of').mark('study-scale')
                with box('rz-col rz-gap-6'):
                    text('Level you want to study', 'rz-label')
                    self.level = select(dict(scholarships.TARGET_LEVELS), 'master',
                                        label='Level you want to study').mark('study-level')
            with box('rz-col rz-gap-12') as self.english_box:
                text('English test', 'rz-h3', 'h3')
                with box('rz-form-grid'):
                    with box('rz-col rz-gap-6'):
                        text('Test', 'rz-label')
                        self.test = select(dict(scholarships.ENGLISH_TESTS), 'none', self._test_changed,
                                           label='English test').mark('study-english')
                    self.score = self._input('Overall score', 'score', 'Type your score', 'maxlength=16')
                    self.test_date = self._input('Test date', 'date', '', 'type=date')
                text('Results are usually accepted for two years from the test date.', 'rz-caption', 'p')
            with box('rz-col rz-gap-12') as self.other_box:
                text('Age and experience', 'rz-h3', 'h3')
                with box('rz-form-grid'):
                    self.born = self._input('Year of birth', 'born', 'Year', 'inputmode=numeric maxlength=4')
                    with box('rz-col rz-gap-6'):
                        text('Work experience', 'rz-label')
                        self.experience = select(years, 0.0, label='Work experience').mark('study-experience')
                with box('rz-row rz-row--between'):
                    text('I have a GRE General score', '', 'span').props('id=rz-sd-gre').style('font-size: 14px')
                    self.gre = Switch(False, lambda _: None, labelledby='rz-sd-gre')
                with box('rz-row rz-row--between').style('align-items: flex-start'):
                    with box('rz-col rz-gap-2'):
                        text('Show women-only programmes as a fit', '', 'span').props('id=rz-sd-women').style(
                            'font-size: 14px')
                        text('Turn this on if these programmes are open to you.', 'rz-caption')
                    self.women = Switch(False, lambda _: None, labelledby='rz-sd-women')
            self.message = box('rz-col')
            with box('rz-sheet__actions'):
                button('Cancel', self.dialog.close, variant='secondary')
                button('Save', self._save).mark('study-save')

    @staticmethod
    def _input(label: str, name: str, placeholder: str, props: str) -> ui.input:
        """A labelled text field. The label's for attribute points at the input inside the field."""
        with box('rz-col rz-gap-6'):
            text(label, 'rz-label', 'label').props(f'for=rz-sd-{name}')
            element = field(placeholder=placeholder).props(f'for=rz-sd-{name} {props}').mark(f'study-{name}')
        return element

    def _test_changed(self, e: Any) -> None:
        if e.value == 'none':
            self.score.value = ''
            self.test_date.value = ''

    def open(self, section: str = 'all') -> None:
        self.section = section
        d = scholarships.details(self.user_id)
        self.degree.value = d.degree
        self.field_of.value = (d.discipline if disciplines.get(d.discipline) else
                               disciplines.guess(d.degree) or disciplines.for_field(d.field) or 'other')
        self.stage.value = d.stage if d.stage in scholarships.STAGES else 'studying'
        self.grad.value = str(d.graduation_year or '')
        self.cgpa.value = f'{d.cgpa:.2f}' if d.cgpa is not None else ''
        self.scale.value = d.cgpa_scale if d.cgpa_scale in scholarships.CGPA_SCALES else 4.0
        self.level.value = d.target_level if d.target_level in scholarships.TARGET_LEVELS else 'master'
        self.test.value = d.english_test if d.english_test in scholarships.ENGLISH_TESTS else 'none'
        self.score.value = d.english_score
        self.test_date.value = d.english_date.isoformat() if d.english_date else ''
        self.born.value = str(d.birth_year or '')
        nearest = min(self.experience_options, key=lambda v: abs(v - d.experience_years))
        self.experience.value = nearest
        self.gre.set_value(d.has_gre)
        self.women.set_value(d.show_women_only)
        english_only = section == 'english'
        self.title.text = 'Your English test' if english_only else 'Your study details'
        self.lead.text = ('Add the result once. It counts for every scholarship and your document checklist.'
                          if english_only else
                          'Used only to check your fit against each programme’s published rules. Never shared.')
        self.degree_box.set_visibility(not english_only)
        self.other_box.set_visibility(not english_only)
        self.message.clear()
        self.dialog.open()

    @staticmethod
    def _number(value: str | None, message: str, *, whole: bool = False) -> float | None:
        value = (value or '').strip()
        if not value:
            return None
        try:
            number = float(value)
        except ValueError:
            raise ValueError(message) from None
        if whole and not number.is_integer():
            raise ValueError(message)
        return number

    def _values(self) -> dict[str, Any]:
        values: dict[str, Any] = {
            'english_test': self.test.value,
            'english_score': (self.score.value or '') if self.test.value != 'none' else '',
            'english_date': (self.test_date.value or None) if self.test.value != 'none' else None,
        }
        if self.section == 'english':
            return values
        grad = self._number(self.grad.value, 'Type the year as a number, for example 2027.', whole=True)
        born = self._number(self.born.value, 'Type the year of birth as a number, for example 2004.', whole=True)
        values.update(
            degree=self.degree.value or '', discipline=self.field_of.value or 'other', stage=self.stage.value,
            graduation_year=int(grad) if grad is not None else None,
            cgpa_scale=float(self.scale.value),
            cgpa=self._number(self.cgpa.value, 'Enter your CGPA as a number, for example 3.42.'),
            target_level=self.level.value, birth_year=int(born) if born is not None else None,
            experience_years=float(self.experience.value or 0), has_gre=self.gre.value,
            show_women_only=self.women.value)
        return values

    def _save(self) -> None:
        try:
            scholarships.save_details(self.user_id, **self._values())
        except ValueError as error:
            self.message.clear()
            with self.message:
                alert(str(error))
            return
        self.dialog.close()
        toast('English test saved' if self.section == 'english' else 'Details saved. Your fit is up to date.')
        self.on_saved()


# The page


class ScholarshipsPage:
    def __init__(self, shell: AppShell, key: str = '') -> None:
        self.shell = shell
        self.user_id = shell.user_id
        self.query = ''
        self.fit = 'all'
        self.level = 'all'
        self.region = 'all'
        self.saved_only = False
        self.selected = key if scholarships.get(key) else ''
        self._load()
        if not self.selected:
            first_saved = next(iter(self.saved), '')
            self.selected = first_saved or self._shown()[0][0].key

    def _load(self) -> None:
        self.details = scholarships.details(self.user_id)
        self.fit_map = {p.key: scholarships.evaluate(p, self.details) for p in scholarships.programmes()}
        self.saved = scholarships.saved(self.user_id)
        user = auth.get_user(self.user_id)
        key = profiles.target_key(user) if user is not None else None
        self.target = get_catalog().occupations.get(key) if key else None
        self.picks = scholarships.best_matches(
            self.fit_map, self.details, self.target.field if self.target else '',
            self.target.education.fields if self.target else ())
        self.pick_rank = {pick.programme.key: pick.rank for pick in self.picks}

    def _shown(self) -> tuple[list[scholarships.Programme], dict[str, int]]:
        shown, tally = scholarships.browse(self.fit_map, query=self.query, fit=self.fit, level=self.level,
                                           region=self.region, saved_keys=set(self.saved) if self.saved_only else None)
        # Within each fit group, your top matches come first, in their order.
        shown.sort(key=lambda p: (scholarships.FIT_ORDER[scholarships.fit_group(self.fit_map[p.key])],
                                  self.pick_rank.get(p.key, scholarships.TOP_PICKS + 1)))
        return shown, tally

    def build(self) -> None:
        ui.page_title('Scholarships · Rukh')
        total = len(scholarships.programmes())
        with box('rz-page rz-sch'):
            subtitle = (f'{total} international scholarships open to Pakistani students, explained in plain words. '
                        'Rukh checks your fit against each programme’s published rules.')
            with page_header('Scholarships', subtitle), box('rz-sch-tools'):
                self.search = search = field(placeholder='Search by name, country or provider', value=self.query).props(
                    'debounce=250 type=search aria-label="Search scholarships"').classes(
                    'rz-field--search rz-sch-search')
                search.mark('sch-search')
                with search.add_slot('prepend'):
                    icon('search', 14, 2.1)
                search.on_value_change(lambda e: self._set('query', e.value or ''))
                self.saved_toggle()
            self.stats()
            self.top_picks()
            self.filters()
            with box('rz-sch-grid rz-in rz-d3'):
                with box('rz-col rz-gap-16 rz-sch-side'):
                    self.details_card()
                    with card('rz-card--list rz-sch-listcard', label='Scholarship list'):
                        self.programme_list()
                with card('rz-sch-detail', 'article').props('id=rz-sch-detail aria-labelledby=rz-sch-name'):
                    self.detail()
            self.unlisted()
        self.dialog = DetailsDialog(self.user_id, self._details_saved)

    # Header and filters

    @ui.refreshable_method
    def saved_toggle(self) -> None:
        on = self.saved_only
        button(f'Saved ({len(self.saved)})', self._toggle_saved_only, variant='tinted' if on else 'secondary',
               icon_name='bookmark').props(f'aria-pressed={"true" if on else "false"}').mark('sch-saved-only')

    def _toggle_saved_only(self) -> None:
        self.saved_only = not self.saved_only
        self.saved_toggle.refresh()
        self._refresh_list()

    @ui.refreshable_method
    def stats(self) -> None:
        counts = scholarships.counts(self.fit_map)
        if not self.details.saved:
            stage_note = 'For a typical final-year student. Add your details'
        elif self.details.stage == 'studying':
            stage_note = 'Open to you as a final-year student'
        else:
            stage_note = 'Based on your details'
        tiles = (('You can apply now', counts['yes'], stage_note),
                 ('Nearly', counts['nearly'], scholarships.nearly_note(self.fit_map)),
                 ('Saved', len(self.saved), 'Tracked on your Home page' if self.saved else 'Save one to track it'),
                 ('In progress', scholarships.in_progress(self.saved), 'Preparing or applied'))
        with box('rz-grid-4 rz-in rz-d1').props('role=list aria-label="Scholarship summary"'):
            for label, value, note in tiles:
                with box('rz-card rz-sch-stat').props('role=listitem'):
                    text(label, 'rz-note')
                    text(str(value), 'rz-big rz-num').mark(f'stat-{label.split()[0].lower()}')
                    text(note, 'rz-caption')

    @ui.refreshable_method
    def top_picks(self) -> None:
        d = self.details
        basis = [d.degree or FIELDS.get(d.field, 'your degree'),
                 f'CGPA {d.cgpa:.2f} of {d.cgpa_scale:.2f}' if d.cgpa is not None else 'CGPA not added yet']
        if self.target is not None:
            basis.append(f'target career {self.target.title}')
        next_step = scholarships.LEVEL_NAMES.get(scholarships.wanted_level(d), 'a master’s')
        with card('rz-sch-picks rz-in rz-d2', label='Your top scholarships').mark('sch-picks'):
            with box('rz-sch-picks__head'):
                with box('rz-sch-picks__badge', 'span'):
                    icon('star', 18, 2)
                with box('rz-col rz-gap-4 rz-grow'):
                    text(f'Your top {len(self.picks) or scholarships.TOP_PICKS} scholarships', 'rz-sch-picks__title',
                         'h2')
                    text(f'Ranked for your {", ".join(basis)} and {next_step} as your next step. Every published '
                         'rule is checked, including CGPA minimums. This shows fit, not the chance of winning.',
                         'rz-note', 'p')
                text_button('Edit Details', lambda: self.dialog.open()).props(
                    'aria-label="Edit the details used for your top scholarships"').style('font-size: 13px')
            if not self.picks:
                text('No programme fits your details yet. Add an English test result, or look at the ones marked '
                     'Nearly below to see what each one needs.', 'rz-note rz-sch-picks__none', 'p')
                return
            with box('rz-sch-picks__list', 'ol'):
                for pick in self.picks:
                    self._pick_row(pick)
            if not d.saved or d.cgpa is None:
                with box('rz-infobox rz-sch-picks__hint'):
                    icon('info', 16, 2.2)
                    text('Add your CGPA, English test and year of birth for a sharper list.', 'rz-note')

    def _pick_row(self, pick: scholarships.Pick) -> None:
        p = pick.programme
        uni = p.top_university
        with box('', 'li'):
            row = box(f'rz-sch-pick rz-sch-pick--{pick.rank}', 'button').props(
                f'type=button aria-label="{attr(f"Number {pick.rank}: {p.name}. {pick.fit.label}.")}"')
            row.on('click', lambda _, k=p.key: self.select(k, scroll=True))
            row.mark(f'pick-{pick.rank}')
            with row:
                text(str(pick.rank), 'rz-sch-pick__rank').props('aria-hidden=true')
                with box('rz-col rz-gap-6 rz-grow rz-sch-pick__main'):
                    with box('rz-sch-pick__top'):
                        text(p.name, 'rz-sch-pick__name')
                        if uni is not None:
                            self._uni_tag(uni)
                    text(f'{p.country} · {p.level} · {p.funding}', 'rz-caption')
                    with box('rz-sch-pick__why', 'ul').props('aria-label="Why it is ranked here"'):
                        for reason in pick.reasons[1:]:
                            with box('rz-sch-why', 'li'):
                                icon('check', 12, 2.6)
                                text(reason.label)
                with box('rz-sch-pick__side'):
                    fit_pill(pick.fit)
                    with box('rz-sch-pick__score').props(
                            f'role=img aria-label="{pick.score} of 100 ranking points"'):
                        text(str(pick.score), 'rz-num rz-sch-pick__points')
                        with box('rz-sch-pick__bar', 'span'):
                            box('rz-sch-pick__fill', 'span').style(f'width: {pick.score}%')

    @staticmethod
    def _uni_tag(uni: scholarships.TopUniversity, cls: str = '') -> None:
        label = f'{uni.name}, {uni.rank_label} in the {scholarships.ranking_label()}'
        with box(f'rz-sch-uni {cls}'.strip(), 'span').props(f'title="{attr(label)}" aria-label="{attr(label)}"'):
            icon('education', 12, 2.2)
            text(f'Top 50 university · QS #{uni.rank.lstrip("=")}')

    @ui.refreshable_method
    def filters(self) -> None:
        _, tally = scholarships.browse(self.fit_map, query=self.query, level=self.level, region=self.region,
                                       saved_keys=set(self.saved) if self.saved_only else None)
        with box('rz-sch-filters rz-in rz-d2'):
            with box('rz-filters').props('role=group aria-label="Filter by fit"'):
                for key, label in FIT_FILTERS:
                    chip = text(label, 'rz-filter', 'button').props(
                        f'type=button aria-pressed={"true" if self.fit == key else "false"}')
                    chip.on('click', lambda _, k=key: self._set('fit', k))
                    chip.mark(f'fit-{key}')
                    with chip:
                        text(str(tally[key]), 'rz-num rz-sch-count')
            box('rz-sch-divider', 'span').props('aria-hidden=true')
            with box('rz-filters').props('role=group aria-label="Filter by level"'):
                for key, label in (('all', 'All levels'), *scholarships.level_filters()):
                    chip = text(label, 'rz-filter', 'button').props(
                        f'type=button aria-pressed={"true" if self.level == key else "false"}')
                    chip.on('click', lambda _, k=key: self._set('level', k))
                    chip.mark(f'level-{key}')
            box('rz-sch-divider', 'span').props('aria-hidden=true')
            with box('rz-row rz-gap-8 rz-sch-region'):
                text('Region', 'rz-caption')
                options = {'all': 'All regions', **{r: r for r in scholarships.REGIONS}}
                select(options, self.region, lambda e: self._set('region', e.value or 'all'), label='Region',
                       cls='rz-sch-region__select').mark('sch-region')

    def _set(self, name: str, value: str) -> None:
        setattr(self, name, value)
        self.filters.refresh()
        self._refresh_list()

    def _refresh_list(self) -> None:
        self.programme_list.refresh()

    # Details card

    @ui.refreshable_method
    def details_card(self) -> None:
        d = self.details
        with card('rz-card--pad rz-sch-details', label='Your details'):
            with box('rz-sec-head'):
                text('Your details', 'rz-h3', 'h2')
                text_button('Edit', lambda: self.dialog.open()).props(
                    'aria-label="Edit your study details"').style('font-size: 13px').mark('edit-details')
            if not d.saved:
                with box('rz-infobox'):
                    icon('info', 16, 2.2)
                    text('Until you add your details, fit assumes a final-year bachelor’s student with no English '
                         'test and no work experience. Add your CGPA, English test and year of birth so Rukh can '
                         'check every rule.', 'rz-note')
            with box('rz-sch-dl', 'dl'):
                for label, value in scholarships.summary(d):
                    with box('rz-col rz-gap-2'):
                        text(label, 'rz-caption', 'dt')
                        text(value, 'rz-sch-dl__value', 'dd')
            text('Used only to check your fit. Never shared.', 'rz-caption', 'p')

    def _details_saved(self) -> None:
        self._load()
        self.details_card.refresh()
        self.stats.refresh()
        self.top_picks.refresh()
        self.filters.refresh()
        self.programme_list.refresh()
        self.detail.refresh()

    # List

    @ui.refreshable_method
    def programme_list(self) -> None:
        shown, _ = self._shown()
        total = len(scholarships.programmes())
        text(f'Showing {len(shown)} of {total}', 'rz-caption rz-sch-showing', 'p').props('aria-live=polite')
        with box('rz-sch-scroll', 'ul'):
            if not shown:
                with box('rz-col rz-gap-8 rz-sch-none', 'li'):
                    text('No saved scholarships yet. Use Save on a programme to keep it here.' if self.saved_only
                         else 'No scholarships match these filters.', 'rz-note', 'p')
                    text_button('Clear Filters', self._clear_filters).style('font-size: 13px; width: fit-content')
            for p in shown:
                fit = self.fit_map[p.key]
                on = p.key == self.selected
                rank = self.pick_rank.get(p.key)
                with box('', 'li'):
                    item = box('rz-sch-item' + (' is-pick' if rank else ''), 'button').props(
                        f'type=button aria-current={"true" if on else "false"}')
                    item.on('click', lambda _, k=p.key: self.select(k))
                    item.mark(f'sch-{p.key}')
                    with item:
                        with box('rz-col rz-gap-2 rz-grow'):
                            with box('rz-sch-item__top'):
                                if rank:
                                    text(f'#{rank}', 'rz-sch-item__rank').props(
                                        f'aria-label="Your number {rank} match" title="Your number {rank} match"')
                                text(p.name, 'rz-sch-item__name')
                                if p.key in self.saved:
                                    with box('rz-sch-item__saved', 'span').props('role=img aria-label=Saved'):
                                        icon('bookmark', 12, 2.4)
                            text(f'{p.country} · {p.level}', 'rz-caption')
                            text(f'{p.funding} · {scholarships.opens_label(p)}', 'rz-caption')
                            if p.top_university is not None:
                                self._uni_tag(p.top_university, 'rz-sch-uni--small')
                        fit_pill(fit, 'rz-sch-item__pill')

    def _clear_filters(self) -> None:
        self.fit, self.level, self.region, self.saved_only = 'all', 'all', 'all', False
        self.query = ''
        self.search.value = ''
        self.saved_toggle.refresh()
        self.filters.refresh()
        self.programme_list.refresh()

    def select(self, key: str, *, scroll: bool = False) -> None:
        """Show a programme. From the list the detail sits beside it on wide screens; from the top picks, or on
        narrow screens, the page scrolls to the detail."""
        self.selected = key
        ui.navigate.history.replace(f'/scholarships?key={quote(key)}')
        self.programme_list.refresh()
        self.detail.refresh()
        condition = 'true' if scroll else 'window.innerWidth < 1100'
        ui.run_javascript(f'if ({condition}) document.getElementById("rz-sch-detail")'
                          '.scrollIntoView({behavior: "smooth", block: "start"})')

    # Detail

    @ui.refreshable_method
    def detail(self) -> None:
        p = scholarships.get(self.selected)
        if p is None:
            text('Choose a scholarship to see its details.', 'rz-note', 'p')
            return
        fit = self.fit_map[p.key]
        status = self.saved[p.key].status if p.key in self.saved else 'none'
        with box('rz-col rz-sch-body rz-swap'):
            with box('rz-sch-head'):
                with box('rz-col rz-gap-4'):
                    rank = self.pick_rank.get(p.key)
                    if rank or p.top_university is not None:
                        with box('rz-row rz-row--wrap rz-gap-6 rz-sch-badges'):
                            if rank:
                                with box('rz-sch-matchtag', 'span'):
                                    icon('star', 12, 2.2)
                                    text(f'Your number {rank} match')
                            if p.top_university is not None:
                                uni = p.top_university
                                with box('rz-sch-uni', 'span'):
                                    icon('education', 12, 2.2)
                                    text(f'{uni.name} · {uni.rank_label} in the {scholarships.ranking_label()}')
                    text(p.name, 'rz-sch-title', 'h2').props('id=rz-sch-name')
                    text(p.provider, 'rz-note', 'p')
                    text(f'{p.country} · {p.level} · {p.funding}', 'rz-note', 'p')
                saved = status != 'none'
                button('Saved' if saved else 'Save', lambda: self._set_status(p.key, 'none' if saved else 'saved'),
                       variant='tinted' if saved else 'primary', icon_name='bookmark').props(
                    f'aria-pressed={"true" if saved else "false"}').mark('sch-save')
            self._fit_box(fit)
            with box('rz-sch-two'):
                self._para('What it covers', p.covers)
                self._para('Who can apply', p.who)
            self._months(p)
            with box('rz-sch-two'):
                self._para('How to apply', p.route)
                english = p.english if p.english.rstrip()[-1:] in '.!?' else p.english.rstrip() + '.'
                tests = f' Tests: {p.tests.rstrip(".")}.' if p.tests else ''
                self._para('English and tests', english + tests)
            self._documents(p)
            with box('rz-sch-two'):
                self._para('Pakistani applicants', p.pakistan)
                self._para('Tips', p.tips)
            with box('rz-col rz-gap-10'):
                with box('rz-sec-head'):
                    text('Track your application', 'rz-h3', 'h3').props('id=rz-sch-track')
                    text('Shown on your Home page' if status != 'none' else 'Save it to track it here and on Home',
                         'rz-note')
                Segmented(TRACK, status, lambda v: self._set_status(p.key, v), label='Application stage',
                          role='radiogroup', cls='rz-sch-track').element.mark('sch-track')
            box('rz-sep', 'span')
            with box('rz-sch-note'):
                with box('rz-sch-note__icon', 'span'):
                    icon('info', 14, 2.2)
                text('Months are usual opening months, not exact dates. Confirm every detail on the programme’s '
                     'official website before you apply, because rules and months can change. Written in Rukh’s own '
                     f'words from the official information. Last checked: {p.checked}. Rukh is not an agent: beware of '
                     'anyone who asks for money to secure a scholarship.', 'rz-caption', 'p')

    @staticmethod
    def _para(title: str, body: str) -> None:
        with box('rz-col rz-gap-6'):
            text(title, 'rz-h3', 'h3')
            text(body or 'Not published.', 'rz-sch-para', 'p')

    def _fit_box(self, fit: scholarships.Fit) -> None:
        with box('rz-sch-fit').props('aria-labelledby=rz-sch-fit-h'):
            with box('rz-sch-fit__head'):
                text('Can I apply now?', 'rz-h3', 'h3').props('id=rz-sch-fit-h')
                fit_pill(fit)
                text(fit.reason, 'rz-sch-fit__reason')
            with box('rz-sch-checks', 'ul'):
                for check in fit.checks:
                    with box('rz-sch-check', 'li'):
                        mark(check.status)
                        with box('rz-col rz-gap-2'):
                            text(check.label, 'rz-sch-check__label')
                            text(check.text, 'rz-caption')
            if any(c.key == 'age' and c.status == 'unknown' for c in fit.checks) and self.details.birth_year is None:
                text_button('Add your year of birth', lambda: self.dialog.open()).style('font-size: 13px; '
                                                                                       'width: fit-content')

    @staticmethod
    def _months(p: scholarships.Programme) -> None:
        now = date.today().month - 1
        with box('rz-col rz-gap-10'):
            with box('rz-sec-head'):
                text('Usual application months', 'rz-h3', 'h3')
                text(p.months or 'Months vary', 'rz-note')
            label = (f'Usually opens: {p.months}. This month is {scholarships.MONTHS[now]}.' if p.open_months
                     else f'{p.months}.')
            with box('rz-months').props(f'role=img aria-label="{attr(label)}"'):
                for i, short in enumerate(scholarships.SHORT_MONTHS):
                    cls = 'rz-month' + (' is-open' if i in p.open_months else '') + (' is-now' if i == now else '')
                    with box(cls):
                        box('rz-month__bar', 'span')
                        text(short, 'rz-month__label')
            if not p.open_months:
                text('This programme has no fixed round. Check with the provider when you plan your year.',
                     'rz-caption', 'p')

    def _documents(self, p: scholarships.Programme) -> None:
        view = vault.overview(self.user_id)
        rows = [(doc, *vault.doc_status(view, doc.key)) for doc in p.documents]
        counted = [r for r in rows if r[0].key != 'form']
        ready = sum(1 for r in counted if r[1] == 'Ready')
        with box('rz-col rz-gap-8'):
            with box('rz-sec-head'):
                text('Documents you need', 'rz-h3', 'h3')
                with box('rz-row rz-gap-10'):
                    text(f'{ready} of {len(counted)} ready', 'rz-note')
                    link('Open Documents', '/documents').style('font-size: 13px')
            with box('rz-sch-docs', 'ul'):
                for doc, label, tone in rows:
                    with box('rz-sch-doc', 'li'):
                        box(DOT.get(tone, 'rz-dot'), 'span')
                        text(doc.name, 'rz-sch-doc__name')
                        self._doc_action(doc.key, label)
                        text(label, PILL.get(tone, 'rz-pill'))
            text('Rukh checks file type, size and expiry dates and gives tips to improve your CV and statements. It '
                 'never edits official documents or writes reference letters. Passport, CNIC and medical certificate '
                 'are tracked by date only.', 'rz-caption', 'p')

    @staticmethod
    def _doc_action(key: str, label: str) -> None:
        if label == 'Write it':
            link('Use SOP and Letters', f'/letters?tab={key}').classes('rz-sch-doc__act')
        elif key == 'references' and label in ('Missing', 'Requested'):
            link('Use the Referee Kit', '/letters?tab=referees').classes('rz-sch-doc__act')
        elif key == 'english' and label == 'Missing':
            link('How to book a test', '/guides?tab=english').classes('rz-sch-doc__act')
        elif key == 'test' and label == 'Missing':
            text('Book it on the test provider’s website', 'rz-caption rz-sch-doc__act')
        elif label in ('Missing', 'Renew soon', 'Expired'):
            link('Update in Documents' if label != 'Missing' else 'Add it in Documents', '/documents').classes(
                'rz-sch-doc__act')
        elif label == 'Later':
            text('After admission or graduation', 'rz-caption rz-sch-doc__act')
        elif label == 'Fill online':
            text('Part of the application', 'rz-caption rz-sch-doc__act')

    def _set_status(self, key: str, value: str) -> None:
        before = key in self.saved
        status = None if value == 'none' else value
        scholarships.set_status(self.user_id, key, status)
        if status is not None and not before:
            admin.record('scholarships.saved')
            toast('Saved. Track it here and on Home.')
        elif status is None:
            toast('Removed from your saved scholarships')
        else:
            toast(f'Marked as {scholarships.STATUS_LABELS[status]}')
        self.saved = scholarships.saved(self.user_id)
        self.saved_toggle.refresh()
        self.stats.refresh()
        if self.saved_only:
            self.filters.refresh()
        self.programme_list.refresh()
        self.detail.refresh()

    # Programmes we checked but do not list

    def unlisted(self) -> None:
        rows = scholarships.not_listed()
        if not rows:
            return
        with box('rz-card rz-sch-unlisted rz-in rz-d4', 'details'):
            with box('rz-sch-unlisted__summary', 'summary'):
                with box('rz-col rz-gap-2 rz-grow'):
                    text(f'Programmes we checked but do not list ({len(rows)})', 'rz-h3')
                    text('Considered and left out, for example because Pakistan is not on the eligible list or they '
                         'are for government officials only.', 'rz-caption')
                icon('chevron-down', 15, 2.2, 'rz-sch-unlisted__chev')
            with box('rz-sch-unlisted__list', 'ul'):
                for row in rows:
                    with box('rz-sch-unlisted__row', 'li'):
                        text(row['name'], 'rz-sch-unlisted__name')
                        text(row['reason'], 'rz-caption')
            text(f'Checked on {scholarships.checked_label()}.', 'rz-caption rz-sch-unlisted__foot', 'p')


def page(shell: AppShell, key: str = '') -> None:
    ScholarshipsPage(shell, key).build()
