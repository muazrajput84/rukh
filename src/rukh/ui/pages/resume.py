"""Resume: an ATS-friendly resume pre-filled from the profile, edited by section, with a live preview."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from nicegui import ui

from rukh.domain.text import clean_label, normalise
from rukh.services import admin, linkedin
from rukh.services import resume as service
from rukh.services.catalog import get_catalog
from rukh.services.documents import Block
from rukh.ui.components import (
    Segmented,
    alert,
    area,
    box,
    button,
    field,
    gap_text,
    icon,
    icon_button,
    link_button,
    ring,
    select,
    text,
    text_button,
    toast,
    when_label,
)
from rukh.ui.safety import attr

if TYPE_CHECKING:
    from rukh.ui.shell import AppShell

NOTES = {
    'contact': 'How employers reach you. Keep it to one line on the page.',
    'summary': 'Two or three sentences on who you are and the role you want.',
    'experience': 'Jobs, internships and volunteering. Start each bullet with an action verb.',
    'projects': 'University and personal projects. Say what you built and what changed.',
    'education': 'Your degrees and certificates, newest first.',
    'skills': 'Tools and skills a recruiter can search for.',
}
ITEM_FIELDS = {
    'experience': (('role', 'Role', 'Type the role'), ('org', 'Organisation', 'Type the company and city'),
                   ('start', 'Start', 'Jun 2025'), ('end', 'End', 'Aug 2025 or Present')),
    'projects': (('name', 'Project name', 'Type the project name'),
                 ('tech', 'Tools used', 'Type the tools')),
    'education': (('title', 'Degree name', 'Type your degree name'),
                  ('institution', 'University', 'Type the university and city'), ('start', 'Start', '2022'),
                  ('end', 'End', '2026 or Present')),
}
ITEM_NAMES = {'experience': 'Experience', 'projects': 'Project', 'education': 'Education'}
TABS = (('editor', 'Editor'), ('templates', 'Templates'), ('linkedin', 'LinkedIn'))


def paper(blocks: list[Block], template: str) -> None:
    """The resume drawn as a page, close to the exported PDF."""
    with box(f'rz-paper rz-paper--{template}', 'article').props('aria-label="Resume preview"'):
        bullets: ui.element | None = None
        for block in blocks:
            if block.kind != 'bullet':
                bullets = None
            if block.kind == 'title':
                text(block.text, 'rz-paper__name', 'h3')
            elif block.kind == 'subtitle':
                text(block.text, 'rz-paper__contact', 'p')
            elif block.kind == 'heading':
                text(block.text, 'rz-paper__heading', 'h4')
            elif block.kind == 'row':
                with box('rz-paper__row'):
                    text(block.text, 'rz-paper__strong')
                    text(block.right, 'rz-paper__when')
            elif block.kind == 'small':
                text(block.text, 'rz-paper__small', 'p')
            elif block.kind == 'bullet':
                if bullets is None:
                    bullets = box('rz-paper__list', 'ul')
                with bullets:
                    gap_text(block.text, '', 'li')
            elif block.kind == 'space':
                box('rz-paper__space')
            else:
                gap_text(block.text, 'rz-paper__para', 'p')


class ResumePage:
    def __init__(self, shell: AppShell, section: str = '', add: str = '', tab: str = '') -> None:
        self.shell = shell
        self.user_id = shell.user_id
        self.data, self.template, self.saved = service.get(self.user_id)
        self.section = section if section in service.SECTIONS else 'contact'
        self.tab = tab if tab in dict(TABS) else 'editor'
        if section or add:
            self.tab = 'editor'
        have = {normalise(s) for s in self.data['skills']}
        wanted = (clean_label(x, 60) for x in add.split(','))
        self.add_keywords = [k for k in wanted if k and normalise(k) not in have][:8]
        if self.add_keywords and not section:
            self.section = 'skills'
        self.suggestion: str | None = None
        self.improved: dict[tuple[str, int, int], str] = {}

    def build(self) -> None:
        ui.page_title('Resume · Rukh')
        with box('rz-page'):
            with box('rz-head rz-in', 'header'):
                with box('rz-head__text'):
                    text('Resume', 'rz-title', 'h1')
                    text('Build your resume, then check that your LinkedIn profile tells the same story.',
                         'rz-subtitle', 'p')
                tabs = Segmented(TABS, self.tab, self._set_tab, label='Resume tools', cls='rz-rt-tabs')
                for (key, _), option in zip(TABS, tabs.element.default_slot.children, strict=True):
                    option.mark(f'tab-{key}')
            self.body()

    def _set_tab(self, key: str) -> None:
        self.tab = key
        ui.navigate.history.replace('/resume' if key == 'editor' else f'/resume?tab={key}')
        self.body.refresh()

    @ui.refreshable_method
    def body(self) -> None:
        if self.tab == 'linkedin':
            LinkedInPanel(self.shell).build()
            return
        with box('rz-rt-bar rz-in'):
            text('Changes save automatically. Export when you are ready to apply.', 'rz-caption')
            with box('rz-row rz-row--wrap rz-gap-8'):
                link_button('Check with ATS', '/ats', variant='tinted', size='sm')
                button('Export DOCX', lambda: self._export('docx'), variant='secondary', size='sm').mark(
                    'export-docx')
                button('Export PDF', lambda: self._export('pdf'), size='sm').mark('export-pdf')
        if self.tab == 'templates':
            self.gallery()
            return
        self.banner()
        with box('rz-resume-grid rz-in rz-d1'):
            with box('rz-card rz-resume-nav', 'nav').props('aria-label="Resume sections"'):
                self.nav()
            with box('rz-card rz-card--pad rz-resume-editor', 'section').props('aria-labelledby=rz-sec-title'):
                self.editor()
            with box('rz-col rz-gap-8 rz-resume-preview'):
                self.preview()

    # Saving

    def _changed(self, *, editor: bool = False) -> None:
        service.save(self.user_id, self.data, self.template)
        self.saved = True
        self.nav.refresh()
        self.preview.refresh()
        if editor:
            self.editor.refresh()

    # Keyword banner

    @ui.refreshable_method
    def banner(self) -> None:
        if not self.add_keywords:
            return
        with box('rz-alert rz-alert--info rz-in').style('align-items: center; flex-wrap: wrap; gap: 8px 12px'):
            icon('info', 15, 2.2)
            text('Keywords from your ATS check. Add only the ones you can back up:')
            for keyword in self.add_keywords:
                chip = text(keyword, 'rz-chip-add', 'button').props(
                    f'type=button aria-label="Add {attr(keyword)} to Skills"')
                chip.on('click', lambda _, k=keyword: self._add_keyword(k))
                with chip:
                    icon('plus', 11, 3)
            icon_button('close', 'Hide keywords', self._hide_banner, cls='rz-push')

    def _add_keyword(self, keyword: str) -> None:
        if normalise(keyword) not in {normalise(s) for s in self.data['skills']}:
            self.data['skills'].append(keyword)
        self.add_keywords = [k for k in self.add_keywords if k != keyword]
        toast(f'Added {keyword} to Skills')
        self.banner.refresh()
        self._changed(editor=self.section == 'skills')

    def _hide_banner(self) -> None:
        self.add_keywords = []
        self.banner.refresh()

    # Navigation

    @ui.refreshable_method
    def nav(self) -> None:
        status = service.section_status(self.data)
        with box('rz-col rz-gap-2', 'ul'):
            for key in service.SECTIONS:
                on = key == self.section
                with box('', 'li'):
                    item = text(service.SECTION_TITLES[key], 'rz-resume-nav__item', 'button').props(
                        f'type=button aria-current={"true" if on else "false"}').mark(f'section-{key}')
                    item.on('click', lambda _, k=key: self.show(k))
                    with item:
                        done = status[key]
                        box('rz-dot' + (' rz-dot--ok' if done else ' rz-dot--todo'), 'span')
                        text(', complete' if done else ', needs more detail', 'rz-sr')

    def show(self, key: str) -> None:
        self.section = key
        ui.navigate.history.replace(f'/resume?section={key}')
        self.nav.refresh()
        self.editor.refresh()

    # Templates

    @ui.refreshable_method
    def gallery(self) -> None:
        data = service.sanitise(self.data)
        with box('rz-rt-gallery rz-in rz-d1', 'ul').props('aria-label="Resume templates"'):
            for key, (label, note) in service.TEMPLATES.items():
                on = key == self.template
                with box('rz-card rz-rt-card' + (' is-on' if on else ''), 'li'):
                    frame = box('rz-rt-thumb').props(f'aria-label="{attr(label)} template preview" role=img')
                    frame.on('click', lambda _, k=key: self._set_template(k))
                    with frame:
                        paper(service.blocks(data, key), key)
                    with box('rz-rt-card__foot'):
                        with box('rz-col rz-gap-2 rz-grow'):
                            text(label, 'rz-strong').style('font-size: 14px')
                            text(note, 'rz-caption')
                        if on:
                            with text('In use', 'rz-pill rz-pill--blue'):
                                icon('check', 11, 3)
                        else:
                            button(f'Use {label}', lambda _, k=key: self._set_template(k), variant='secondary',
                                   size='sm').mark(f'template-{key}')
        pages = service.pages(data, self.template)
        text(f'All three use one column and standard headings, so tracking systems read them the same way. Your '
             f'content stays the same when you switch. With the {service.TEMPLATES[self.template][0]} template your '
             f'resume is {pages} page{"s" if pages != 1 else ""} long.', 'rz-caption rz-in rz-d2', 'p')

    def _set_template(self, key: str) -> None:
        if key not in service.TEMPLATES or key == self.template:
            return
        self.template = key
        service.save(self.user_id, self.data, self.template)
        self.saved = True
        toast(f'{service.TEMPLATES[key][0]} template in use')
        self.gallery.refresh()

    # Editor

    @ui.refreshable_method
    def editor(self) -> None:
        with box('rz-col rz-gap-16 rz-swap'):
            with box('rz-col rz-gap-2'):
                text(service.SECTION_TITLES[self.section], 'rz-h2', 'h2').props('id=rz-sec-title')
                text(NOTES[self.section], 'rz-note', 'p')
            {'contact': self._contact, 'summary': self._summary, 'experience': lambda: self._items('experience'),
             'projects': lambda: self._items('projects'), 'education': lambda: self._items('education'),
             'skills': self._skills}[self.section]()

    def _input(self, label: str, value: str, on_change: Callable[[str], None], placeholder: str = '',
               mark: str = '') -> None:
        field_id = f'rz-res-{mark or label.lower().replace(" ", "-")}-{id(on_change) % 100000}'
        with box('rz-col rz-gap-6'):
            text(label, 'rz-label', 'label').props(f'for={field_id}')
            element = field(value=value, placeholder=placeholder).props(f'debounce=400 for={field_id}')
            element.on_value_change(lambda e: on_change(e.value or ''))
            if mark:
                element.mark(mark)

    def _contact(self) -> None:
        contact = self.data['contact']

        def setter(key: str) -> Callable[[str], None]:
            def apply(value: str) -> None:
                contact[key] = value
                self._changed()
            return apply

        with box('rz-form-grid'):
            self._input('Full name', contact['name'], setter('name'), 'Type your full name', 'resume-name')
            self._input('City', contact['city'], setter('city'), 'Type your city')
            self._input('Email', contact['email'], setter('email'), 'name@example.com')
            self._input('Phone', contact['phone'], setter('phone'), '0300 1234567')
        self._input('Links', contact['links'], setter('links'), 'Type your LinkedIn or GitHub address')
        text('Leave out your CNIC number, date of birth, photo and marital status. Pakistani employers do not need '
             'them on a resume, and tracking systems may not read photos.', 'rz-caption', 'p')

    def _summary(self) -> None:
        box_area = area(value=self.data['summary'], placeholder='Type two or three sentences about you').props(
            'debounce=400 maxlength=900').mark('resume-summary')
        box_area.on_value_change(lambda e: self._set_summary(e.value or ''))
        words = len(self.data['summary'].split())
        text(f'{words} words. Aim for 40 to 80.', 'rz-caption')
        suggestion = self.suggestion
        if suggestion is None:
            suggestion = service.suggest_summary(self.user_id, self.data)
        if self.suggestion != '' and normalise(suggestion) != normalise(self.data['summary']):
            with box('rz-suggest'):
                text('Suggested by Rukh', 'rz-suggest__label')
                gap_text(suggestion, 'rz-suggest__text')
                text('Built only from facts in your profile. Replace anything in brackets with a real figure.',
                     'rz-caption', 'p')
                with box('rz-row rz-gap-8'):
                    button('Use This', lambda: self._use_summary(suggestion), size='sm').mark('use-summary')
                    button('Keep Mine', self._keep_summary, variant='surface', size='sm')

    def _set_summary(self, value: str) -> None:
        self.data['summary'] = value
        self._changed()

    def _use_summary(self, value: str) -> None:
        self.data['summary'] = value
        self.suggestion = ''
        toast('Summary updated. Fill in anything in brackets.')
        self._changed(editor=True)

    def _keep_summary(self) -> None:
        self.suggestion = ''
        self.editor.refresh()

    def _items(self, kind: str) -> None:
        items: list[dict[str, Any]] = self.data[kind]
        if not items:
            text(f'No {ITEM_NAMES[kind].lower()} yet.', 'rz-note', 'p')
        for index, item in enumerate(items):
            with box('rz-entry'):
                with box('rz-row rz-row--between'):
                    heading = item.get('role') or item.get('name') or item.get('title') or f'New {ITEM_NAMES[kind]}'
                    text(heading, 'rz-strong').style('font-size: 14px')
                    icon_button('trash', f'Remove {heading}', lambda _, i=index: self._remove_item(kind, i))
                with box('rz-form-grid'):
                    for key, label, placeholder in ITEM_FIELDS[kind]:
                        self._input(label, item.get(key, ''), self._field_setter(kind, index, key), placeholder,
                                    f'{kind}-{index}-{key}')
                if kind != 'education':
                    self._bullets(kind, index, item)
        with box('rz-row rz-gap-10 rz-row--wrap'):
            if len(items) < service.MAX_ITEMS:
                button(f'Add {ITEM_NAMES[kind]}', lambda: self._add_item(kind), variant='secondary', size='sm',
                       icon_name='plus')
            if kind == 'education':
                text_button('Refill from Profile', self._refill_education).style('font-size: 13px')
        if kind != 'education':
            with_numbers, total = service.bullets_with_numbers(self.data)
            if total:
                text(f'{with_numbers} of {total} bullets in your resume include a number. Real results are easier for '
                     'recruiters to judge.', 'rz-caption', 'p')

    def _bullets(self, kind: str, index: int, item: dict[str, Any]) -> None:
        text('Bullet points', 'rz-label')
        bullets: list[str] = item.setdefault('bullets', [])
        for b_index, bullet in enumerate(bullets):
            with box('rz-bullet-edit'):
                with box('rz-row rz-gap-6').style('align-items: flex-start'):
                    entry = area(value=bullet, placeholder='Type what you did and what changed').props(
                        'debounce=400 maxlength=300').classes('rz-grow rz-area--short').mark(
                        f'{kind}-{index}-bullet-{b_index}')
                    entry.on_value_change(lambda e, i=index, b=b_index: self._set_bullet(kind, i, b, e.value or ''))
                    button('Improve', lambda _, i=index, b=b_index: self._improve(kind, i, b), variant='surface',
                           size='sm', cls='rz-bullet-edit__btn')
                    icon_button('close', 'Remove bullet', lambda _, i=index, b=b_index: self._remove_bullet(kind, i, b))
                better = self.improved.get((kind, index, b_index))
                if better is not None:
                    with box('rz-suggest rz-suggest--small'):
                        text('Suggested by Rukh', 'rz-suggest__label')
                        gap_text(better, 'rz-suggest__text')
                        text('Fill the brackets with your real numbers. Rukh never invents results for you.',
                             'rz-caption', 'p')
                        with box('rz-row rz-gap-8'):
                            button('Use and Edit',
                                   lambda _, i=index, b=b_index, v=better: self._use_bullet(kind, i, b, v), size='sm')
                            button('Dismiss', lambda _, i=index, b=b_index: self._dismiss(kind, i, b),
                                   variant='surface', size='sm')
        if len(bullets) < service.MAX_BULLETS:
            text_button('Add Bullet', lambda: self._add_bullet(kind, index)).style('font-size: 13px; align-self: '
                                                                                  'flex-start')

    def _field_setter(self, kind: str, index: int, key: str) -> Callable[[str], None]:
        return lambda value: self._set_field(kind, index, key, value)

    def _set_field(self, kind: str, index: int, key: str, value: str) -> None:
        self.data[kind][index][key] = value
        self._changed()

    def _set_bullet(self, kind: str, index: int, b_index: int, value: str) -> None:
        self.data[kind][index]['bullets'][b_index] = value
        self._changed()

    def _add_item(self, kind: str) -> None:
        blank: dict[str, Any] = {k: '' for k, _, _ in ITEM_FIELDS[kind]}
        if kind != 'education':
            blank['bullets'] = ['']
        self.data[kind].append(blank)
        self.editor.refresh()

    def _remove_item(self, kind: str, index: int) -> None:
        del self.data[kind][index]
        self.improved.clear()
        toast(f'{ITEM_NAMES[kind]} removed')
        self._changed(editor=True)

    def _add_bullet(self, kind: str, index: int) -> None:
        self.data[kind][index].setdefault('bullets', []).append('')
        self.editor.refresh()

    def _remove_bullet(self, kind: str, index: int, b_index: int) -> None:
        del self.data[kind][index]['bullets'][b_index]
        self.improved.clear()
        self._changed(editor=True)

    def _improve(self, kind: str, index: int, b_index: int) -> None:
        current = self.data[kind][index]['bullets'][b_index]
        if not current.strip():
            toast('Write the bullet first, then Rukh can suggest a stronger version')
            return
        self.improved[(kind, index, b_index)] = service.improve_bullet(current)
        self.editor.refresh()

    def _use_bullet(self, kind: str, index: int, b_index: int, value: str) -> None:
        self.data[kind][index]['bullets'][b_index] = value
        self.improved.pop((kind, index, b_index), None)
        self._changed(editor=True)

    def _dismiss(self, kind: str, index: int, b_index: int) -> None:
        self.improved.pop((kind, index, b_index), None)
        self.editor.refresh()

    def _refill_education(self) -> None:
        self.data['education'] = service.from_profile(self.user_id)['education']
        toast('Education refilled from your profile')
        self._changed(editor=True)

    def _skills(self) -> None:
        skills: list[str] = self.data['skills']
        with box('rz-chips', 'ul').props('aria-label="Skills on your resume"'):
            if not skills:
                text('No skills yet.', 'rz-note', 'li')
            for index, skill in enumerate(skills):
                with box('rz-chip', 'li'):
                    text(skill)
                    with ui.element('button').classes('rz-chip__x').props(
                            f'type=button aria-label="Remove {attr(skill)}"').on(
                            'click', lambda _, i=index: self._drop(i)):
                        icon('close', 10, 3)
        with box('rz-row rz-gap-8'):
            self.new_skill = field(placeholder='Type skill').classes('rz-grow').props('maxlength=60').mark(
                'resume-skill')
            self.new_skill.on('keydown.enter', self._add_skill)
            button('Add', self._add_skill, variant='secondary')
        text_button('Refill from Profile', self._refill_skills).style('font-size: 13px; align-self: flex-start')
        with box('rz-col rz-gap-6').style('padding-top: 12px; border-top: 1px solid var(--rz-sep)'):
            text('Certifications', 'rz-label', 'label')
            certs = area(value='\n'.join(self.data['certifications']),
                         placeholder='Type one certificate on each line')
            certs.props('debounce=500')
            certs.on_value_change(lambda e: self._set_certs(e.value or ''))

    def _drop(self, index: int) -> None:
        del self.data['skills'][index]
        self._changed(editor=True)

    def _add_skill(self) -> None:
        value = clean_label(self.new_skill.value or '', 60)
        if not value:
            return
        if normalise(value) in {normalise(s) for s in self.data['skills']}:
            toast(f'{value} is already on your resume')
            return
        self.data['skills'].append(value)
        self._changed(editor=True)

    def _refill_skills(self) -> None:
        self.data['skills'] = service.from_profile(self.user_id)['skills']
        toast('Skills refilled from your profile')
        self._changed(editor=True)

    def _set_certs(self, value: str) -> None:
        self.data['certifications'] = [line.strip() for line in value.splitlines() if line.strip()]
        self._changed()

    # Preview and export

    @ui.refreshable_method
    def preview(self) -> None:
        data = service.sanitise(self.data)
        paper(service.blocks(data, self.template), self.template)
        pages = service.pages(data, self.template)
        state = 'Saved' if self.saved else 'Pre-filled from your profile, not saved yet'
        caption = (f'{pages} page{"s" if pages != 1 else ""} · {service.TEMPLATES[self.template][0]} template · '
                   f'{state}')
        text(caption, 'rz-caption', 'p').style('text-align: center')
        if pages > 1:
            text('Most graduate resumes fit on one page. Try the Compact template or shorter bullets.', 'rz-caption',
                 'p').style('text-align: center; color: var(--rz-orange-text)')

    def _export(self, kind: str) -> None:
        service.save(self.user_id, self.data, self.template)
        self.saved = True
        content, name = service.export(self.user_id, kind)
        media = 'application/pdf' if kind == 'pdf' else \
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        ui.download.content(content, name, media)
        toast(f'Your resume is downloading as {name}')
        self.preview.refresh()


# LinkedIn tab

GLYPHS = {'ok': 'M5 12.5 10 17.5 19 7', 'warn': 'M12 6.5v7M12 17.5v.5', 'info': 'M12 11v6M12 7v.5'}
TICKS = {'ok': ('ok', 'Passed'), 'note': ('info', 'Passed with a note'), 'info': ('info', 'Small fix'),
         'warn': ('warn', 'Fix first')}


def tick(tone: str) -> None:
    """A filled circle with a tick, an 'i' or an '!', as in the ATS Check."""
    kind, label = TICKS.get(tone, TICKS['info'])
    svg = (f'<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.2" '
           f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">'
           f'<path d="{GLYPHS[kind]}"></path></svg>')
    with box(f'rz-li-tick rz-li-tick--{kind}', 'span'):
        ui.html(svg, sanitize=False, tag='span').classes('rz-ico')
        text(f'{label}: ', 'rz-sr')


class LinkedInPanel:
    """Paste profile text, check it against five rules for one career, and see the keywords for that career."""

    def __init__(self, shell: AppShell) -> None:
        self.user_id = shell.user_id
        self.check = linkedin.latest(self.user_id)
        catalog = get_catalog()
        self.careers = {o.key: o.title for o in sorted(catalog.occupation_list(), key=lambda o: o.title.lower())}
        saved = self.check.occupation_key if self.check else None
        default = saved if saved in self.careers else linkedin.default_career(self.user_id)
        self.career: str | None = default if default in self.careers else None
        self.fields = dict(self.check.fields) if self.check else {k: '' for k in linkedin.FIELDS}

    def build(self) -> None:
        with box('rz-split rz-split--even rz-split--top rz-li rz-in rz-d1'):
            with box('rz-card rz-card--lg rz-li-form', 'section').props('aria-labelledby=rz-li-paste'):
                self.form()
            with box('rz-col rz-gap-16 rz-li-side'):
                self.result()
        text('Rukh is not affiliated with LinkedIn. Rukh never logs in to LinkedIn or posts for you; you copy the '
             'changes yourself.', 'rz-caption rz-in rz-d2', 'p')

    def _label(self, label: str, key: str) -> None:
        text(label, 'rz-label', 'label').props(f'for=rz-li-{key}')

    def form(self) -> None:
        with box('rz-col rz-gap-2'):
            text('Paste your profile text', 'rz-h2', 'h2').props('id=rz-li-paste')
            text('Copy each section from your LinkedIn profile and paste it here. Rukh never logs in to LinkedIn or '
                 'reads your profile page.', 'rz-caption', 'p')
        with box('rz-col rz-gap-6'):
            self._label('Headline', 'headline')
            self.headline = field(value=self.fields['headline'], placeholder='Paste your headline').props(
                f'for=rz-li-headline maxlength={linkedin.FIELD_LIMITS["headline"]}').mark('li-headline')
        with box('rz-col rz-gap-6'):
            self._label('About', 'about')
            self.about = area(value=self.fields['about'], placeholder='Paste your About section').classes(
                'rz-li-area--about').props(f'for=rz-li-about maxlength={linkedin.FIELD_LIMITS["about"]}').mark(
                'li-about')
            self.words = text(self._words(self.fields['about']), 'rz-caption')
            self.about.on_value_change(lambda e: self.words.set_text(self._words(e.value or '')))
        with box('rz-col rz-gap-6'):
            self._label('Experience', 'experience')
            self.experience = area(value=self.fields['experience'],
                                   placeholder='Paste your Experience section').props(
                f'for=rz-li-experience maxlength={linkedin.FIELD_LIMITS["experience"]}').mark('li-experience')
        with box('rz-col rz-gap-6'):
            self._label('Skills', 'skills')
            self.skills = area(value=self.fields['skills'], placeholder='Paste your Skills section').classes(
                'rz-area--short').props(f'for=rz-li-skills maxlength={linkedin.FIELD_LIMITS["skills"]}').mark(
                'li-skills')
        with box('rz-col rz-gap-6'):
            text('Role you want', 'rz-label')
            self.role = select(self.careers, self.career, label='Role you want').props(
                'use-input input-debounce=0 fill-input hide-selected').mark('li-career')
        self.message = box('rz-col')
        with box('rz-row rz-row--between rz-row--wrap rz-gap-10'):
            text('Five rules, 20 points each. Practice feedback that can be wrong.', 'rz-caption')
            button('Check Profile', self.run).mark('li-check')

    @staticmethod
    def _words(value: str) -> str:
        count = linkedin.word_count(value)
        return f'{count} word{"s" if count != 1 else ""}'

    def run(self) -> None:
        self.message.clear()
        try:
            self.check = linkedin.check(self.user_id, headline=self.headline.value or '', about=self.about.value or '',
                                        experience=self.experience.value or '', skills=self.skills.value or '',
                                        occupation_key=str(self.role.value or ''))
        except linkedin.LinkedInError as error:
            with self.message:
                alert(str(error))
            return
        admin.record('linkedin.checked')
        self.result.refresh()
        toast(f'Profile check: {self.check.score} of 100')

    def _use_headline(self, value: str) -> None:
        self.headline.value = value
        toast('Suggested headline added. Check again, then copy it to LinkedIn yourself.')

    @staticmethod
    def _copy(value: str) -> None:
        ui.clipboard.write(value)
        toast('Copied')

    @ui.refreshable_method
    def result(self) -> None:
        check = self.check
        if check is None:
            with box('rz-card rz-card--lg rz-li-empty'), box('rz-empty'):
                with box('rz-empty__icon'):
                    icon('profile', 26, 1.8)
                text('Your result appears here', 'rz-h2', 'h2')
                text('Paste your headline, About and Experience, choose the role you want and select Check '
                     'profile. Rukh checks five things recruiters notice and lists the keywords for the role.',
                     'rz-note', 'p').style('max-width: 420px')
            return
        with box('rz-card rz-li-score rz-swap', 'section').props('aria-label="Profile check score"'):
            with box('rz-li-ring'):
                ring(check.score, 84, 9)
                text(str(check.score), 'rz-num rz-li-ring__num').mark('li-score')
            with box('rz-col rz-gap-4'):
                text(f'Profile check: {check.score} of 100', 'rz-h3', 'h2')
                text(check.summary, 'rz-note', 'p')
                when = when_label(check.checked_at)
                when = when.lower() if when in ('Today', 'Yesterday') else f'on {when}'
                text(f'{check.passed} of {check.total} rules passed · Checked {when} for {check.career}', 'rz-caption',
                     'p')
        with box('rz-card rz-card--pad rz-li-found rz-swap', 'section').props('aria-labelledby=rz-li-found'):
            text('What we found', 'rz-h2', 'h2').props('id=rz-li-found')
            with box('rz-col', 'ul'):
                for rule in check.rules:
                    with box('rz-li-rule', 'li'):
                        tick(rule.tone)
                        with box('rz-col rz-gap-2 rz-grow'):
                            with box('rz-li-rule__head'):
                                text(rule.title, 'rz-li-rule__title', 'h3')
                                text(f'{rule.points} of {linkedin.POINTS}', 'rz-caption rz-num').style(
                                    'white-space: nowrap')
                            text(rule.text, 'rz-note', 'p')
                            if rule.suggest and not rule.passed:
                                with box('rz-li-suggest'):
                                    text('Suggested headline', 'rz-li-suggest__label')
                                    text(rule.suggest, 'rz-li-suggest__text').mark('li-suggestion')
                                    with box('rz-row rz-gap-12'):
                                        text_button('Use in the Form', lambda _, v=rule.suggest: self._use_headline(v)
                                                    ).style('font-size: 13px')
                                        text_button('Copy', lambda _, v=rule.suggest: self._copy(v)).style(
                                            'font-size: 13px')
        if check.keywords:
            with box('rz-card rz-card--pad rz-li-keywords rz-swap', 'section').props('aria-labelledby=rz-li-kw'):
                with box('rz-sec-head'):
                    text(f'Keywords for {check.career}', 'rz-h2', 'h2').props('id=rz-li-kw')
                    text(f'{check.found} of {len(check.keywords)} found', 'rz-caption rz-num')
                with box('rz-row rz-row--wrap rz-gap-6', 'ul'):
                    for keyword in check.keywords:
                        if keyword.found:
                            with text(keyword.label, 'rz-pill rz-pill--green', 'li'):
                                icon('check', 11, 3)
                                text(', found', 'rz-sr')
                        else:
                            with text(keyword.label, 'rz-pill rz-li-missing', 'li'):
                                text(', missing', 'rz-sr')
                text('The ten skills Rukh links most closely to this career. Add only skills you really have.',
                     'rz-caption', 'p')


def page(shell: AppShell, section: str = '', add: str = '', tab: str = '') -> None:
    ResumePage(shell, section, add, tab).build()
