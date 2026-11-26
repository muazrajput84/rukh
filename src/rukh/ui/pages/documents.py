"""Documents: every application file in five sections, in the order universities ask for them.

Academic files are uploaded once and reused. CNIC, passport, domicile and medical certificate are tracked by status
and expiry month only: there is no upload and no number field for them.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from nicegui import ui

from rukh.domain.text import join_names
from rukh.services import admin, photos, scholarships, vault
from rukh.ui.components import (
    FilePicker,
    Switch,
    Text,
    alert,
    box,
    button,
    card,
    error_toast,
    field,
    icon,
    icon_button,
    link,
    page_header,
    select,
    text,
    text_button,
    toast,
    track,
    when_label,
)
from rukh.ui.pages.scholarships import PILL, DetailsDialog, mark
from rukh.ui.safety import attr

if TYPE_CHECKING:
    from rukh.ui.shell import AppShell

SUBTITLE = ('Your application files in one place, in the order universities ask for them. Upload academic files once '
            'and reuse them for every application.')
ID_ICONS = {'cnic': 'card', 'passport': 'passport', 'domicile': 'location', 'medical': 'medical'}
EXTRA_ICONS = {'certificates': 'education', 'awards': 'star', 'research': 'resume', 'experience': 'applications'}
EXTRA_ADD = {'certificates': 'Add certificate', 'awards': 'Add award', 'research': 'Add paper',
             'experience': 'Add letter'}
CHECK_MARKS = {'warn': 'todo', 'ok': 'ok', 'info': 'unknown'}
WRITTEN = ('sop', 'motivation')
IDENTITY_KEYS = {s.key for s in vault.IDENTITY}


class VaultPicker(FilePicker):
    """The file chooser for the document checklist: PDF, JPG or PNG of up to 10 MB."""

    MAX_BYTES = vault.MAX_BYTES

    def __init__(self, label: str, on_file: Callable[[str, bytes], Any], **kwargs: Any) -> None:
        super().__init__(label, on_file, accept=kwargs.pop('accept', vault.ACCEPT), **kwargs)

    @staticmethod
    def _rejected() -> None:
        error_toast('Choose a PDF, JPG or PNG file of up to 10 MB.')


class PhotoPicker(VaultPicker):
    """The file chooser for the profile photo: JPG or PNG only."""

    def __init__(self, label: str, on_file: Callable[[str, bytes], Any], **kwargs: Any) -> None:
        super().__init__(label, on_file, accept='.jpg,.jpeg,.png', **kwargs)

    @staticmethod
    def _rejected() -> None:
        error_toast('Choose a JPG or PNG photo of up to 10 MB.')


def _file_meta(f: vault.FileInfo) -> str:
    when = when_label(f.uploaded) if isinstance(f.uploaded, datetime) else ''
    return f'{f.size_label} · {when}' if when else f.size_label


def _ready_count(rows: list[vault.Row]) -> tuple[int, int]:
    return sum(1 for r in rows if r.ready), len(rows)


class DocumentsPage:
    confirm: ui.dialog
    confirm_text: Text

    def __init__(self, shell: AppShell, tab: str = 'all') -> None:
        self.shell = shell
        self.user_id = shell.user_id
        self.pending: int | None = None
        self._load()

    def _load(self) -> None:
        self.view = vault.overview(self.user_id)
        self.needed = vault.needed_by(self.user_id)
        self.saved = scholarships.saved(self.user_id)

    def build(self) -> None:
        ui.page_title('Documents · Rukh')
        with box('rz-page rz-doc'):
            with page_header('Documents', SUBTITLE), box('rz-doc-upload'):
                button('Upload Files', lambda: self.open_upload(), icon_name='upload').mark('doc-upload')
                text('PDF, JPG or PNG, up to 10 MB each', 'rz-caption')
            self.summary()
            self.jump()
            self.sections()
            text('Files stay on the computer that runs Rukh and are never sent to an AI service. Rukh compares names '
                 'and dates only; it does not verify documents.', 'rz-caption rz-doc-foot', 'p')
        self._upload_dialog()
        self._identity_dialog()
        self._names_dialog()
        self._checks_dialog()
        self._confirm_dialog()
        self.details_dialog = DetailsDialog(self.user_id, self.refresh_all)

    def refresh_all(self) -> None:
        self._load()
        self.summary.refresh()
        self.jump.refresh()
        self.sections.refresh()
        self.checks.refresh()

    # Overview

    @ui.refreshable_method
    def summary(self) -> None:
        view = self.view
        with card('rz-doc-summary rz-in rz-d1', label='Overview'):
            with box('rz-doc-summary__part'):
                text('Ready for your saved scholarships' if self.saved else 'Your application checklist', 'rz-note')
                with box('rz-row rz-row--baseline rz-gap-8'):
                    text(str(view.ready), 'rz-big rz-num').mark('doc-ready')
                    text(f'of {view.total}', 'rz-num rz-doc-of')
                    done = view.ready == view.total
                    text('Complete' if done else f'{view.percent}%',
                         'rz-pill rz-pill--green' if done else 'rz-pill rz-pill--blue').style('margin-left: 6px')
                track(view.percent, 'rz-fill--green', 'rz-track--thick',
                      label=f'{view.ready} of {view.total} documents ready')
                if view.left:
                    text('Left: ' + vault.names_list([r.name for r in view.left]) + '.', 'rz-caption', 'p')
                else:
                    text('Everything on the checklist is ready.', 'rz-caption', 'p')
            rows = vault.by_scholarship(self.user_id, view)
            with box('rz-doc-summary__part rz-doc-summary__part--line'):
                text('By scholarship', 'rz-note')
                if not rows:
                    text('Save scholarships to see how ready you are for each one.', 'rz-caption', 'p')
                    link('Find scholarships', '/scholarships').style('font-size: 13px')
                for programme, done_n, total_n, _ in rows[:4]:
                    with box('rz-doc-bysch'):
                        link(programme.name, f'/scholarships?key={quote(programme.key)}', 'rz-doc-bysch__name').props(
                            f'title="{attr(programme.name)}"')
                        track(100 * done_n / total_n if total_n else 0, 'rz-fill--green', 'rz-grow',
                              label=f'{done_n} of {total_n} documents ready for {programme.name}')
                        text(f'{done_n} of {total_n}', 'rz-caption rz-num rz-doc-bysch__n')
                if len(rows) > 4:
                    text(f'And {len(rows) - 4} more saved', 'rz-caption')
            with box('rz-doc-summary__part rz-doc-summary__part--line'):
                with box('rz-row rz-row--between rz-gap-8'):
                    text('Checks', 'rz-note')
                    if view.warnings:
                        text(f'{view.warnings} need{"s" if view.warnings == 1 else ""} attention',
                             'rz-pill rz-pill--orange').mark('doc-warnings')
                    else:
                        text('Nothing needs attention', 'rz-pill rz-pill--green')
                shown = [c for c in view.checks if c.tone == 'warn'][:2] or list(view.checks[:2])
                with box('rz-doc-mini', 'ul'):
                    for check in shown:
                        with box('rz-doc-mini__item', 'li'):
                            mark(CHECK_MARKS.get(check.tone, 'unknown'))
                            text(check.title, 'rz-doc-mini__text')
                text_button('See All Checks', self.open_checks).style('font-size: 13px').mark('doc-all-checks')

    @ui.refreshable_method
    def jump(self) -> None:
        with box('rz-doc-jump', 'nav').props('aria-label="Document sections"'):
            for section, rows in self.view.sections():
                if section.key == 'extras':
                    n = sum(len(r.files) for r in rows)
                    count, tone = (f'{n} file{"s" if n != 1 else ""}' if n else 'Optional'), ''
                else:
                    ready, total = _ready_count(rows)
                    count, tone = f'{ready} of {total}', ' rz-doc-jump__n--done' if ready == total else ''
                with box('rz-doc-jump__chip', 'button').props(
                        f'type=button aria-label="Go to {attr(section.title)}"').on(
                        'click', lambda _, k=section.key: self._go(k)).mark(f'doc-jump-{section.key}'):
                    text(f'{section.number} {section.title}', 'rz-doc-jump__label')
                    text(count, f'rz-doc-jump__n{tone}')

    @staticmethod
    def _go(key: str) -> None:
        ui.run_javascript(f"const h = document.getElementById('doc-{key}-h'); if (h) {{ "
                          "h.scrollIntoView({behavior: 'smooth', block: 'start'}); h.focus({preventScroll: true}); }")

    # Sections

    @ui.refreshable_method
    def sections(self) -> None:
        for section, rows in self.view.sections():
            with card(f'rz-doc-sec rz-doc-sec--{section.key} rz-in rz-d2', label=section.title).mark(
                    f'doc-section-{section.key}'):
                self._section_head(section, rows)
                if section.key == 'extras':
                    self._tiles(rows)
                else:
                    self._table(section, rows)

    def _section_head(self, section: vault.Section, rows: list[vault.Row]) -> None:
        with box('rz-doc-sec__head'):
            with box('rz-doc-sec__title'):
                text(str(section.number), 'rz-doc-sec__num').props('aria-hidden=true')
                with box('rz-col rz-gap-2'):
                    text(section.title, 'rz-h2', 'h2').props(f'id=doc-{section.key}-h tabindex=-1')
                    text(section.intro, 'rz-caption rz-doc-sec__intro', 'p')
            if section.key == 'extras':
                text('Optional', 'rz-caption rz-doc-sec__opt')
                return
            ready, total = _ready_count(rows)
            with box('rz-doc-sec__progress'):
                track(100 * ready / total if total else 0, 'rz-fill--green', 'rz-grow',
                      label=f'{ready} of {total} ready in {section.title}')
                text(f'{ready} of {total} ready', 'rz-doc-sec__count' + (' is-done' if ready == total else ''))

    def _table(self, section: vault.Section, rows: list[vault.Row]) -> None:
        with box('rz-tablewrap'), box('rz-dtable rz-doc-table', 'table').props(
                f'aria-labelledby=doc-{section.key}-h'):
            with box('', 'thead'), box('', 'tr'):
                for label in ('Document', 'Status', 'File or date'):
                    text(label, '', 'th').props('scope=col')
                text('Action', 'is-num', 'th').props('scope=col')
            with box('', 'tbody'):
                for row in rows:
                    self._file_row(row)

    def _hint(self, row: vault.Row) -> str:
        if row.key in WRITTEN and self.needed.get(row.key):
            return 'For ' + join_names(self.needed[row.key], 2)
        return row.hint

    def _file_row(self, row: vault.Row) -> None:
        with box('rz-doc-row', 'tr').mark(f'doc-row-{row.key}'):
            with box('rz-doc-cell rz-doc-cell--doc', 'td'):
                text(row.name, 'rz-doc-name')
                text(self._hint(row), 'rz-caption')
            with box('rz-doc-cell rz-doc-cell--status', 'td'):
                text(row.label, PILL.get(row.tone, 'rz-pill'))
            with box('rz-doc-cell rz-doc-cell--file', 'td'):
                if row.key in IDENTITY_KEYS:
                    asked = self.needed.get(row.key) if not row.ready else None
                    text('Asked for by ' + join_names(asked, 2) if asked else row.detail,
                         'rz-doc-file' if row.ready else 'rz-doc-file rz-doc-file--none')
                    with box('rz-doc-lock'):
                        icon('lock', 12, 2)
                        text('Status only, no copy kept' if row.key in vault.NO_EXPIRY else 'Date only, no copy kept')
                elif row.files:
                    latest = row.files[-1]
                    with box('rz-doc-filecell'):
                        if row.key == 'photo':
                            url = photos.photo_url(self.user_id, 96)
                            if url:
                                ui.image(url).classes('rz-doc-thumb').props('alt=""')
                        with box('rz-col'):
                            text(latest.filename, 'rz-doc-file')
                            text(_file_meta(latest), 'rz-caption')
                else:
                    text(row.detail, 'rz-doc-file rz-doc-file--none')
                    note = self._note(row)
                    if note:
                        text(note, 'rz-caption')
            with box('rz-doc-cell rz-doc-cell--act', 'td'), box('rz-doc-actions'):
                self._actions(row)

    @staticmethod
    def _note(row: vault.Row) -> str:
        if row.note:
            return row.note
        if row.key in WRITTEN:
            return 'In SOP and Letters' if row.status == 'draft' else (
                'Write one for each programme' if row.key == 'motivation' else 'Write it in SOP and Letters')
        if row.key == 'references':
            return 'Ask two teachers with the Referee Kit'
        if row.key == 'english':
            return 'Or upload your score report' if row.ready else 'Compare the tests in Guides'
        if row.key == 'cv' and row.ready:
            return 'Download it from Resume'
        if row.key == 'photo':
            return 'JPG or PNG'
        return 'PDF, JPG or PNG'

    def _actions(self, row: vault.Row) -> None:
        key = row.key
        if key in IDENTITY_KEYS:
            text_button('Update', lambda _, r=row: self.open_identity(r)).props(
                f'aria-label="Update {attr(row.name)}"').classes('rz-doc-act').mark(f'id-update-{key}')
            return
        if key in WRITTEN:
            label = {'draft': 'Continue', 'ready': 'Open'}.get(row.status, 'Start')
            link(label, f'/letters?tab={key}').props(f'aria-label="{attr(label)} {attr(row.name.lower())}"').classes(
                'rz-doc-act').mark(f'doc-write-{key}')
            return
        if key == 'references':
            link('Referee Kit', '/letters?tab=referees').classes('rz-doc-act').mark('doc-referees')
            return
        if key == 'english' and not row.files:
            d = scholarships.details(self.user_id)
            text_button('Edit Score' if d.has_english else 'Add score',
                        lambda: self.details_dialog.open('english')).classes('rz-doc-act').mark('doc-english')
        picker = PhotoPicker if key == 'photo' else VaultPicker
        if row.files:
            latest = row.files[-1]
            picker('Replace', self._storer(key), variant='secondary', icon_name=None,
                   cls='rz-doc-linkbtn').button.props(f'aria-label="Replace {attr(row.name.lower())}"')
            icon_button('download', f'Download {row.name.lower()}', lambda _, f=latest: self._download(f.id),
                        cls='rz-icon-btn--sm')
            icon_button('trash', f'Remove {row.name.lower()}',
                        lambda _, f=latest: self._ask_remove(f)).classes('rz-icon-btn--sm').mark(f'doc-remove-{key}')
        else:
            picker('Upload', self._storer(key), variant='tinted', icon_name=None).button.mark(f'doc-upload-{key}')

    def _tiles(self, rows: list[vault.Row]) -> None:
        with box('rz-doc-tiles'):
            for row in rows:
                with box('rz-doc-tile').mark(f'extra-{row.key}'):
                    with box('rz-doc-tile__top'):
                        with box('rz-doc-tile__icon', 'span'):
                            icon(EXTRA_ICONS.get(row.key, 'documents'), 17, 1.8)
                        n = len(row.files)
                        text(f'{n} file{"s" if n != 1 else ""}' if n else 'None yet',
                             'rz-pill rz-pill--green' if n else 'rz-pill')
                    with box('rz-col rz-gap-2'):
                        text(row.name, 'rz-doc-name', 'h3')
                        text(row.hint, 'rz-caption')
                    if row.files:
                        with box('rz-doc-tile__files', 'ul'):
                            for f in row.files:
                                with box('rz-doc-tile__file', 'li'):
                                    with box('rz-col rz-grow').style('min-width: 0'):
                                        text(f.filename, 'rz-doc-file rz-ellipsis')
                                        text(_file_meta(f), 'rz-caption')
                                    icon_button('eye', f'View {f.filename}', lambda _, i=f.id: self._download(i),
                                                cls='rz-icon-btn--sm')
                                    icon_button('trash', f'Remove {f.filename}', lambda _, x=f: self._ask_remove(x),
                                                cls='rz-icon-btn--sm')
                    with box('rz-doc-tile__add'):
                        VaultPicker(EXTRA_ADD.get(row.key, 'Add'), self._storer(row.key), variant='secondary',
                                    icon_name='plus', size='sm').button.mark(f'extra-add-{row.key}')

    # Files: store, download, remove

    def _storer(self, key: str) -> Callable[[str, bytes], bool]:
        return lambda filename, data: self._store(key, filename, data)

    def _store(self, key: str, filename: str, data: bytes) -> bool:
        if self.shell.signed_out():
            return False
        try:
            info = vault.add_file(self.user_id, key, filename, data)
        except vault.VaultError as error:
            error_toast(str(error))
            return False
        admin.record('documents.upload')
        toast(f'{info.filename} added to {vault.SPECS[key].name}')
        self.refresh_all()
        if key == 'photo':
            self.shell.refresh_account()
        return True

    def _download(self, file_id: int) -> None:
        try:
            name, data, media = vault.read_file(self.user_id, file_id)
        except vault.VaultError as error:
            error_toast(str(error))
            return
        ui.download.content(data, name, media)

    def _ask_remove(self, f: vault.FileInfo) -> None:
        self.confirm_text.text = f'{f.filename} will be deleted from Rukh. You can upload it again later.'
        self.pending = f.id
        self.confirm.open()

    def _remove(self) -> None:
        self.confirm.close()
        if self.pending is None:
            return
        try:
            vault.delete_file(self.user_id, self.pending)
        except vault.VaultError as error:
            error_toast(str(error))
            return
        self.pending = None
        toast('File removed')
        self.refresh_all()
        self.shell.refresh_account()

    def _confirm_dialog(self) -> None:
        with ui.dialog() as self.confirm, box('rz-sheet rz-sheet--small'):
            text('Remove this file?', 'rz-sheet__title', 'h2').style('font-size: 17px')
            self.confirm_text = text('', 'rz-note', 'p')
            with box('rz-row rz-gap-8').style('margin-top: 8px'):
                button('Cancel', self.confirm.close, variant='secondary', cls='rz-grow')
                button('Remove', self._remove, variant='danger', cls='rz-grow').mark('doc-confirm-remove')

    # Upload dialog

    def _upload_dialog(self) -> None:
        options = {k: vault.SPECS[k].name for section in vault.SECTIONS for k in section.keys
                   if k in vault.UPLOADABLE}
        with ui.dialog() as self.upload_dialog, box('rz-sheet'):
            text('Upload a file', 'rz-sheet__title', 'h2')
            text('Choose which document it is, then pick the file. It is kept in your account for every '
                 'application and never sent to an AI service.', 'rz-note', 'p')
            with box('rz-col rz-gap-6'):
                text('Document', 'rz-label')
                self.upload_key = select(options, 'transcripts', label='Document').mark('upload-key')
            with box('rz-row rz-gap-12 rz-row--wrap'):
                VaultPicker('Choose file', self._dialog_file, variant='primary', size='md').button.mark(
                    'upload-choose')
                text('PDF, JPG or PNG, up to 10 MB.', 'rz-caption')
            self.upload_msg = box('rz-col')
            with box('rz-infobox'):
                icon('lock', 15, 2)
                text('CNIC, passport, domicile and medical certificate are never uploaded. Rukh never stores copies '
                     'or numbers of these: update them under Personal and identity.', 'rz-caption')
            with box('rz-sheet__actions'):
                button('Close', self.upload_dialog.close, variant='secondary')

    def open_upload(self, key: str = 'transcripts') -> None:
        self.upload_key.value = key
        self.upload_msg.clear()
        self.upload_dialog.open()

    def _dialog_file(self, filename: str, data: bytes) -> None:
        key = str(self.upload_key.value)
        if self.shell.signed_out():
            return
        try:
            info = vault.add_file(self.user_id, key, filename, data)
        except vault.VaultError as error:
            self.upload_msg.clear()
            with self.upload_msg:
                alert(str(error))
            return
        admin.record('documents.upload')
        self.upload_dialog.close()
        toast(f'{info.filename} added to {vault.SPECS[key].name}')
        self.refresh_all()

    # Identity documents: status and month only

    def _identity_dialog(self) -> None:
        self.id_key = ''
        this_year = date.today().year
        months: dict[int | None, str] = {None: 'Month', **{i + 1: m for i, m in enumerate(scholarships.MONTHS)}}
        years: dict[int | None, str] = {None: 'Year', **{y: str(y) for y in range(this_year - 3, this_year + 16)}}
        with ui.dialog() as self.id_dialog, box('rz-sheet'):
            self.id_title = text('', 'rz-sheet__title', 'h2')
            self.id_hint = text('', 'rz-note', 'p')
            with box('rz-row rz-row--between'):
                text('I have this document', '', 'span').props('id=rz-id-have').style('font-size: 14px')
                self.id_have = Switch(False, self._have_changed, labelledby='rz-id-have')
            with box('rz-col rz-gap-6') as self.id_dates:
                text('Expiry month and year', 'rz-label')
                with box('rz-row rz-gap-10'):
                    self.id_month = select(months, None, label='Expiry month', cls='rz-grow').mark('id-month')
                    self.id_year = select(years, None, label='Expiry year', cls='rz-grow').mark('id-year')
                text('Leave both empty if it has no expiry date.', 'rz-caption')
            with box('rz-infobox'):
                icon('lock', 15, 2)
                self.id_lock = text('', 'rz-caption')
            self.id_msg = box('rz-col')
            with box('rz-sheet__actions'):
                button('Cancel', self.id_dialog.close, variant='secondary')
                button('Save', self._save_identity).mark('id-save')

    def _have_changed(self, have: bool) -> None:
        self.id_dates.set_visibility(have and self.id_key not in vault.NO_EXPIRY)

    def open_identity(self, row: vault.Row) -> None:
        self.id_key = row.key
        self.id_title.text = row.name
        self.id_hint.text = row.hint + '.'
        self.id_lock.text = ('Rukh never stores a copy or the number. Only whether you have it.'
                             if row.key in vault.NO_EXPIRY else
                             'Rukh never stores copies or numbers of these. Only whether you have it and the month it '
                             'expires.')
        have = row.status not in ('missing', 'not-yet')
        self.id_have.set_value(have)
        self.id_month.value = row.expires_on.month if row.expires_on else None
        self.id_year.value = row.expires_on.year if row.expires_on else None
        self._have_changed(have)
        self.id_msg.clear()
        self.id_dialog.open()

    def _save_identity(self) -> None:
        if self.shell.signed_out():
            return
        have = self.id_have.value
        month, year = self.id_month.value, self.id_year.value
        expires = None
        try:
            if have and (month is None) != (year is None):
                raise vault.VaultError('Choose both the month and the year, or leave both empty.')
            if have and month is not None and year is not None:
                expires = vault.month_end(int(year), int(month))
            vault.set_identity(self.user_id, self.id_key, have, expires)
        except vault.VaultError as error:
            self.id_msg.clear()
            with self.id_msg:
                alert(str(error))
            return
        self.id_dialog.close()
        toast(f'{vault.SPECS[self.id_key].name} updated')
        self.refresh_all()

    # Checks

    def _checks_dialog(self) -> None:
        with ui.dialog() as self.checks_dialog, box('rz-sheet'):
            text('Checks', 'rz-sheet__title', 'h2')
            self.checks()
            with box('rz-sheet__actions'):
                button('Done', self.checks_dialog.close)

    def open_checks(self) -> None:
        self.checks_dialog.open()

    @ui.refreshable_method
    def checks(self) -> None:
        with box('rz-doc-checks', 'ul'):
            for check in self.view.checks:
                with box('rz-doc-check', 'li'):
                    mark(CHECK_MARKS.get(check.tone, 'unknown'))
                    with box('rz-col rz-gap-2'):
                        text(check.title, 'rz-doc-name')
                        text(check.text, 'rz-note')
        d = scholarships.details(self.user_id)
        with box('rz-row rz-row--wrap rz-gap-8 rz-doc-checks__foot'):
            text_button('Edit the names on your documents' if d.name_passport or d.name_documents
                        else 'Add the names on your documents', self.open_names).style(
                'font-size: 13px').mark('doc-names')
            text('Rukh compares the spelling only. It does not verify documents.', 'rz-caption')

    def _names_dialog(self) -> None:
        with ui.dialog() as self.names_dialog, box('rz-sheet'):
            text('Names on your documents', 'rz-sheet__title', 'h2')
            text('Type each name exactly as it is printed. A different spelling can delay a visa or an admission, '
                 'so Rukh compares the two.', 'rz-note', 'p')
            with box('rz-col rz-gap-6'):
                text('Name on your passport', 'rz-label', 'label').props('for=rz-nm-pass')
                self.name_passport = field(placeholder='Type the name as printed').props(
                    'for=rz-nm-pass maxlength=120 autocomplete=off').mark('name-passport')
            with box('rz-col rz-gap-6'):
                text('Name on your degree and transcripts', 'rz-label', 'label').props('for=rz-nm-docs')
                self.name_documents = field(placeholder='Type the name as printed').props(
                    'for=rz-nm-docs maxlength=120 autocomplete=off').mark('name-documents')
            text('Only the names are kept, to compare the spelling. Never a passport number.', 'rz-caption', 'p')
            self.names_msg = box('rz-col')
            with box('rz-sheet__actions'):
                button('Cancel', self.names_dialog.close, variant='secondary')
                button('Save', self._save_names).mark('names-save')

    def open_names(self) -> None:
        self.checks_dialog.close()
        d = scholarships.details(self.user_id)
        self.name_passport.value = d.name_passport
        self.name_documents.value = d.name_documents
        self.names_msg.clear()
        self.names_dialog.open()

    def _save_names(self) -> None:
        try:
            scholarships.save_details(self.user_id, name_passport=self.name_passport.value or '',
                                      name_documents=self.name_documents.value or '')
        except ValueError as error:
            self.names_msg.clear()
            with self.names_msg:
                alert(str(error))
            return
        self.names_dialog.close()
        toast('Names saved')
        self.refresh_all()


def page(shell: AppShell, tab: str = 'all') -> None:
    DocumentsPage(shell, tab).build()
