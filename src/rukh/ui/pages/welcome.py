"""The first sign-in, in four short steps: the plan after the degree, the degree, the skills and a target career.
Each step is saved when the student moves on, so Home and the matches are ready when they finish."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date

from fastapi.responses import RedirectResponse
from nicegui import ui

from rukh.domain.education import DEGREE_HINTS
from rukh.services import disciplines, onboarding, profiles
from rukh.services.catalog import get_catalog
from rukh.services.onboarding import Degree, OnboardingError
from rukh.ui import session, theme
from rukh.ui.components import (
    Segmented,
    alert,
    box,
    button,
    field,
    fit_band,
    icon,
    logo,
    select,
    text,
    text_button,
    toast,
)
from rukh.ui.safety import attr

OPTIONS = (
    ('job', 'applications', 'Start a job', 'Find careers that fit you, build your resume and practise interviews.'),
    ('study', 'scholarships', 'Study abroad', 'Find scholarships you can apply for and get your documents ready.'),
    ('both', 'path', 'Both', 'Keep both doors open. Rukh tracks each path for you.'),
    ('unsure', 'explore', 'Not sure yet', 'Explore careers and study options first. Rukh helps you decide.'),
)
STEPS = (('plan', 'Your plan'), ('degree', 'Your degree'), ('skills', 'Your skills'), ('career', 'Your career'))


class WelcomePage:
    def __init__(self, user_id: int, name: str, plan: str) -> None:
        self.user_id = user_id
        self.name = name
        self.plan = plan
        self.step = 'plan'
        self.degree = onboarding.current_degree(user_id)
        self.career: str | None = None
        self.picks: list[onboarding.CareerPick] = []

    def signed_out(self) -> bool:
        """True, and off to the sign-in page, when this browser is no longer signed in to this account, for
        example after signing out in another tab or when a guest session has ended."""
        if session.current_user_id() == self.user_id:
            return False
        ui.navigate.to('/signin')
        return True

    def build(self) -> None:
        ui.page_title('Welcome to Rukh')
        ui.timer(30, self.signed_out)
        with box('rz-welcome'):
            with box('rz-welcome__top'), ui.link(target='/').classes('rz-brand rz-plain').props(
                    'aria-label="Rukh home"'):
                logo('sm')
                text('Rukh')
            with box('rz-welcome__main', 'main').props('id=main'), box('rz-card rz-welcome__card rz-in'):
                self.body()

    # Frame

    @ui.refreshable_method
    def body(self) -> None:
        index = [key for key, _ in STEPS].index(self.step)
        with box('rz-wsteps', 'ol').props(f'aria-label="Sign-up progress, step {index + 1} of {len(STEPS)}"'):
            for position, (_key, label) in enumerate(STEPS):
                state = 'is-done' if position < index else ('is-on' if position == index else '')
                item = box(f'rz-wsteps__item {state}'.strip(), 'li')
                if position == index:
                    item.props('aria-current=step')
                with item:
                    with box('rz-wsteps__dot', 'span'):
                        if position < index:
                            icon('check', 12, 3)
                        else:
                            text(str(position + 1))
                    text(label, 'rz-wsteps__label')
                    text(', done' if position < index else (', current step' if position == index else ''),
                         'rz-sr')
        with box('rz-col rz-gap-22 rz-slide').mark(f'welcome-step-{self.step}'):
            {'plan': self._plan, 'degree': self._degree, 'skills': self._skills, 'career': self._career}[self.step]()

    def _go(self, step: str) -> None:
        self.step = step
        self.body.refresh()
        ui.run_javascript('window.scrollTo({top: 0, behavior: "smooth"})')

    def _message(self, message: str, kind: str = 'error') -> None:
        self.messages.clear()
        with self.messages:
            alert(message, kind)

    def _footer(self, back: Callable[[], None] | None, primary: str, on_primary: Callable[[], None], marker: str, *,
                skip: bool = True) -> None:
        self.messages = box('rz-col').props('aria-live=polite')
        with box('rz-row rz-row--between rz-row--wrap rz-gap-10 rz-welcome__foot'):
            with box('rz-row rz-gap-14'):
                if back:
                    text_button('Back', back).style('font-size: 14px').mark('welcome-back')
                if skip:
                    text_button('Skip for Now', self._skip).style('font-size: 14px')
            button(primary, on_primary, size='lg').style('min-width: 160px').mark(marker)

    def _skip(self) -> None:
        if self.signed_out():
            return
        onboarding.finish(self.user_id, self.plan or None, None)
        ui.navigate.to('/')

    # Step 1: plan

    def _plan(self) -> None:
        with box('rz-col rz-gap-8'):
            text('Step 1 of 4 · About two minutes', 'rz-kicker')
            first = self.name.split()[0] if self.name.split() else self.name
            text(f'Welcome to Rukh, {first}' if first and first != 'Guest' else 'Welcome to Rukh', 'rz-welcome__title',
                 'h1')
            text('Four quick steps so Rukh can show the careers that fit you. Your answers stay in your profile, and '
                 'you can change them any time.', 'rz-note', 'p').style('font-size: 15px')
        with box('rz-col rz-gap-10', 'fieldset').classes('rz-welcome__set').props(
                'role=radiogroup aria-labelledby=plan-legend'):
            text('What do you want to do after your degree?', 'rz-welcome__legend', 'legend').props(
                'id=plan-legend')
            self._options()
        self._footer(None, 'Continue', self._plan_done, 'welcome-continue')

    def _options(self) -> None:
        self.plan_buttons: dict[str, ui.element] = {}
        for key, name, title, note in OPTIONS:
            option = ui.element('button').classes('rz-plan').props('type=button role=radio')
            option.on('click', lambda _, k=key: self._set_plan(k))
            option.mark(f'plan-{key}')
            self.plan_buttons[key] = option
            with option:
                with box('rz-item__box rz-box--blue rz-plan__icon', 'span'):
                    icon(name, 19, 1.9)
                with box('rz-col rz-gap-2 rz-grow', 'span'):
                    text(title, 'rz-plan__title')
                    text(note, 'rz-note')
                box('rz-plan__dot', 'span')
        _mark_choice(self.plan_buttons, self.plan)

    def _set_plan(self, key: str) -> None:
        self.plan = key
        _mark_choice(self.plan_buttons, key)

    def _plan_done(self) -> None:
        if self.signed_out():
            return
        if not self.plan:
            self._message('Choose what you want to do after your degree, or select Skip for Now.', 'info')
            return
        onboarding.save_plan(self.user_id, self.plan)
        self._go('degree')

    # Step 2: degree

    def _degree(self) -> None:
        d = self.degree
        self.grad_date: date | None = d.graduation_date
        with box('rz-col rz-gap-6'):
            text('Step 2 of 4', 'rz-kicker')
            text('Tell us about your degree', 'rz-welcome__title', 'h1')
            text('Rukh uses your degree to suggest skills and to check which careers and scholarships suit you.',
                 'rz-note', 'p').style('font-size: 15px')
        with box('rz-form-grid'):
            with box('rz-col rz-gap-6'):
                text('Degree level', 'rz-fg__label', 'label').props('for=rz-level')
                self.level = select(dict(onboarding.DEGREE_OPTIONS), d.degree, self._level_changed,
                                    label='Degree level')
                self.level.props('for=rz-level').mark('degree-level')
                self.level_hint = text(DEGREE_HINTS.get(d.degree, ''), 'rz-caption')
            with box('rz-col rz-gap-6'):
                text('Field of study', 'rz-fg__label', 'label').props('for=rz-field')
                self.field = ui.select(disciplines.options(), value=d.discipline or None, with_input=True).props(
                    'borderless dense hide-bottom-space options-dense input-debounce=0 for=rz-field '
                    'placeholder="Choose or type your field" aria-label="Field of study" behavior=menu').classes(
                    'rz-field rz-field--select').mark('degree-field')
                text('Type to search, for example Mathematics or Pharmacy.', 'rz-caption')
        with box('rz-col rz-gap-6'):
            text('Degree name', 'rz-fg__label', 'label').props('for=rz-title')
            self.title = field(placeholder='Type your degree name', value=d.title).props(
                'for=rz-title maxlength=160 autocomplete=off').mark('degree-title')
            self.title.on('blur', self._title_done)
        with box('rz-col rz-gap-6'):
            text('University (optional)', 'rz-fg__label', 'label').props('for=rz-uni')
            self.institution = field(placeholder='Type your university name', value=d.institution).props(
                'for=rz-uni maxlength=160 autocomplete=organization')
            self.institution.mark('degree-university')
        with box('rz-col rz-gap-10'):
            text('Which semester are you in?', 'rz-fg__label').props('id=rz-sem')
            self.semester = Segmented([(s, s) for s in profiles.SEMESTERS], d.semester, lambda _: None,
                                      label='Semester', role='radiogroup', cls='rz-welcome__seg')
        with box('rz-form-grid rz-welcome__pair'):
            with box('rz-col rz-gap-6'):
                text('Graduation date (expected or finished)', 'rz-fg__label', 'label').props('for=rz-grad')
                self._date_picker()
            with box('rz-col rz-gap-6'):
                text('CGPA (optional)', 'rz-fg__label', 'label').props('for=rz-cgpa')
                with box('rz-row rz-gap-8'):
                    self.cgpa = field(placeholder='Type your CGPA',
                                      value='' if d.cgpa is None else f'{d.cgpa:.2f}').props(
                        'for=rz-cgpa inputmode=decimal maxlength=5 autocomplete=off').classes('rz-grow').mark(
                        'degree-cgpa')
                    self.cgpa.on_value_change(lambda: self._cgpa_picks.refresh())
                    self.scale = select({k: v for k, v in onboarding.CGPA_SCALES.items()}, d.cgpa_scale,
                                        lambda _: self._cgpa_picks.refresh(), label='CGPA scale').style(
                        'width: 140px')
                text('Or choose one:', 'rz-caption')
                self._cgpa_picks()
        text('Your CGPA is only used to check scholarship rules, and you can leave it empty.', 'rz-caption', 'p')
        self._footer(self._degree_back, 'Continue', self._degree_done, 'degree-continue')

    def _level_changed(self, _: object) -> None:
        self.level_hint.text = DEGREE_HINTS.get(str(self.level.value or ''), '')

    def _title_done(self) -> None:
        """A degree name typed before choosing the field fills the field in, for example BS Mathematics."""
        if not self.field.value:
            guess = disciplines.guess(self.title.value or '')
            if guess:
                self.field.value = guess

    # The graduation date: a calendar for the day, the month and the year.

    def _date_picker(self) -> None:
        first, last = onboarding.date_range()
        today = date.today()
        shown = self.grad_date or date(today.year + 1, 6, 30)
        with box('rz-date'):
            self.date_text = field(placeholder='Choose a date', value=_long_date(self.grad_date)).props(
                'for=rz-grad readonly aria-haspopup=dialog').classes('rz-grow').mark('degree-date')
            with self.date_text.add_slot('append'):
                icon('calendar', 17, 1.9, 'rz-date__icon')
            with ui.menu().props('no-parent-event') as self.date_menu:
                self.calendar = ui.date(value=self.grad_date.isoformat() if self.grad_date else None,
                                        on_change=self._date_chosen).props(
                    f'minimal today-btn first-day-of-week=1 default-year-month="{shown:%Y/%m}" '
                    f'navigation-min-year-month="{first:%Y/%m}" navigation-max-year-month="{last:%Y/%m}"').classes(
                    'rz-calendar').mark('degree-calendar')
                with box('rz-row rz-row--between rz-calendar__foot'):
                    text_button('Clear', self._date_clear).style('font-size: 14px')
                    button('Done', self.date_menu.close, size='sm')
            self.date_text.on('click', self.date_menu.open)
            self.date_text.on('keydown.enter', self.date_menu.open)

    def _date_chosen(self, _: object) -> None:
        value = self.calendar.value
        try:
            self.grad_date = date.fromisoformat(str(value)) if value else None
        except ValueError:
            self.grad_date = None
        self.date_text.value = _long_date(self.grad_date)
        if self.grad_date:
            self.date_menu.close()

    def _date_clear(self) -> None:
        self.grad_date = None
        self.calendar.value = None
        self.date_text.value = ''
        self.date_menu.close()

    @ui.refreshable_method
    def _cgpa_picks(self) -> None:
        scale = float(self.scale.value or 4.0) if hasattr(self, 'scale') else 4.0
        picks = onboarding.CGPA_PICKS if scale == 4.0 else onboarding.CGPA_PICKS_5
        typed = (self.cgpa.value or '').strip().replace(',', '.') if hasattr(self, 'cgpa') else ''
        try:
            current = float(typed) if typed else None
        except ValueError:
            current = None
        with box('rz-cgpa-picks').props('role=group aria-label="Common CGPAs"'):
            for value in picks:
                label = f'{value:.2f}'
                on = current is not None and abs(current - value) < 0.001
                chip = text(label, 'rz-cgpa-pick' + (' is-on' if on else ''), 'button').props(
                    f'type=button aria-pressed={"true" if on else "false"} aria-label="CGPA {label}"')
                chip.on('click', lambda _, v=label: self._pick_cgpa(v))
                chip.mark(f'cgpa-{label}')

    def _pick_cgpa(self, value: str) -> None:
        self.cgpa.value = value

    def _degree_form(self) -> tuple[Degree, str]:
        """What is in the degree form now, and a problem with the CGPA if it is not a number."""
        raw = (self.cgpa.value or '').strip().replace(',', '.')
        problem = ''
        try:
            cgpa = float(raw) if raw else None
        except ValueError:
            cgpa, problem = None, 'Enter your CGPA as a number, for example 3.40, or leave it empty.'
        degree = Degree(degree=str(self.level.value or 'bachelor'), title=self.title.value or '',
                        discipline=str(self.field.value or ''), institution=self.institution.value or '',
                        semester=self.semester.value or '', graduation_date=self.grad_date, cgpa=cgpa,
                        cgpa_scale=float(self.scale.value or 4.0), education_id=self.degree.education_id)
        return degree, problem

    def _degree_back(self) -> None:
        # Keep what was typed, so coming back to this step shows it again.
        self.degree, _ = self._degree_form()
        self._go('plan')

    def _degree_done(self) -> None:
        if self.signed_out():
            return
        degree, problem = self._degree_form()
        if problem:
            self._message(problem)
            return
        try:
            onboarding.save_degree(self.user_id, degree)
        except (OnboardingError, ValueError) as error:
            self._message(str(error))
            return
        self.degree = onboarding.current_degree(self.user_id)
        self._go('skills')

    # Step 3: skills

    def _skills(self) -> None:
        with box('rz-col rz-gap-6'):
            text('Step 3 of 4', 'rz-kicker')
            text('Which skills do you have?', 'rz-welcome__title', 'h1')
            text(f'Pick at least {onboarding.MIN_SKILLS} skills you can already use, even at a basic level. Tap a '
                 'suggestion or search for any skill.', 'rz-note', 'p').style('font-size: 15px')
        self._chosen()
        with box('rz-col rz-gap-8'):
            text('Search skills', 'rz-fg__label', 'label').props('for=rz-skill')
            with box('rz-row rz-gap-8'):
                self.draft = field(placeholder='Type skill').classes('rz-grow').props(
                    'for=rz-skill autocomplete=off').mark('welcome-skill')
                button('Add', self._submit_skill, variant='secondary')
            self.draft.on_value_change(lambda: self._suggestions.refresh())
            self.draft.on('keydown.enter', self._submit_skill)
            self._suggestions()
        self._footer(lambda: self._go('degree'), 'Show My Careers', self._skills_done, 'skills-continue')

    @ui.refreshable_method
    def _chosen(self) -> None:
        skills = profiles.list_skills(self.user_id)
        count = sum(1 for s in skills if s.matched)
        with box('rz-col rz-gap-8 rz-welcome__chosen'):
            with box('rz-row rz-row--between'):
                text('Your skills', 'rz-fg__label')
                need = max(0, onboarding.MIN_SKILLS - count)
                text(f'{count} added' + (f' · {need} more to go' if need else ' · Ready'),
                     'rz-caption' + ('' if need else ' rz-welcome__ready')).mark('skills-count')
            with box('rz-chips', 'ul').props('aria-label="Your skills"').style('min-height: 36px'):
                if not skills:
                    text('No skills yet. Tap a suggestion below.', 'rz-note', 'li')
                for skill in skills:
                    with box('rz-chip' + ('' if skill.matched else ' rz-chip--unmatched'), 'li'):
                        text(skill.label)
                        with ui.element('button').classes('rz-chip__x').props(
                                f'type=button aria-label="Remove {attr(skill.label)}"').on(
                                'click', lambda _, s=skill: self._remove_skill(s.id)):
                            icon('close', 10, 3)

    @ui.refreshable_method
    def _suggestions(self) -> None:
        query = (self.draft.value or '').strip()
        if query:
            title = 'Matching skills'
            items = [(m.key, m.label) for m in profiles.suggest_skills(self.user_id, query, limit=8)]
            if not items:
                title = 'Not in the skills list yet. Add keeps your wording, but it will not change your matches.'
        else:
            programme = disciplines.get(self.degree.discipline)
            title = (f'Suggested for {self.degree.title or programme.label}' if programme and programme.skills
                     else 'Popular skills')
            items = onboarding.suggested_skills(self.user_id, self.degree.field, onboarding.SUGGESTED_SKILLS,
                                                self.degree.discipline)
        with box('rz-col rz-gap-8'):
            text(title, 'rz-note')
            with box('rz-row rz-row--wrap rz-gap-8'):
                for key, label in items:
                    chip = text(label, 'rz-chip-add', 'button')
                    chip.props(f'type=button aria-label="Add {attr(label)} to your skills"')
                    chip.on('click', lambda _, k=key, lb=label: self._add_skill(lb, k))
                    with chip:
                        icon('plus', 11, 3)

    def _submit_skill(self) -> None:
        query = (self.draft.value or '').strip()
        if not query:
            return
        # Only a confident match counts as a listed skill; otherwise the wording is kept and the suggestions shown
        # under the box let the student pick a listed skill themselves.
        found = get_catalog().index.resolve(query)
        self._add_skill(query, found.key if found else None)

    def _add_skill(self, label: str, key: str | None) -> None:
        if self.signed_out():
            return
        try:
            result = profiles.add_skill(self.user_id, label, key=key, source='suggested' if key else 'typed')
        except profiles.ProfileError as error:
            toast(str(error))
            return
        if not result.added:
            toast(result.message)
        self.draft.value = ''
        self._chosen.refresh()
        self._suggestions.refresh()

    def _remove_skill(self, user_skill_id: int) -> None:
        if self.signed_out():
            return
        profiles.remove_skill(self.user_id, user_skill_id)
        self._chosen.refresh()
        self._suggestions.refresh()

    def _skills_done(self) -> None:
        count = onboarding.matched_skill_count(self.user_id)
        if count < onboarding.MIN_SKILLS:
            need = onboarding.MIN_SKILLS - count
            self._message(f'Add {need} more skill{"" if need == 1 else "s"} from the list so Rukh can match careers '
                          'to you.', 'info')
            return
        self.picks = onboarding.top_careers(self.user_id)
        self.career = None
        self._go('career')

    # Step 4: career

    def _career(self) -> None:
        with box('rz-col rz-gap-6'):
            text('Step 4 of 4', 'rz-kicker')
            text('Careers that fit you best', 'rz-welcome__title', 'h1')
            text('Ranked by Match Score from your degree and skills. Choose one as your target career, and Rukh '
                 'builds your roadmap for it. You can change it any time.', 'rz-note', 'p').style('font-size: 15px')
        if not self.picks:
            text('Rukh needs a few more skills to suggest careers. Go back and add some, or decide later.', 'rz-note',
                 'p')
        self._careers()
        text('The Interest Test on Home makes these matches more personal. It takes about five minutes.',
             'rz-caption', 'p')
        self.messages = box('rz-col').props('aria-live=polite')
        with box('rz-row rz-row--between rz-row--wrap rz-gap-10 rz-welcome__foot'):
            with box('rz-row rz-gap-14'):
                text_button('Back', lambda: self._go('skills')).style('font-size: 14px').mark('welcome-back')
                text_button('Decide Later', lambda: self._finish(None)).style('font-size: 14px').mark(
                    'career-later')
            button('Set as My Target Career', self._finish_chosen, size='lg').mark('career-finish')

    def _careers(self) -> None:
        self.career_buttons: dict[str, ui.element] = {}
        with box('rz-col rz-gap-10', 'fieldset').classes('rz-welcome__set').props(
                'role=radiogroup aria-labelledby=career-legend'):
            text('Your top matches', 'rz-sr', 'legend').props('id=career-legend')
            for position, pick in enumerate(self.picks):
                option = ui.element('button').classes('rz-plan rz-career').props('type=button role=radio')
                option.on('click', lambda _, k=pick.key: self._set_career(k))
                option.mark(f'career-{pick.key}')
                self.career_buttons[pick.key] = option
                with option:
                    with box(f'rz-career__score rz-career__score--{fit_band(pick.score)}', 'span').props(
                            f'aria-label="Match Score {pick.score} out of 100"'):
                        text(str(pick.score), 'rz-career__num')
                        text('match', 'rz-career__unit')
                    with box('rz-col rz-gap-2 rz-grow', 'span'):
                        with box('rz-row rz-gap-8 rz-row--wrap', 'span'):
                            text(pick.title, 'rz-plan__title')
                            if position == 0:
                                text('Top match', 'rz-pill rz-career__top')
                        text(pick.reason, 'rz-note')
                    box('rz-plan__dot', 'span')
        _mark_choice(self.career_buttons, self.career)

    def _set_career(self, key: str) -> None:
        self.career = key
        _mark_choice(self.career_buttons, key)

    def _finish_chosen(self) -> None:
        if self.career is None:
            self._message('Choose one of the careers, or select Decide Later.', 'info')
            return
        self._finish(self.career)

    def _finish(self, career: str | None) -> None:
        if self.signed_out():
            return
        try:
            onboarding.finish(self.user_id, self.plan or None, career)
        except OnboardingError as error:
            self._message(str(error))
            return
        if career is not None:
            title = next((p.title for p in self.picks if p.key == career), 'your career')
            toast(f'{title} is your target career. Your roadmap is ready.')
        ui.navigate.to('/scholarships' if self.plan == 'study' else '/')


def _long_date(value: date | None) -> str:
    """15 June 2027, the way dates are written in Pakistan."""
    return f'{value.day} {value:%B %Y}' if value else ''


def _mark_choice(options: dict[str, ui.element], chosen: str | None) -> None:
    """Show which option is chosen by updating the buttons in place, so keyboard focus stays where it is."""
    for key, option in options.items():
        on = key == chosen
        option.classes(remove='is-on')
        if on:
            option.classes('is-on')
        option.props(f'aria-checked={"true" if on else "false"}')


def welcome_page() -> RedirectResponse | None:
    user = session.current_user()
    if user is None or user.id is None:
        return RedirectResponse('/signin')
    if user.is_admin:  # the first sign-in questions are about a student's plan; administrators skip them
        return RedirectResponse('/admin')
    theme.apply(user.theme, reduce_motion=user.reduce_motion, text_size=user.text_size)
    WelcomePage(user.id, user.name, user.plan).build()
    return None
