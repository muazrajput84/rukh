"""Profile: skills, education, interests and target career."""

from __future__ import annotations

from typing import TYPE_CHECKING

from nicegui import run, ui

from rukh.domain import riasec
from rukh.domain.education import DEGREES, LEVEL_NAMES, degree_for_level
from rukh.domain.text import join_names
from rukh.services import admin, disciplines, documents, interests, matching, photos, profiles, scholarships, vault
from rukh.services import resume as resume_service
from rukh.services.catalog import get_catalog
from rukh.ui.components import (
    FilePicker,
    Segmented,
    Switch,
    alert,
    box,
    button,
    error_toast,
    field,
    icon,
    icon_button,
    link,
    link_button,
    ring,
    text,
    text_button,
    toast,
    track,
)
from rukh.ui.pages.documents import PhotoPicker
from rukh.ui.safety import attr
from rukh.ui.shell import initials

if TYPE_CHECKING:
    from rukh.ui.shell import AppShell

KINDS = (('all', 'All'), ('technical', 'Technical'), ('soft', 'Soft'))


def riasec_rows(scores: dict[str, int], small: bool = False) -> None:
    code = riasec.holland_code(scores)
    with box('rz-col rz-gap-8' if small else 'rz-col rz-gap-10', 'ul'):
        for area in riasec.AREAS:
            top = area in code
            with box(f'rz-riasec{" rz-riasec--small" if small else ""}', 'li'):
                text(riasec.NAMES[area], 'rz-strong' if top else 'rz-muted')
                track(scores.get(area, 0), '' if top else 'rz-fill--neutral', '' if small else 'rz-track--thick')
                text(str(scores.get(area, 0)), 'rz-num rz-muted').style('text-align: right')


class ProfilePage:
    def __init__(self, shell: AppShell, skill: str = '') -> None:
        self.shell = shell
        self.user_id = shell.user_id
        self.kind = 'all'
        self.prefill = get_catalog().skills[skill].label if skill in get_catalog().skills else ''
        self.cv_selected: set[str] = set()

    def build(self) -> None:
        ui.page_title('Profile · Rukh')
        with box('rz-page'):
            with box('rz-head rz-in', 'header'):
                with box('rz-head__text'):
                    text('Profile', 'rz-title', 'h1')
                    text('What you know, what you enjoy and what you’ve studied. '
                         'Your matches update when this changes.', 'rz-subtitle', 'p')
                link_button('See Matches', '/matches')
            with box('rz-grid-side'):
                with box('rz-col rz-gap-16'):
                    with box('rz-card rz-in rz-d1', 'section').props('aria-label="About you"'):
                        self.about()
                    with box('rz-card rz-card--pad rz-in rz-d2', 'section').props('aria-labelledby=h-int'):
                        self.interest_card()
                    with box('rz-card rz-card--pad rz-in rz-d3', 'section').props('aria-labelledby=h-cv'):
                        self.cv_card()
                with box('rz-col rz-gap-16'):
                    with box('rz-card rz-in rz-d1', 'section').style('padding: 20px 22px 22px 22px; gap: 16px').props(
                            'aria-labelledby=h-skills'):
                        self.skills_header()
                        self.chips()
                        self.adder()
                    with box('rz-card rz-in rz-d2', 'section').style('padding: 18px 22px 8px 22px').props(
                            'aria-labelledby=h-edu'):
                        self.education()
        self._details_dialog()
        self._education_dialog()
        self._cv_dialog()

    # About

    @ui.refreshable_method
    def about(self) -> None:
        user = self.shell.user
        catalog = get_catalog()
        education = profiles.list_education(self.user_id)
        strength = profiles.profile_strength(self.user_id)
        photo = photos.photo_url(self.user_id, 256)
        with box('rz-row rz-gap-16').style('padding: 20px 20px 14px 20px'):
            if photo:
                ui.image(photo).classes('rz-avatar rz-avatar--photo rz-profile-photo').props('alt=""').mark(
                    'profile-photo')
            else:
                text(initials(user.name), 'rz-avatar rz-profile-photo')
            with box('rz-col rz-gap-2 rz-grow').style('min-width: 0'):
                text(user.name, 'rz-strong').style('font-size: 17px; letter-spacing: -0.01em')
                if user.headline:
                    text(user.headline, 'rz-note').style('color: var(--rz-text); font-weight: 500')
                if education:
                    top = education[0]
                    text(' · '.join(v for v in (top.title, top.institution) if v), 'rz-note')
            icon_button('edit', 'Edit name and headline', self._open_details).mark('edit-details')
        with box('rz-row rz-row--wrap rz-gap-8').style('padding: 0 20px 16px 20px'):
            PhotoPicker('Change photo' if photo else 'Add photo', self._photo_chosen, variant='tinted',
                        icon_name=None).button.mark('photo-pick')
            if photo:
                button('Remove', self._photo_remove, variant='danger-text', size='sm').mark('photo-remove')
            text('JPG or PNG. Shown on your Home page; never sent to an AI service.', 'rz-caption').style(
                'flex-basis: 100%')
        with box('rz-row rz-gap-16').style('margin: 0 20px; padding: 16px 0; border-top: 1px solid var(--rz-sep)'):
            ring(strength.value, 48, 6, 'rz-ring-fill rz-ring-fill--green')
            with box('rz-col rz-gap-2'):
                text(f'Profile {strength.value}% complete', 'rz-strong').style('font-size: 14px')
                hints = {'skills': 'Add at least 8 skills', 'interests': 'take the Interest Test',
                         'education': 'add your education', 'target': 'choose a target career'}
                missing = [hints[m] for m in strength.missing]
                if missing:
                    sentence = join_names(missing, limit=len(missing))
                    text(sentence[:1].upper() + sentence[1:] + ' to reach 100%.', 'rz-note')
                else:
                    text('Everything the matcher uses is filled in.', 'rz-note')
        key = profiles.target_key(user)
        with box('rz-row rz-row--between').style(
                'margin: 0 20px; padding: 14px 0 16px 0; border-top: 1px solid var(--rz-sep); font-size: 14px'):
            text('Target career', 'rz-muted')
            with box('rz-row rz-gap-10'):
                if key and key in catalog.occupations:
                    text(catalog.occupations[key].title).style('font-weight: 500')
                    link('Change', '/matches')
                else:
                    link('Choose', '/matches')

    def _photo_chosen(self, filename: str, data: bytes) -> None:
        if self.shell.signed_out():
            return
        try:
            vault.add_file(self.user_id, 'photo', filename, data)
        except vault.VaultError as error:
            error_toast(str(error))
            return
        admin.record('documents.upload')
        self.about.refresh()
        self.shell.refresh_account()
        toast('Photo saved')

    def _photo_remove(self) -> None:
        if self.shell.signed_out():
            return
        vault.delete_item_files(self.user_id, 'photo')
        self.about.refresh()
        self.shell.refresh_account()
        toast('Photo removed')

    def _details_dialog(self) -> None:
        with ui.dialog() as self.details, box('rz-sheet'):
            text('Your Details', 'rz-sheet__title', 'h2')
            with box('rz-col rz-gap-6'):
                text('Full name', 'rz-label', 'label').props('for=rz-d-name')
                self.d_name = field().props('for=rz-d-name autocomplete=name').mark('detail-name')
            with box('rz-col rz-gap-6'):
                text('Headline', 'rz-label', 'label').props('for=rz-d-head')
                self.d_head = field(placeholder='Type your headline').props(
                    'for=rz-d-head maxlength=160').mark('detail-headline')
                text('Shown under your name on Home. A few words is best.', 'rz-caption')
                self.d_ideas = box('rz-row rz-row--wrap rz-gap-6')
            self.d_msg = box('rz-col')
            with box('rz-sheet__actions'):
                button('Cancel', self.details.close, variant='secondary')
                button('Save', self._save_details)

    def _open_details(self) -> None:
        user = self.shell.user
        self.d_name.value = user.name
        self.d_head.value = user.headline
        self.d_ideas.clear()
        with self.d_ideas:
            for idea in self._headline_ideas():
                button(idea, lambda _, v=idea: self.d_head.set_value(v), variant='secondary', size='sm').mark(
                    'headline-idea')
        self.d_msg.clear()
        self.details.open()

    def _headline_ideas(self) -> list[str]:
        catalog = get_catalog()
        key = profiles.target_key(self.shell.user)
        ideas = []
        if key and key in catalog.occupations:
            ideas.append(f'Aspiring {catalog.occupations[key].title}')
        education = profiles.list_education(self.user_id)
        if education and education[0].title:
            top = education[0]
            ideas.append(f'{top.title} student' if top.in_progress else f'{top.title} graduate')
        return ideas[:3]

    def _save_details(self) -> None:
        if self.shell.signed_out():
            return
        try:
            profiles.update_details(self.user_id, name=self.d_name.value or '', headline=self.d_head.value or '')
        except profiles.ProfileError as error:
            self.d_msg.clear()
            with self.d_msg:
                alert(str(error))
            return
        self.details.close()
        self.about.refresh()
        self.shell.refresh_account()
        toast('Details saved')

    # Interests

    @ui.refreshable_method
    def interest_card(self) -> None:
        state = interests.get_state(self.user_id)
        with box('rz-row rz-row--between rz-row--baseline'):
            text('Interests', 'rz-h3', 'h2').props('id=h-int')
            link('Retake Test' if state.has_result else 'Take Test', '/interests')
        if not state.has_result or not state.scores:
            text('Take the Interest Test to add what you enjoy to your matches.', 'rz-note', 'p')
            return
        with box('rz-row rz-row--baseline rz-gap-8'):
            text(state.code or '', 'rz-num').style('font-size: 28px; font-weight: 700; letter-spacing: 0.02em')
            text(', '.join(riasec.NAMES[c] for c in state.code or ''), 'rz-note')
        riasec_rows(state.scores, small=True)

    # CV

    def _new_cv_skills(self) -> list[str]:
        upload = resume_service.get_upload(self.user_id)
        if upload is None:
            return []
        owned = {s.key for s in profiles.list_skills(self.user_id) if s.key}
        catalog = get_catalog()
        return [k for k in upload.skills_found if k not in owned and k in catalog.skills]

    @ui.refreshable_method
    def cv_card(self) -> None:
        upload = resume_service.get_upload(self.user_id)
        with box('rz-row rz-row--between rz-row--baseline'):
            text('Your CV', 'rz-h3', 'h2').props('id=h-cv')
            link('Resume Builder', '/resume')
        if upload is None:
            text('Upload your CV and Rukh finds the skills in it for you to add.', 'rz-note', 'p')
            with box('rz-row rz-gap-8'):
                FilePicker('Upload CV', self._cv_uploaded).button.mark('upload-cv')
            text('PDF or Word (.docx), up to 5 MB. Only the text is kept, in Rukh’s database.', 'rz-caption', 'p')
            return
        new = self._new_cv_skills()
        with box('rz-file'):
            with box('rz-file__icon rz-file__icon--doc', 'span'):
                text('PDF' if upload.filename.lower().endswith('.pdf') else 'DOCX')
            with box('rz-col rz-gap-2 rz-grow'):
                text(upload.filename).style('font-size: 14px; font-weight: 500; overflow-wrap: anywhere')
                found = len(upload.skills_found)
                pages = f'{upload.pages} page{"s" if upload.pages != 1 else ""}'
                text(f'{pages} · {found} skill{"s" if found != 1 else ""} found', 'rz-caption')
        with box('rz-row rz-gap-8 rz-row--wrap'):
            if new:
                button(f'Review {len(new)} New Skill{"s" if len(new) != 1 else ""}', self._open_cv_dialog,
                       variant='tinted', size='sm').mark('review-cv')
            else:
                text('Every skill in your CV is in your profile.', 'rz-caption rz-grow')
            FilePicker('Replace…', self._cv_uploaded, icon_name=None)
            text_button('Remove', self._cv_remove).style('font-size: 13px')

    async def _cv_uploaded(self, name: str, data: bytes) -> None:
        try:
            # Reading a PDF takes a moment, so it runs off the event loop and nobody else waits.
            upload = await run.io_bound(resume_service.store_upload, self.user_id, name, data)
        except documents.DocumentError as error:
            error_toast(str(error))
            return
        if upload is None:
            return
        # Tell the student first: refreshing the card removes the upload control that started this.
        if self._new_cv_skills():
            self._open_cv_dialog()
        else:
            toast(f'{upload.filename} uploaded. No new skills found.')
        self.cv_card.refresh()

    def _cv_remove(self) -> None:
        resume_service.remove_upload(self.user_id)
        toast('CV removed')
        self.cv_card.refresh()

    def _cv_dialog(self) -> None:
        with ui.dialog() as self.cv_dialog, box('rz-sheet'):
            text('Skills Found in Your CV', 'rz-sheet__title', 'h2')
            text('These skills from Rukh’s skills list appear in your CV but not in your profile. Choose the ones '
                 'you want to add.', 'rz-note', 'p')
            self.cv_choices()
            with box('rz-sheet__actions'):
                button('Cancel', self.cv_dialog.close, variant='secondary')
                self.cv_add = button('Add Skills', self._cv_add).mark('cv-add')

    def _open_cv_dialog(self) -> None:
        self.cv_selected = set(self._new_cv_skills())
        self.cv_choices.refresh()
        self._cv_button()
        self.cv_dialog.open()

    @ui.refreshable_method
    def cv_choices(self) -> None:
        catalog = get_catalog()
        with box('rz-chips', 'ul').props('aria-label="Skills found"'):
            for key in self._new_cv_skills():
                on = key in self.cv_selected
                with box('', 'li'):
                    chip = text(catalog.skills[key].label, 'rz-toggle', 'button').props(
                        f'type=button aria-pressed={"true" if on else "false"}')
                    chip.on('click', lambda _, k=key: self._cv_toggle(k))
                    with chip:
                        icon('check', 11, 3)

    def _cv_toggle(self, key: str) -> None:
        self.cv_selected ^= {key}
        self.cv_choices.refresh()
        self._cv_button()

    def _cv_button(self) -> None:
        n = len(self.cv_selected)
        self.cv_add.text = f'Add {n} Skill{"s" if n != 1 else ""}' if n else 'Add Skills'
        self.cv_add.set_disabled(n == 0)

    def _cv_add(self) -> None:
        catalog = get_catalog()
        added = 0
        problem = ''
        for key in sorted(self.cv_selected):
            if key not in catalog.skills:
                continue
            try:
                result = profiles.add_skill(self.user_id, catalog.skills[key].label, key=key, source='suggested')
            except profiles.ProfileError as error:
                problem = str(error)
                break
            added += 1 if result.added else 0
        self.cv_dialog.close()
        toast(f'Added {added} skill{"s" if added != 1 else ""} from your CV' + (f'. {problem}' if problem else ''))
        self._after_skill_change()
        self.cv_card.refresh()

    # Skills

    def skills_header(self) -> None:
        with box('rz-row rz-row--between rz-row--wrap rz-gap-16'):
            with box('rz-row rz-row--baseline rz-gap-8'):
                text('Skills', 'rz-h2', 'h2').props('id=h-skills')
                text('Everything you listed, matched to the skills list', 'rz-note')
            self.kinds = Segmented(KINDS, self.kind, self._set_kind, label='Skill type')
            self.kinds.element.style('width: 300px; max-width: 100%')
        self._update_counts()

    def _update_counts(self) -> None:
        skills = profiles.list_skills(self.user_id)
        counts = {'all': len(skills), 'technical': sum(1 for s in skills if s.kind == 'technical'),
                  'soft': sum(1 for s in skills if s.kind == 'soft')}
        for key, label in KINDS:
            self.kinds.set_label(key, f'{label} {counts[key]}')

    def _set_kind(self, kind: str) -> None:
        self.kind = kind
        self.chips.refresh()

    @ui.refreshable_method
    def chips(self) -> None:
        skills = profiles.list_skills(self.user_id)
        shown = [s for s in skills if self.kind == 'all' or s.kind == self.kind]
        with box('rz-chips', 'ul').props('aria-label="Your skills"').style('min-height: 40px'):
            if not shown:
                text('No skills here yet. Add them below.' if not skills else 'No skills of this type yet.',
                     'rz-note', 'li')
            for skill in shown:
                with box('rz-chip' + ('' if skill.matched else ' rz-chip--unmatched'), 'li') as chip:
                    if not skill.matched:
                        chip.props('title="Not in the skills list yet, so it does not change your matches"')
                    text(skill.label)
                    with ui.element('button').classes('rz-chip__x').props(
                            f'type=button aria-label="Remove {attr(skill.label)}"').on(
                            'click', lambda _, s=skill: self._remove(s.id)):
                        icon('close', 10, 3)
        if any(not s.matched for s in skills):
            text('Skills with an outline are kept as you typed them but do not change your matches yet.',
                 'rz-caption', 'p')

    def adder(self) -> None:
        with box('rz-col rz-gap-10').style('padding-top: 16px; border-top: 1px solid var(--rz-sep)'):
            text('Add a Skill', 'rz-label', 'label').props('for=rz-add')
            with box('rz-row rz-gap-8'):
                self.draft = field(placeholder='Type skill', value=self.prefill).classes('rz-grow').mark(
                    'add-skill')
                self.draft.props('for=rz-add autocomplete=off')
                self.add_btn = button('Add', self._submit, disabled=not self.prefill)
            self.draft.on_value_change(self._draft_changed)
            self.draft.on('keydown.enter', self._submit)
            self.suggestions()
            text('Each skill is matched to Rukh’s skills list, so English, Urdu and Roman Urdu all work. '
                 'Close spellings are recognised too.', 'rz-caption', 'p')

    def _draft_changed(self) -> None:
        self.add_btn.set_disabled(not (self.draft.value or '').strip())
        self.suggestions.refresh()

    def _suggested_for_target(self) -> tuple[str, list[tuple[str, str]]]:
        catalog = get_catalog()
        user = self.shell.user
        key = profiles.target_key(user)
        ranking = matching.rank_for_user(self.user_id)
        occupation = catalog.occupations.get(key) if key else None
        result = None
        if occupation is not None:
            found = ranking.find(occupation.key)
            result = found[1] if found else None
        elif ranking.ready and ranking.results:
            result = ranking.results[0]
        if result is None:
            return '', []
        gaps = [(c.requirement.key, c.requirement.label) for c in result.gaps][:3]
        return f'Suggested for {result.occupation.title}', gaps

    @ui.refreshable_method
    def suggestions(self) -> None:
        query = (self.draft.value or '').strip()
        if query:
            matches = profiles.suggest_skills(self.user_id, query)
            title = 'Matching skills' if matches else 'No match in the skills list yet. Add keeps your wording.'
            items = [(m.key, m.label) for m in matches]
        else:
            groups = [self._suggested_for_degree(), self._suggested_for_target()]
            with box('rz-col rz-gap-8'):
                for title, items in groups:
                    if title and items:
                        self._suggestion_row(title, items)
            return
        if title:
            self._suggestion_row(title, items)

    def _suggestion_row(self, title: str, items: list[tuple[str, str]]) -> None:
        with box('rz-row rz-row--wrap rz-gap-8').style('min-height: 30px'):
            text(title, 'rz-note')
            for key, label in items:
                chip = text(label, 'rz-chip-add', 'button')
                chip.props(f'type=button aria-label="Add {attr(label)} to your skills"')
                chip.on('click', lambda _, k=key, lb=label: self._add(lb, k))
                with chip:
                    icon('plus', 11, 3)

    def _suggested_for_degree(self) -> tuple[str, list[tuple[str, str]]]:
        """Course-outline skills for the student's highest degree that they have not added yet."""
        entries = profiles.list_education(self.user_id)
        if not entries:
            return '', []
        top = entries[0]
        key = top.discipline or disciplines.guess(top.title) or ''
        catalog = get_catalog()
        owned = {s.key for s in profiles.list_skills(self.user_id) if s.key}
        keys = [k for k in disciplines.suggested_skills(key, set(catalog.skills)) if k not in owned][:6]
        return f'For {top.title}', [(k, catalog.skills[k].label) for k in keys]

    def _submit(self) -> None:
        query = (self.draft.value or '').strip()
        if not query:
            return
        # Only a confident match is added as a listed skill. Anything else is kept as typed; the suggestions below
        # the box let the person choose a listed skill themselves.
        found = get_catalog().index.resolve(query)
        self._add(query, found.key if found else None)

    def _add(self, label: str, key: str | None) -> None:
        try:
            result = profiles.add_skill(self.user_id, label, key=key, source='suggested' if key else 'typed')
        except profiles.ProfileError as error:
            toast(str(error))
            return
        toast(result.message)
        self.draft.value = ''
        self._after_skill_change()

    def _remove(self, user_skill_id: int) -> None:
        label = profiles.remove_skill(self.user_id, user_skill_id)
        if label:
            toast(f'Removed {label}')
        self._after_skill_change()

    def _after_skill_change(self) -> None:
        self._update_counts()
        self.chips.refresh()
        self.suggestions.refresh()
        self.about.refresh()

    # Education

    @ui.refreshable_method
    def education(self) -> None:
        entries = profiles.list_education(self.user_id)
        with box('rz-row rz-row--between rz-row--baseline').style('padding-bottom: 6px'):
            with box('rz-row rz-row--baseline rz-gap-8'):
                text('Education', 'rz-h2', 'h2').props('id=h-edu')
                text('Used for Education fit', 'rz-note')
            text_button('Add Education', lambda: self._open_education(None)).style('font-size: 14px')
        if not entries:
            text('Add your highest qualification, including one you are still studying for.', 'rz-note', 'p').style(
                'padding: 8px 0 16px 0')
            return
        with box('rz-col', 'ul'):
            for entry in entries:
                with box('rz-edu', 'li'):
                    with box('rz-item__box rz-box--blue', 'span').style('width: 36px; height: 36px'):
                        icon('education', 18, 1.8)
                    with box('rz-col rz-gap-2 rz-grow', 'span'):
                        text(entry.title).style('font-size: 14px; font-weight: 500')
                        place = ' · '.join(p for p in (entry.institution, entry.level_label) if p)
                        text(place, 'rz-note')
                    text(entry.when, 'rz-note').style('white-space: nowrap')
                    icon_button('edit', f'Edit {entry.title}', lambda _, e=entry: self._open_education(e))
                    icon_button('trash', f'Remove {entry.title}', lambda _, e=entry: self._delete_education(e.id))

    def _education_dialog(self) -> None:
        self.editing: int | None = None
        with ui.dialog() as self.edu_dialog, box('rz-sheet'):
            self.e_title_head = text('Add Education', 'rz-sheet__title', 'h2')
            with box('rz-col rz-gap-6'):
                text('Degree name', 'rz-label', 'label').props('for=rz-e-title')
                self.e_title = field(placeholder='Type your degree name').props(
                    'for=rz-e-title maxlength=160').mark('edu-title')
            with box('rz-col rz-gap-6'):
                text('University', 'rz-label', 'label').props('for=rz-e-inst')
                self.e_inst = field(placeholder='Type your university name').props(
                    'for=rz-e-inst maxlength=160').mark('edu-institution')
            with box('rz-row rz-gap-12 rz-row--wrap'):
                with box('rz-col rz-gap-6 rz-grow').style('min-width: 220px'):
                    text('Degree level', 'rz-label')
                    self.e_level = ui.select(_degree_options(), value='bachelor').props(
                        'borderless dense hide-bottom-space options-dense aria-label="Degree level"').classes(
                        'rz-field rz-field--select').mark('edu-level')
                with box('rz-col rz-gap-6 rz-grow').style('min-width: 220px'):
                    text('Field of study', 'rz-label')
                    self.e_field = ui.select(disciplines.options(), value=None, with_input=True).props(
                        'borderless dense hide-bottom-space options-dense input-debounce=0 behavior=menu '
                        'placeholder="Choose or type your field" aria-label="Field of study"').classes(
                        'rz-field rz-field--select').mark('edu-field')
            with box('rz-row rz-gap-12'):
                with box('rz-col rz-gap-6 rz-grow'):
                    text('Start year', 'rz-label', 'label').props('for=rz-e-start')
                    self.e_start = field(placeholder='Year').props('for=rz-e-start inputmode=numeric maxlength=4').mark(
                        'edu-start')
                with box('rz-col rz-gap-6 rz-grow'):
                    text('Finish year', 'rz-label', 'label').props('for=rz-e-end')
                    self.e_end = field(placeholder='Year').props('for=rz-e-end inputmode=numeric maxlength=4').mark(
                        'edu-end')
            with box('rz-row rz-row--between'):
                text('Still studying', '', 'span').props('id=rz-e-prog').style('font-size: 14px')
                self.e_progress = Switch(False, self._progress_changed, labelledby='rz-e-prog')
            self.e_msg = box('rz-col')
            with box('rz-sheet__actions'):
                button('Cancel', self.edu_dialog.close, variant='secondary')
                button('Save', self._save_education).mark('edu-save')

    def _progress_changed(self, value: bool) -> None:
        if value:
            self.e_end.value = ''
            self.e_end.props('disable')
        else:
            self.e_end.props(remove='disable')

    def _open_education(self, entry: profiles.EducationView | None) -> None:
        self.editing = entry.id if entry else None
        self.e_title_head.text = 'Edit Education' if entry else 'Add Education'
        self.e_title.value = entry.title if entry else ''
        self.e_inst.value = entry.institution if entry else ''
        options = _degree_options(entry.level if entry and not entry.degree else None)
        self.e_level.set_options(options)
        if entry is None:
            self.e_level.value = 'bachelor'
        elif entry.degree in DEGREES:
            self.e_level.value = entry.degree
        else:
            self.e_level.value = degree_for_level(entry.level) or f'level-{entry.level}'
        self.e_field.value = (entry.discipline or disciplines.guess(entry.title) or disciplines.for_field(entry.field)
                              if entry else None)
        self.e_start.value = str(entry.start_year) if entry and entry.start_year else ''
        self.e_end.value = str(entry.end_year) if entry and entry.end_year else ''
        self.e_progress.set_value(bool(entry and entry.in_progress))
        self._progress_changed(self.e_progress.value)
        self.e_msg.clear()
        self.edu_dialog.open()

    @staticmethod
    def _year(value: str | None) -> int | None:
        value = (value or '').strip()
        if not value:
            return None
        if not value.isdigit():
            raise profiles.ProfileError('Years must be numbers, for example 2024.')
        return int(value)

    def _save_education(self) -> None:
        try:
            choice = str(self.e_level.value or '')
            programme = disciplines.get(str(self.e_field.value or ''))
            if programme is None:
                raise profiles.ProfileError('Choose your field of study.')
            degree = choice if choice in DEGREES else ''
            level = DEGREES[choice][0] if degree else int(choice.removeprefix('level-') or 4)
            profiles.save_education(
                self.user_id, title=self.e_title.value or '', institution=self.e_inst.value or '',
                level=level, field=programme.field, degree=degree, discipline=programme.key,
                start_year=self._year(self.e_start.value), end_year=self._year(self.e_end.value),
                in_progress=self.e_progress.value, education_id=self.editing)
        except profiles.ProfileError as error:
            self.e_msg.clear()
            with self.e_msg:
                alert(str(error))
            return
        scholarships.follow_education(self.user_id)
        self.edu_dialog.close()
        toast('Education saved')
        self.education.refresh()
        self.about.refresh()

    def _delete_education(self, education_id: int) -> None:
        if profiles.delete_education(self.user_id, education_id):
            scholarships.follow_education(self.user_id)
            toast('Education removed')
        self.education.refresh()
        self.about.refresh()


def _degree_options(legacy_level: int | None = None) -> dict[str, str]:
    """Associate Degree, Bachelor's Degree, MS, MPhil and PhD. An older entry at a school level keeps its level as
    one more choice, so editing it does not silently change it."""
    options = {key: name for key, (_, name) in DEGREES.items()}
    if legacy_level is not None and not degree_for_level(legacy_level):
        options[f'level-{legacy_level}'] = LEVEL_NAMES.get(legacy_level, 'Other')
    return options


def page(shell: AppShell, skill: str = '') -> None:
    ProfilePage(shell, skill).build()
