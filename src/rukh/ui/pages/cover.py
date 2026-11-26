"""Cover Letter: a draft built from facts in the resume, with gaps in brackets for the person to fill."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from nicegui import ui

from rukh.db.models import CoverLetter
from rukh.services import ats
from rukh.services import cover as service
from rukh.ui.components import Segmented, area, box, button, field, gap_text, icon, link, text, toast

if TYPE_CHECKING:
    from rukh.ui.shell import AppShell


class CoverPage:
    def __init__(self, shell: AppShell) -> None:
        self.shell = shell
        self.user_id = shell.user_id
        self.letter: CoverLetter | None = service.latest(self.user_id)
        last = ats.latest(self.user_id)
        self.from_ats = last[2] if last else ''
        self.tone = self.letter.tone if self.letter else 'formal'
        self.length = self.letter.length if self.letter else 'short'
        self.editing = False

    def build(self) -> None:
        ui.page_title('Cover Letter · Rukh')
        with box('rz-page'):
            with box('rz-head rz-in', 'header'), box('rz-head__text'):
                text('Cover Letter', 'rz-title', 'h1')
                text('Drafts a letter from your resume and a job post. Always read it before you send it.',
                     'rz-subtitle', 'p')
            with box('rz-grid-cover rz-in rz-d1'):
                with box('rz-card rz-card--pad', 'section').props('aria-label="Letter details"').style('gap: 16px'):
                    self.form()
                with box('rz-card rz-cover-card', 'section').props('aria-labelledby=rz-draft'):
                    self.draft()

    # Form

    def form(self) -> None:
        letter = self.letter
        with box('rz-col rz-gap-6'):
            text('Job title', 'rz-label', 'label').props('for=rz-cl-title')
            title = letter.job_title if letter else self.from_ats
            self.title = field(value=title, placeholder='Type the job title').props(
                'for=rz-cl-title maxlength=120').mark('cover-title')
        with box('rz-col rz-gap-6'):
            text('Company', 'rz-label', 'label').props('for=rz-cl-company')
            self.company = field(value=letter.company if letter else '', placeholder='Type the company name').props(
                'for=rz-cl-company maxlength=120').mark('cover-company')
        with box('rz-col rz-gap-6'):
            text('Tone', 'rz-label')
            Segmented(tuple(service.TONES.items()), self.tone, self._set_tone, label='Tone', role='radiogroup')
        with box('rz-col rz-gap-6'):
            text('Length', 'rz-label')
            self.lengths()
        button('Draft Again' if letter else 'Write Draft', self._draft, size='lg', cls='rz-btn--block').mark(
            'cover-draft')
        source = ('Uses your resume and the job post from your last ATS check.' if self.from_ats else
                  'Uses your resume. Run an ATS check first to match the letter to a job post.')
        text(f'{source} Every sentence comes from facts you entered; gaps in brackets are for you to fill.',
             'rz-caption', 'p')

    def _set_tone(self, value: str) -> None:
        self.tone = value

    @ui.refreshable_method
    def lengths(self) -> None:
        with box('rz-choice').props('role=radiogroup aria-label=Length'):
            for key, label in service.LENGTHS.items():
                on = key == self.length
                option = ui.element('button').classes('rz-choice__opt').props(
                    f'type=button role=radio data-fk=length-{key} aria-checked={"true" if on else "false"}')
                option.on('click', lambda _, k=key: self._set_length(k))
                with option:
                    box('rz-radio__dot', 'span')
                    text(label)

    def _set_length(self, key: str) -> None:
        self.length = key
        self.lengths.refresh()

    def _draft(self) -> None:
        service.draft_for_user(self.user_id, job_title=self.title.value or '', company=self.company.value or '',
                               tone=self.tone, length=self.length)
        self.letter = service.latest(self.user_id)
        self.editing = False
        toast('Draft ready. Fill in the gaps before you send it.')
        self.draft.refresh()

    # Draft

    @ui.refreshable_method
    def draft(self) -> None:
        letter = self.letter
        if letter is None:
            with box('rz-empty').style('margin: auto'):
                with box('rz-empty__icon'):
                    icon('cover', 26, 1.8)
                text('Your draft appears here', 'rz-h2', 'h2').props('id=rz-draft')
                text('Enter the job title and company, choose a tone and select Write Draft. Rukh uses the facts in '
                     'your resume, so build it first if you have not.', 'rz-note', 'p').style('max-width: 420px')
                link('Open Resume', '/resume').style('font-size: 14px')
            return
        info = service.measure(letter.text)
        with box('rz-row rz-row--wrap rz-gap-8 rz-cover-bar'):
            text('Draft', 'rz-h3', 'h2').props('id=rz-draft')
            text(f'{info.words} words', 'rz-note rz-num')
            if info.gaps:
                text(f'{info.gaps} gap{"s" if info.gaps != 1 else ""} to fill', 'rz-pill rz-pill--orange')
            else:
                text('Ready to review', 'rz-pill rz-pill--green')
            with box('rz-row rz-gap-6 rz-push rz-row--wrap'):
                if self.editing:
                    button('Save', self._save, size='sm').mark('cover-save')
                    button('Cancel', self._cancel, variant='secondary', size='sm')
                else:
                    button('Edit', self._edit, variant='secondary', size='sm', icon_name='edit').mark('cover-edit')
                    button('Copy', self._copy, variant='secondary', size='sm', icon_name='copy')
                    button('Export DOCX', lambda: self._export('docx'), variant='secondary', size='sm')
                    button('Export PDF', lambda: self._export('pdf'), variant='secondary', size='sm')
        if self.editing:
            self.editor = area(value=letter.text).classes('rz-area--letter').props('maxlength=6000').mark(
                'cover-text')
            text('Keep the brackets out of the final letter. Replace each one with your own words.', 'rz-caption', 'p')
            return
        with box('rz-cover-paper', 'article').props('aria-label="Cover letter draft"'):
            for paragraph in letter.text.split('\n\n'):
                gap_text(paragraph, 'rz-cover-paper__para')

    def _edit(self) -> None:
        self.editing = True
        self.draft.refresh()

    def _cancel(self) -> None:
        self.editing = False
        self.draft.refresh()

    def _save(self) -> None:
        if self.letter is None or self.letter.id is None:
            return
        service.save_text(self.user_id, self.letter.id, self.editor.value or '')
        self.letter = service.latest(self.user_id)
        self.editing = False
        toast('Your changes are saved')
        self.draft.refresh()

    def _copy(self) -> None:
        if self.letter is None:
            return
        ui.clipboard.write(self.letter.text)
        toast('Letter copied')

    def _export(self, kind: str) -> None:
        if self.letter is None:
            return
        company = re.sub(r'[^A-Za-z0-9_-]', '', (self.letter.company or '').strip().replace(' ', '_'))[:40]
        name = f'Cover_Letter_{company}' if company else 'Cover_Letter'
        content, filename = service.export(self.letter.text, kind, name)
        media = 'application/pdf' if kind == 'pdf' else \
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        ui.download.content(content, filename, media)
        gaps = service.measure(self.letter.text).gaps
        if gaps:
            toast(f'Downloading {filename}. It still has {gaps} bracketed gap{"s" if gaps != 1 else ""} to fill in.')
        else:
            toast(f'Your letter is downloading as {filename}')


def page(shell: AppShell) -> None:
    CoverPage(shell).build()
