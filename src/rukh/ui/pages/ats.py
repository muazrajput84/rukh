"""ATS Check: how an applicant tracking system is likely to read a resume for one job post."""

from __future__ import annotations

from typing import TYPE_CHECKING
from urllib.parse import quote

from nicegui import run, ui

from rukh.services import ats, documents
from rukh.services import resume as resume_service
from rukh.ui.components import (
    FilePicker,
    Segmented,
    alert,
    area,
    box,
    button,
    error_toast,
    field,
    icon,
    link,
    link_button,
    ring,
    text,
    toast,
    track,
)

if TYPE_CHECKING:
    from rukh.ui.shell import AppShell

SOURCES = (('builder', 'Resume Builder'), ('upload', 'Uploaded CV'), ('paste', 'Paste Text'))
MAX_POST = 12_000
PRIORITY_PILLS = {'High': 'rz-pill rz-pill--red', 'Medium': 'rz-pill rz-pill--orange', 'Low': 'rz-pill'}


class ATSPage:
    def __init__(self, shell: AppShell, source: str = '') -> None:
        self.shell = shell
        self.user_id = shell.user_id
        _, _, self.has_builder = resume_service.get(self.user_id)
        self.upload = resume_service.get_upload(self.user_id)
        default = 'builder' if self.has_builder or not self.upload else 'upload'
        self.source = source if source in dict(SOURCES) else default
        last = ats.latest(self.user_id)
        self.report: ats.Report | None = last[0] if last else None
        self.job_text = last[1] if last else ''
        self.job_title = last[2] if last else ''
        self.pasted = ''

    def build(self) -> None:
        ui.page_title('ATS Check · Rukh')
        with box('rz-page'):
            with box('rz-head rz-in', 'header'):
                with box('rz-head__text'):
                    text('ATS Check', 'rz-title', 'h1')
                    text('See how applicant tracking software is likely to read your resume for a specific job.',
                         'rz-subtitle', 'p')
                self.download = button('Download Report', self._download, variant='secondary', icon_name='download')
                self.download.set_disabled(self.report is None)
            with box('rz-grid-ats rz-in rz-d1'):
                with box('rz-card rz-card--pad', 'section').props('aria-label="Resume and job post"').style(
                        'gap: 16px'):
                    self.form()
                with box('rz-card rz-ats-result', 'section').props('aria-label=Result'):
                    self.result()

    # Form

    def form(self) -> None:
        with box('rz-col rz-gap-8'):
            text('Resume', 'rz-label')
            Segmented(SOURCES, self.source, self._set_source, label='Resume to check', role='radiogroup')
            self.source_panel()
        with box('rz-col rz-gap-6'):
            text('Job title', 'rz-label', 'label').props('for=rz-job-title')
            self.title_field = field(value=self.job_title, placeholder='Type the job title').props(
                'for=rz-job-title maxlength=120').mark('job-title')
        with box('rz-col rz-gap-6'):
            with box('rz-row rz-row--between'):
                text('Job post', 'rz-label', 'label').props('for=rz-job-post')
                self.chars = text(self._count(self.job_text), 'rz-caption')
            self.post = area(value=self.job_text, placeholder='Paste the job post')
            self.post.classes('rz-area--tall').props(f'for=rz-job-post maxlength={MAX_POST}').mark('job-post')
            self.post.on_value_change(lambda e: self.chars.set_text(self._count(e.value or '')))
        self.message = box('rz-col')
        button('Check Resume', self._check, size='lg', cls='rz-btn--block').mark('check-resume')
        text('Checked on this computer with six fixed rules. Your resume and the job post are not sent to any AI '
             'service.', 'rz-caption', 'p')

    @staticmethod
    def _count(value: str) -> str:
        return f'{len(value):,} characters'

    def _set_source(self, key: str) -> None:
        self.source = key
        self.source_panel.refresh()

    @ui.refreshable_method
    def source_panel(self) -> None:
        if self.source == 'builder':
            data, template, saved = resume_service.get(self.user_id)
            words = resume_service.word_count(data)
            with box('rz-file'):
                with box('rz-file__icon', 'span'):
                    icon('resume', 18, 1.8)
                with box('rz-col rz-gap-2 rz-grow'):
                    name = data['contact'].get('name') or 'Your resume'
                    text(f'{name} · Rukh resume').style('font-size: 14px; font-weight: 500')
                    note = (f'{words} words · {resume_service.TEMPLATES[template][0]} template' if saved else
                            'Pre-filled from your profile. Review it in Resume first.')
                    text(note, 'rz-caption')
                link('Edit', '/resume').style('font-size: 13px')
        elif self.source == 'upload':
            if self.upload is not None:
                with box('rz-file'):
                    with box('rz-file__icon rz-file__icon--doc', 'span'):
                        text('PDF' if self.upload.filename.lower().endswith('.pdf') else 'DOCX')
                    with box('rz-col rz-gap-2 rz-grow'):
                        text(self.upload.filename).style('font-size: 14px; font-weight: 500; overflow-wrap: anywhere')
                        pages = self.upload.pages
                        text(f'{pages} page{"s" if pages != 1 else ""} · {len(self.upload.text.split())} words',
                             'rz-caption')
                    FilePicker('Replace…', self._uploaded, variant='surface', icon_name=None)
            else:
                with box('rz-file rz-file--empty'):
                    with box('rz-col rz-gap-2 rz-grow'):
                        text('Upload your CV').style('font-size: 14px; font-weight: 500')
                        text('PDF or Word (.docx), up to 5 MB', 'rz-caption')
                    FilePicker('Choose File', self._uploaded)
        else:
            self.paste_area = area(value=self.pasted, placeholder='Paste your resume').props(
                'maxlength=20000').mark('resume-text')
            self.paste_area.on_value_change(lambda e: setattr(self, 'pasted', e.value or ''))

    async def _uploaded(self, name: str, data: bytes) -> None:
        try:
            upload = await run.io_bound(resume_service.store_upload, self.user_id, name, data)
        except documents.DocumentError as error:
            error_toast(str(error))
            return
        if upload is None:
            return
        self.upload = upload
        toast(f'{self.upload.filename} uploaded')
        self.source_panel.refresh()

    def _resume_text(self) -> str | None:
        if self.source == 'builder':
            return resume_service.plain_text(self.user_id)
        if self.source == 'upload':
            return self.upload.text if self.upload else None
        return self.pasted.strip() or None

    def _check(self) -> None:
        self.message.clear()
        resume_text = self._resume_text()
        job = (self.post.value or '').strip()
        problem = None
        if not resume_text:
            problem = 'Upload your CV first.' if self.source == 'upload' else 'Paste the text of your resume first.'
        elif len(job.split()) < 15:
            problem = 'Paste the job post first. The whole post works best, including the requirements.'
        if problem:
            with self.message:
                alert(problem)
            return
        assert resume_text is not None
        self.report = ats.run_check(self.user_id, resume_text, job, self.title_field.value or '', self.source)
        self.job_text = job
        self.download.set_disabled(False)
        self.result.refresh()
        toast(f'ATS score {self.report.score} out of 100')

    # Result

    @ui.refreshable_method
    def result(self) -> None:
        report = self.report
        if report is None:
            with box('rz-empty').style('margin: auto'):
                with box('rz-empty__icon'):
                    icon('ats', 26, 1.8)
                text('Your result appears here', 'rz-h2', 'h2')
                text('Choose your resume, paste a job post and select Check Resume. You get a score out of 100, the '
                     'keywords you are missing and what to fix first.', 'rz-note', 'p').style('max-width: 400px')
            return
        with box('rz-col rz-gap-22 rz-swap'):
            with box('rz-row rz-gap-22 rz-row--wrap').style('align-items: center'):
                with box('rz-ring-box'):
                    ring(report.score, 116, 12)
                    with box('rz-ring-box__label'):
                        text(str(report.score), 'rz-num').style('font-size: 36px; font-weight: 700; line-height: 1')
                        text('out of 100', 'rz-caption')
                with box('rz-col rz-gap-4 rz-grow').style('min-width: 240px'):
                    text(f'ATS score · {report.job_title}' if report.job_title else 'ATS score', 'rz-note')
                    text(report.headline, '', 'h2').style('font-size: 22px; font-weight: 700; letter-spacing: -0.015em')
                    if report.potential > report.score:
                        note = (f'Fixing the items below could raise your score to about {report.potential}. '
                                'Most tracking systems should read your resume correctly.' if report.score >= 60 else
                                f'Fixing the items below could raise your score to about {report.potential}.')
                    else:
                        note = 'Most tracking systems should read your resume correctly.'
                    text(note, 'rz-note', 'p').style('font-size: 14px')
            for warning in report.warnings:
                alert(warning, 'info')
            with box('rz-ats-parts'):
                for part in report.parts:
                    share = 100 * part.score / part.out_of if part.out_of else 0
                    with box('rz-col rz-gap-6'):
                        with box('rz-row rz-row--between').style('font-size: 13px'):
                            text(part.label)
                            with text('', 'rz-num'):
                                text(f'{part.score:g}', 'rz-strong')
                                text(f' / {part.out_of}', 'rz-muted')
                        track(share, 'rz-fill--orange' if share < 50 else '')
            with box('rz-grid-halves'):
                with box('rz-col rz-gap-10'):
                    text('Missing Keywords', 'rz-h3', 'h3')
                    if report.missing:
                        with box('rz-chips', 'ul'):
                            for keyword in report.missing:
                                text(keyword, 'rz-pill rz-pill--orange rz-pill--lg', 'li')
                        note = 'Add only the ones you can back up.'
                        owned = report.missing_in_profile
                        if owned:
                            verb = 'is' if len(owned) == 1 else 'are'
                            note += f' {", ".join(owned[:3])} {verb} already in your profile.'
                        text(note, 'rz-caption', 'p')
                    else:
                        text('Your resume mentions every keyword Rukh found in this post.', 'rz-note', 'p')
                    if report.matched:
                        text(f'Found: {", ".join(report.matched)}', 'rz-caption', 'p')
                with box('rz-col rz-gap-10'):
                    text('Fix These First', 'rz-h3', 'h3')
                    if not report.fixes:
                        text('Nothing important to fix.', 'rz-note', 'p')
                    with box('rz-col rz-gap-12', 'ol'):
                        for number, fix in enumerate(report.fixes, start=1):
                            with box('rz-fix', 'li'):
                                text(str(number), 'rz-fix__num')
                                with box('rz-col rz-gap-2'):
                                    with box('rz-row rz-gap-8 rz-row--wrap'):
                                        text(fix.title, 'rz-strong').style('font-size: 14px')
                                        text(fix.priority, PRIORITY_PILLS[fix.priority])
                                    text(fix.detail, 'rz-note', 'p')
            with box('rz-row rz-row--between rz-row--wrap rz-gap-10').style(
                    'padding-top: 16px; border-top: 1px solid var(--rz-sep)'):
                text('Scores follow six fixed rules explained in the report. No employer’s own ATS is used, so treat '
                     'the score as a guide.', 'rz-caption').style('max-width: 520px')
                target = '/resume' + (f'?add={quote(",".join(report.missing))}' if report.missing else '')
                link_button('Fix in Resume', target, variant='tinted')

    def _download(self) -> None:
        if self.report is None:
            return
        pdf = documents.to_pdf(ats.report_blocks(self.report), 'report', 'ATS Check Report')
        ui.download.content(pdf, 'Rukh_ATS_Report.pdf', 'application/pdf')
        toast('Your report is downloading as Rukh_ATS_Report.pdf')


def page(shell: AppShell, source: str = '') -> None:
    ATSPage(shell, source).build()
