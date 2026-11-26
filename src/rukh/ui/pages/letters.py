"""SOP and Letters: a writing studio for statements of purpose and motivation letters, with checks on the words, and a
Referee Kit with a request message and a summary for each referee.

Rukh gives feedback on the person's own words. It never writes the statement or the reference letter, and it never
sends emails.
"""

from __future__ import annotations

import time
from datetime import date
from typing import TYPE_CHECKING, Any

from nicegui import ui

from rukh.services import admin, referees, scholarships, statements, vault
from rukh.services.statements import PART_BY_KEY, PART_KEYS, PARTS
from rukh.ui.components import (
    Segmented,
    alert,
    area,
    box,
    button,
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
)
from rukh.ui.safety import attr

if TYPE_CHECKING:
    from rukh.ui.shell import AppShell

TABS = (('sop', 'Statement of Purpose'), ('motivation', 'Motivation Letters'), ('referees', 'Referee Kit'))
KIND_NOUN = {'sop': 'statement of purpose', 'motivation': 'motivation letter'}
TONE_ICON = {'ok': 'check', 'warn': 'info', 'info': 'info'}
TONE_LABEL = {'ok': 'Looks good', 'warn': 'Needs a fix', 'info': 'Suggestion'}
PILL = {'green': 'rz-pill rz-pill--green', 'orange': 'rz-pill rz-pill--orange', 'blue': 'rz-pill rz-pill--blue'}
SAVE_AFTER = 1.0
RECORD_EVERY = 60.0


class LettersPage:
    def __init__(self, shell: AppShell, tab: str = 'sop', draft: str = '') -> None:
        self.shell = shell
        self.user_id = shell.user_id
        self.tab = tab if tab in dict(TABS) else 'sop'
        self.current: dict[str, int | None] = {'sop': None, 'motivation': None}
        if draft.isdigit():
            found = statements.get(self.user_id, int(draft))
            if found is not None:
                self.current[found.kind] = found.id
                if tab not in dict(TABS):
                    self.tab = found.kind
        self.part = 'goal'
        self.part_for: dict[int, str] = {}
        self._pending: str | None = None
        self._edited = 0.0
        self._recorded = 0.0
        self.ref_id: int | None = None
        self.editing_ref: int | None = None
        self.deleting_ref: int | None = None
        self.textarea: ui.textarea | None = None
        self.count_label: Any = None
        self.saved_label: Any = None

    # Page

    def build(self) -> None:
        ui.page_title('SOP and Letters · Rukh')
        with box('rz-page'):
            with page_header('SOP and Letters', 'Write your statements in your own words with guided questions and '
                                                'checks. Ask referees for letters with a ready kit.') as head:
                head.classes('rz-let-head')
                self.tabs = Segmented(TABS, self.tab, self._set_tab, label='Section', cls='rz-let-tabs')
            self.body()
        self._dialogs()
        ui.timer(0.6, self._autosave)

    def _set_tab(self, key: str) -> None:
        self._flush()
        self.tab = key
        ui.navigate.history.replace(f'/letters?tab={key}')
        self.body.refresh()

    @ui.refreshable_method
    def body(self) -> None:
        if self.tab == 'referees':
            self.kit()
        else:
            self.studio()

    # Writing studio

    @property
    def kind(self) -> str:
        return self.tab if self.tab in statements.KINDS else 'sop'

    def _draft(self) -> statements.Draft | None:
        drafts = statements.drafts(self.user_id, self.kind)
        if not drafts:
            return None
        chosen = next((d for d in drafts if d.id == self.current[self.kind]), None)
        if chosen is None:
            chosen = max(drafts, key=lambda d: (d.updated_at is not None, d.updated_at or 0, d.id))
            self.current[self.kind] = chosen.id
        if chosen.id not in self.part_for:
            self.part_for[chosen.id] = next((k for k in PART_KEYS if not chosen.written(k)), 'goal')
        self.part = self.part_for[chosen.id]
        return chosen

    def studio(self) -> None:
        draft = self._draft()
        if draft is None:
            self.empty_studio()
            return
        with box('rz-let-studio rz-in rz-d1'):
            with box('rz-let-aside', 'aside').props('aria-label="Draft and parts"'):
                self.writing_for(draft)
                self.parts_nav()
            with box('rz-card rz-let-editor', 'section').props('aria-labelledby=rz-let-q'):
                self.editor()
            with box('rz-card rz-card--pad rz-let-checks', 'aside').props('aria-labelledby=rz-let-checks'):
                self.checks()

    def empty_studio(self) -> None:
        noun = KIND_NOUN[self.kind]
        saved = scholarships.saved(self.user_id)
        with box('rz-card rz-let-empty rz-in rz-d1', 'section').props('aria-labelledby=rz-let-empty'):
            with box('rz-empty__icon'):
                icon('letters', 26, 1.8)
            text(f'Write your first {noun}', 'rz-h2', 'h2').props('id=rz-let-empty')
            text('Rukh guides you through five parts with a question and prompts for each, and checks your words as '
                 'you write. You write every sentence yourself.', 'rz-note', 'p').classes('rz-let-empty__text')
            button(f'New {noun}', self._open_new, icon_name='plus').mark('new-statement')
            if not saved:
                with box('rz-row rz-gap-4 rz-row--wrap rz-let-empty__hint'):
                    text('Save a scholarship first to write for it, or type a programme name.', 'rz-caption')
                    link('Find scholarships', '/scholarships').classes('rz-let-small-link')

    def writing_for(self, draft: statements.Draft) -> None:
        drafts = statements.drafts(self.user_id, self.kind)
        with box('rz-card rz-card--pad rz-let-for', 'section').props('aria-label="Writing for"'):
            text('Writing for', 'rz-overline', 'label').props('for=rz-let-draft')
            options = {d.id: d.title for d in drafts}
            select(options, draft.id, self._pick_draft, label='Writing for', cls='rz-let-draft').props(
                'for=rz-let-draft').mark('draft-select')
            programme = draft.programme
            if programme is not None:
                text(f'{programme.country} · usually {programme.months}' if programme.months else programme.country,
                     'rz-caption')
            with box('rz-let-limit'):
                text('Word limit', 'rz-let-limit__label', 'label').props('for=rz-let-limit')
                self.limit_field = field(value=str(draft.word_limit)).classes('rz-field--mini rz-let-limit__field') \
                    .props('for=rz-let-limit type=number inputmode=numeric min=100 max=5000').mark('word-limit')
                self.limit_field.on('blur', self._save_limit)
                self.limit_field.on('keydown.enter', self._save_limit)
                text('words', 'rz-caption')
            text('Use the limit on the programme’s form.', 'rz-caption')
            with box('rz-let-for__actions'):
                button('New', self._open_new, variant='secondary', size='sm').mark('new-statement')
                button('Rename', self._open_rename, variant='secondary', size='sm').mark('rename-statement')
                button('Delete', self._open_delete, variant='danger-text', size='sm').mark('delete-statement')

    def _pick_draft(self, e: Any) -> None:
        self._flush()
        if isinstance(e.value, int):
            self.current[self.kind] = e.value
            ui.navigate.history.replace(f'/letters?tab={self.kind}&draft={e.value}')
        self.body.refresh()

    def _save_limit(self) -> None:
        draft = self._draft()
        if draft is None or str(draft.word_limit) == str(self.limit_field.value or '').strip():
            return
        try:
            statements.set_word_limit(self.user_id, draft.id, self.limit_field.value)
        except statements.StatementError as error:
            error_toast(str(error))
            self.limit_field.value = str(draft.word_limit)
            return
        toast('Word limit saved')
        self.checks.refresh()

    @ui.refreshable_method
    def parts_nav(self) -> None:
        draft = self._draft()
        if draft is None:
            return
        with box('rz-card rz-let-parts', 'nav').props('aria-label=Parts'):
            with box('rz-let-parts__title'):
                text('Parts', 'rz-overline')
                text(f'{draft.parts_written} of {len(PARTS)} written', 'rz-caption rz-num').mark('parts-written')
            for spec in PARTS:
                words = draft.part_words(spec.key)
                on = spec.key == self.part
                done = draft.written(spec.key)
                tick = 'rz-let-tick rz-let-tick--ok' if done else ('rz-let-tick rz-let-tick--on' if words else
                                                                    'rz-let-tick')
                meta = f'{words} word{"s" if words != 1 else ""}' if words else 'Not started'
                if on and words and not done:
                    meta += ' · writing'
                state = 'written' if done else ('started' if words else 'not started')
                item = ui.element('button').classes('rz-let-part').props(
                    f'type=button aria-current={"step" if on else "false"} '
                    f'aria-label="Part {attr(spec.number)}, {attr(spec.title)}, {attr(state)}"').mark(
                    f'part-{spec.key}')
                item.on('click', lambda _, k=spec.key: self._go(k))
                with item:
                    with box(tick, 'span'):
                        icon('check', 11, 3.2)
                    with box('rz-col rz-gap-2 rz-grow', 'span'):
                        text(spec.title, 'rz-let-part__title')
                        text(meta, 'rz-caption rz-num')

    @ui.refreshable_method
    def editor(self) -> None:
        draft = self._draft()
        if draft is None:
            return
        spec = PART_BY_KEY[self.part]
        with box('rz-let-q'):
            text(f'Part {spec.number} of {len(PARTS)}', 'rz-let-q__step')
            text(spec.question, 'rz-h2', 'h2').props('id=rz-let-q')
            with box('rz-let-q__prompts', 'ul'):
                for prompt in spec.prompts:
                    text(prompt, '', 'li')
        value = draft.parts.get(spec.key, '')
        self.textarea = area(value=value, placeholder='Type your answer') \
            .classes('rz-let-area').props(f'maxlength={statements.MAX_PART_CHARS} aria-labelledby=rz-let-q '
                                          'spellcheck=true').mark('part-text')
        self.textarea.on_value_change(self._typed)
        self.textarea.on('blur', self._flush)
        with box('rz-let-editor__foot'):
            with box('rz-row rz-gap-4 rz-let-editor__status'):
                words = statements.word_count(value)
                self.count_label = text(f'{words} word{"s" if words != 1 else ""} in this part', 'rz-caption rz-num')
                text('·', 'rz-caption').props('aria-hidden=true')
                self.saved_label = text('Saved' if value else 'Saves as you type', 'rz-caption').props(
                    'aria-live=polite')
            with box('rz-row rz-gap-8'):
                index = PART_KEYS.index(self.part)
                button('Previous Part', lambda: self._go(PART_KEYS[index - 1]), variant='secondary', size='sm',
                       disabled=index == 0).mark('prev-part')
                if index < len(PART_KEYS) - 1:
                    button('Next Part', lambda: self._go(PART_KEYS[index + 1]), size='sm').mark('next-part')
                else:
                    button('Done', self._finish_parts, size='sm').mark('next-part')

    def _typed(self, e: Any) -> None:
        value = e.value or ''
        self._pending = value
        self._edited = time.monotonic()
        words = statements.word_count(value)
        if self.count_label is not None:
            self.count_label.text = f'{words} word{"s" if words != 1 else ""} in this part'
        if self.saved_label is not None:
            self.saved_label.text = 'Saving'

    def _autosave(self) -> None:
        if self._pending is not None and time.monotonic() - self._edited >= SAVE_AFTER:
            self._flush()

    def _flush(self) -> None:
        if self._pending is None:
            return
        value, self._pending = self._pending, None
        draft_id = self.current.get(self.kind)
        if draft_id is None or self.tab not in statements.KINDS:
            return
        try:
            statements.save_part(self.user_id, draft_id, self.part, value)
        except statements.StatementError as error:
            error_toast(str(error))
            return
        now = time.monotonic()
        if now - self._recorded >= RECORD_EVERY:
            admin.record('statements.checked')
            self._recorded = now
        if self.saved_label is not None:
            self.saved_label.text = 'Saved just now'
        self.parts_nav.refresh()
        self.checks.refresh()

    def _go(self, key: str) -> None:
        self._flush()
        draft_id = self.current.get(self.kind)
        if draft_id is not None:
            self.part_for[draft_id] = key
        self.part = key
        self.parts_nav.refresh()
        self.editor.refresh()

    def _finish_parts(self) -> None:
        self._flush()
        draft = self._draft()
        if draft is None:
            return
        missing = [p for p in PARTS if not draft.written(p.key)]
        if missing:
            self._go(missing[0].key)
            toast(f'Part {missing[0].number}, {missing[0].title}, still needs a few more words')
        else:
            toast('All five parts are written. Read the checks, then mark it as final.')

    @ui.refreshable_method
    def checks(self) -> None:
        draft = self._draft()
        if draft is None:
            return
        total, limit = draft.words, draft.word_limit
        with box('rz-sec-head'):
            text('Checks', 'rz-h2', 'h2').props('id=rz-let-checks')
            text(f'{total} of {limit} words', 'rz-caption rz-num').mark('word-total')
        track(min(100.0, 100 * total / limit) if limit else 0, 'rz-fill--orange' if total > limit else '',
              label=f'{total} of {limit} words')
        with box('rz-let-checklist', 'ul'):
            for item in statements.check(draft):
                with box(f'rz-let-check rz-let-check--{item.tone}', 'li'):
                    with box(f'rz-let-tick rz-let-tick--{item.tone}', 'span').props(
                            f'role=img aria-label="{attr(TONE_LABEL[item.tone])}"'):
                        icon(TONE_ICON[item.tone], 11, 3.2, 'rz-flip' if item.tone == 'warn' else '')
                    with box('rz-col rz-gap-2'):
                        text(item.title, 'rz-let-check__title')
                        text(item.text, 'rz-note')
        box('rz-sep', 'span')
        self.final_actions(draft)
        text('Rukh gives feedback on your words. It never writes the statement for you, because programmes expect '
             'your own work.', 'rz-caption', 'p')

    def final_actions(self, draft: statements.Draft) -> None:
        row = vault.overview(self.user_id).row(self.kind)
        final = row is not None and row.status == 'ready'
        with box('rz-let-final'):
            if final:
                with box('rz-row rz-gap-8 rz-row--wrap'):
                    with box('rz-pill rz-pill--green', 'span'):
                        icon('check', 12, 3)
                        text('Marked as final')
                    text_button('Undo', self._unmark).mark('unmark-final')
            else:
                button('Mark as Final', self._mark_final, variant='tinted', size='sm', icon_name='check').mark(
                    'mark-final')
            with box('rz-row rz-gap-16 rz-row--wrap'):
                self._link_action('Copy text', 'copy', self._copy).mark('copy-text')
                self._link_action('Download as Word', 'download', self._download).mark('download-docx')

    @staticmethod
    def _link_action(label: str, icon_name: str, handler: Any) -> ui.element:
        element = ui.element('button').classes('rz-link rz-link--icon rz-let-action').props('type=button')
        element.on('click', handler)
        with element:
            text(label)
            icon(icon_name, 14, 2)
        return element

    def _mark_final(self) -> None:
        self._flush()
        draft = self._draft()
        if draft is None:
            return
        vault.set_status(self.user_id, self.kind, 'ready')
        warns = sum(1 for c in statements.check(draft) if c.tone == 'warn')
        note = f' {warns} check{"s" if warns != 1 else ""} still need a fix.' if warns else ''
        toast(f'Your {KIND_NOUN[self.kind]} is marked as final in Documents.{note}')
        self.checks.refresh()

    def _unmark(self) -> None:
        vault.set_status(self.user_id, self.kind, 'draft')
        toast('Marked as a draft again')
        self.checks.refresh()

    def _copy(self) -> None:
        self._flush()
        draft = self._draft()
        if draft is None:
            return
        content = statements.plain_text(draft)
        if not content:
            error_toast('Nothing to copy yet. Write a part first.')
            return
        ui.clipboard.write(content)
        toast('Statement copied')

    def _download(self) -> None:
        self._flush()
        draft = self._draft()
        if draft is None:
            return
        user = self.shell.user
        data = statements.to_docx(draft, '' if user.is_guest else user.name)
        name = statements.filename(draft, 'docx')
        ui.download.content(data, name, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')
        toast(f'Downloading {name}')

    # Dialogs for drafts

    def _dialogs(self) -> None:
        with ui.dialog() as self.new_dialog, box('rz-sheet'):
            self.new_title = text('New statement', 'rz-sheet__title', 'h2')
            text('Write one statement for each programme, because part 4 should be different each time.', 'rz-note',
                 'p')
            with box('rz-col rz-gap-6'):
                text('For', 'rz-label', 'label').props('for=rz-let-new-for')
                self.new_for = select({'': 'Another programme'}, '', self._new_for_changed,
                                      label='Saved scholarship').props('for=rz-let-new-for').mark('new-for')
            with box('rz-col rz-gap-6'):
                text('Programme name', 'rz-label', 'label').props('for=rz-let-new-name')
                self.new_name = field(placeholder='Type the programme name') \
                    .props('for=rz-let-new-name maxlength=160').mark('new-name')
            with box('rz-col rz-gap-6'):
                text('Word limit', 'rz-label', 'label').props('for=rz-let-new-limit')
                with box('rz-row rz-gap-8'):
                    self.new_limit = field(value='800').classes('rz-let-new-limit').props(
                        'for=rz-let-new-limit type=number inputmode=numeric min=100 max=5000').mark('new-limit')
                    text('words. Use the limit on the programme’s form.', 'rz-caption')
            self.new_msg = box('rz-col')
            with box('rz-sheet__actions'):
                button('Cancel', self.new_dialog.close, variant='secondary')
                button('Create', self._create).mark('create-statement')
        with ui.dialog() as self.rename_dialog, box('rz-sheet'):
            text('Rename Draft', 'rz-sheet__title', 'h2')
            with box('rz-col rz-gap-6'):
                text('Name', 'rz-label', 'label').props('for=rz-let-rename')
                self.rename_field = field().props('for=rz-let-rename maxlength=160').mark('rename-field')
                self.rename_field.on('keydown.enter', self._rename)
            with box('rz-sheet__actions'):
                button('Cancel', self.rename_dialog.close, variant='secondary')
                button('Save', self._rename).mark('rename-save')
        with ui.dialog() as self.delete_dialog, box('rz-sheet rz-sheet--small'):
            text('Delete this draft?', 'rz-sheet__title', 'h2')
            self.delete_text = text('', 'rz-note', 'p')
            with box('rz-sheet__actions').style('justify-content: center'):
                button('Cancel', self.delete_dialog.close, variant='secondary')
                button('Delete', self._delete, variant='danger').mark('confirm-delete')
        with ui.dialog() as self.ref_dialog, box('rz-sheet'):
            self.ref_title = text('Add Referee', 'rz-sheet__title', 'h2')
            with box('rz-col rz-gap-6'):
                text('Name', 'rz-label', 'label').props('for=rz-let-r-name')
                self.r_name = field(placeholder='Type their name').props(
                    'for=rz-let-r-name maxlength=120').mark('ref-name')
            with box('rz-col rz-gap-6'):
                text('Role', 'rz-label', 'label').props('for=rz-let-r-role')
                self.r_role = field(placeholder='Type their role').props(
                    'for=rz-let-r-role maxlength=160').mark('ref-role')
            with box('rz-col rz-gap-6'):
                text('How they know your work', 'rz-label', 'label').props('for=rz-let-r-rel')
                self.r_rel = field(placeholder='Type how they know you').props(
                    'for=rz-let-r-rel maxlength=160').mark('ref-relation')
                text('Write it so it follows “You”, as it goes into the request message.', 'rz-caption')
            with box('rz-col rz-gap-6'):
                text('Date you asked', 'rz-label', 'label').props('for=rz-let-r-date')
                self.r_date = field().classes('rz-let-date').props('for=rz-let-r-date type=date').mark('ref-date')
            self.ref_msg = box('rz-col')
            with box('rz-sheet__actions'):
                button('Cancel', self.ref_dialog.close, variant='secondary')
                self.ref_save = button('Add Referee', self._save_referee).mark('ref-save')
        with ui.dialog() as self.ref_delete_dialog, box('rz-sheet rz-sheet--small'):
            text('Remove this referee?', 'rz-sheet__title', 'h2')
            self.ref_delete_text = text('', 'rz-note', 'p')
            with box('rz-sheet__actions').style('justify-content: center'):
                button('Cancel', self.ref_delete_dialog.close, variant='secondary')
                button('Remove', self._delete_referee, variant='danger').mark('confirm-remove-referee')

    def _open_new(self) -> None:
        self._flush()
        noun = KIND_NOUN[self.kind]
        self.new_title.text = f'New {noun}'
        saved = scholarships.saved(self.user_id)
        options: dict[str, str] = {}
        for key in saved:
            programme = scholarships.get(key)
            if programme is not None:
                options[key] = programme.name
        options[''] = 'Another programme'
        taken = {d.scholarship_key for d in statements.drafts(self.user_id, self.kind)}
        first = next((k for k in options if k and k not in taken), '')
        self.new_for.set_options(options, value=first)
        self.new_name.value = options[first] if first else ''
        self.new_limit.value = str(statements.DEFAULT_LIMITS[self.kind])
        self.new_msg.clear()
        self.new_dialog.open()

    def _new_for_changed(self, e: Any) -> None:
        key = e.value or ''
        programme = scholarships.get(key) if key else None
        self.new_name.value = programme.name if programme else ''

    def _create(self) -> None:
        self.new_msg.clear()
        try:
            draft = statements.create(self.user_id, self.kind, scholarship_key=self.new_for.value or '',
                                      title=self.new_name.value or '', word_limit=self.new_limit.value or None)
        except statements.StatementError as error:
            with self.new_msg:
                alert(str(error))
            return
        self.current[self.kind] = draft.id
        self.part_for[draft.id] = 'goal'
        self.new_dialog.close()
        ui.navigate.history.replace(f'/letters?tab={self.kind}&draft={draft.id}')
        toast(f'New {KIND_NOUN[self.kind]} for {draft.title}')
        self.body.refresh()

    def _open_rename(self) -> None:
        draft = self._draft()
        if draft is None:
            return
        self.rename_field.value = draft.title
        self.rename_dialog.open()

    def _rename(self) -> None:
        draft_id = self.current.get(self.kind)
        if draft_id is None:
            return
        try:
            statements.rename(self.user_id, draft_id, self.rename_field.value or '')
        except statements.StatementError as error:
            error_toast(str(error))
            return
        self.rename_dialog.close()
        toast('Draft renamed')
        self.body.refresh()

    def _open_delete(self) -> None:
        self._flush()
        draft = self._draft()
        if draft is None:
            return
        self.delete_text.text = (f'“{draft.title}” and all five parts will be removed. This cannot be undone. '
                                 'Copy or download it first if you want to keep it.')
        self.delete_dialog.open()

    def _delete(self) -> None:
        draft_id = self.current.get(self.kind)
        if draft_id is None:
            return
        try:
            statements.delete(self.user_id, draft_id)
        except statements.StatementError as error:
            error_toast(str(error))
            return
        self.current[self.kind] = None
        self.delete_dialog.close()
        ui.navigate.history.replace(f'/letters?tab={self.kind}')
        toast('Draft deleted')
        self.body.refresh()

    # Referee Kit

    def kit(self) -> None:
        people = referees.list_referees(self.user_id)
        if people and not any(r.id == self.ref_id for r in people):
            self.ref_id = people[0].id
        chosen = next((r for r in people if r.id == self.ref_id), None)
        with box('rz-let-kit rz-in rz-d1'):
            with box('rz-card rz-card--pad rz-let-refs', 'section').props('aria-labelledby=rz-let-refs'):
                with box('rz-sec-head rz-sec-head--center'):
                    text('Your referees', 'rz-h2', 'h2').props('id=rz-let-refs')
                    button('Add', self._open_add_referee, variant='tinted', size='sm', icon_name='plus').mark(
                        'add-referee')
                if not people:
                    text('Add the teachers or employers you will ask.', 'rz-note', 'p')
                for person in people:
                    self.referee_card(person, person.id == self.ref_id)
                text('Ask at least six weeks before your first deadline. Most programmes want two letters from '
                     'teachers or employers who know your work.', 'rz-caption', 'p')
            with box('rz-card rz-card--pad rz-let-msg', 'section').props('aria-labelledby=rz-let-msg'):
                self.message(chosen)
            with box('rz-card rz-card--pad rz-let-sum', 'section').props('aria-labelledby=rz-let-sum'):
                self.summary(chosen)

    def referee_card(self, person: referees.RefereeView, on: bool) -> None:
        label, tone = person.pill()
        with box('rz-let-ref' + (' is-on' if on else '')).mark(f'referee-{person.id}'):
            pick = ui.element('button').classes('rz-let-ref__pick').props(
                f'type=button aria-pressed={"true" if on else "false"} '
                f'aria-label="Show the message and summary for {attr(person.name)}"')
            pick.on('click', lambda _, i=person.id: self._pick_referee(i))
            with pick:
                text(person.initials, 'rz-avatar rz-let-ref__avatar').props('aria-hidden=true')
                with box('rz-col rz-gap-2 rz-grow', 'span'):
                    text(person.name, 'rz-let-ref__name')
                    if person.role:
                        text(person.role, 'rz-caption')
                text(label, PILL[tone])
            with box('rz-let-steps', 'ol').props(f'aria-label="Progress for {attr(person.name)}"'):
                for step in referees.steps(person):
                    current = step.key == person.status
                    with ui.element('li').classes('rz-let-step__li'):
                        item = ui.element('button').classes(f'rz-let-step is-{step.state}').props(
                            f'type=button aria-pressed={"true" if current else "false"} '
                            f'title="Set the status to {attr(step.label)}"').mark(f'step-{person.id}-{step.key}')
                        item.on('click', lambda _, i=person.id, k=step.key: self._set_step(i, k))
                        with item:
                            box('rz-let-step__dot', 'span')
                            text(step.text, 'rz-let-step__text')
            with box('rz-let-ref__actions'):
                if person.status != 'uploaded':
                    following = referees.STATUSES[person.step + 1]
                    caption = 'Mark as agreed' if following == 'agreed' else 'Mark letter as uploaded'
                    button(caption, lambda _, i=person.id: self._advance(i), variant='secondary', size='sm').mark(
                        f'advance-{person.id}')
                with box('rz-row rz-gap-2 rz-push'):
                    icon_button('edit', f'Edit {person.name}', lambda _, i=person.id: self._open_edit_referee(i),
                                'rz-icon-btn--sm')
                    icon_button('trash', f'Remove {person.name}', lambda _, i=person.id: self._open_delete_referee(i),
                                'rz-icon-btn--sm')

    def _pick_referee(self, referee_id: int) -> None:
        self.ref_id = referee_id
        self.body.refresh()

    def _set_step(self, referee_id: int, status: str) -> None:
        try:
            person = referees.set_status(self.user_id, referee_id, status)
        except referees.RefereeError as error:
            error_toast(str(error))
            return
        self.ref_id = referee_id
        toast(f'{person.name}: {referees.STEP_LABELS[status]}')
        self.body.refresh()

    def _advance(self, referee_id: int) -> None:
        try:
            person = referees.advance(self.user_id, referee_id)
        except referees.RefereeError as error:
            error_toast(str(error))
            return
        self.ref_id = referee_id
        done = referees.ready_count(self.user_id)
        extra = f' {done} of 2 letters uploaded.' if person.status == 'uploaded' else ''
        toast(f'{person.name}: {referees.STEP_LABELS[person.status]}.{extra}')
        self.body.refresh()

    def message(self, person: referees.RefereeView | None) -> None:
        with box('rz-sec-head'):
            text('Request message', 'rz-h2', 'h2').props('id=rz-let-msg')
            if person is not None:
                text(f'To {person.name}', 'rz-caption')
        if person is None:
            text('Add a referee to get a polite request message addressed to them, ready to copy into your own '
                 'email.', 'rz-note', 'p')
            return
        body = referees.request_message(self.user_id, person)
        with box('rz-let-paper', 'article').props('aria-label="Request message"').mark('request-message'):
            for paragraph in body.split('\n\n'):
                with box('rz-let-paper__p', 'p'):
                    lines = paragraph.split('\n')
                    for i, line in enumerate(lines):
                        text(line)
                        if i < len(lines) - 1:
                            ui.element('br')
        with box('rz-let-msg__foot'):
            text('Edit it in your own email before you send it. Rukh does not send emails for you.', 'rz-caption')
            button('Copy Message', lambda: self._copy_message(body), size='sm', icon_name='copy').mark(
                'copy-message')

    def _copy_message(self, body: str) -> None:
        ui.clipboard.write(body)
        toast('Message copied')

    def summary(self, person: referees.RefereeView | None) -> None:
        with box('rz-col rz-gap-2'):
            text('Summary for your referee', 'rz-h2', 'h2').props('id=rz-let-sum')
            text('Built from your profile. Download it as a one-page PDF.', 'rz-caption')
        with box('rz-dl rz-let-dl', 'dl').mark('referee-summary'):
            for label, value in referees.summary(self.user_id, person):
                text(label, '', 'dt')
                with box('', 'dd'):
                    text(value)
                    if value == 'Not added yet' and label == 'Final year project':
                        link('Add it in Resume', '/resume?section=projects').classes('rz-let-small-link')
                    elif value == 'Not added yet' and label in ('CGPA', 'Degree'):
                        link('Add it in Scholarships', '/scholarships').classes('rz-let-small-link')
                    elif value == 'Not added yet' and label == 'Top skills':
                        link('Add skills in Profile', '/profile').classes('rz-let-small-link')
        if person is None:
            text('Add a referee to note the points they may mention and download the summary.', 'rz-caption', 'p')
        else:
            with box('rz-col rz-gap-6'):
                text('Points they may mention', 'rz-label', 'label').props('for=rz-let-points')
                self.points = area(value=person.points, placeholder='Type one point on each line') \
                    .classes('rz-area--short').props('for=rz-let-points maxlength=1000').mark('ref-points')
                self.points.on('blur', lambda _, i=person.id: self._save_points(i))
            button('Download PDF', lambda _, i=person.id: self._summary_pdf(i), variant='secondary', size='sm',
                   icon_name='download').classes('rz-let-sum__pdf').mark('summary-pdf')
        box('rz-sep', 'span')
        with box('rz-let-never'):
            with box('rz-let-never__icon', 'span'):
                icon('shield', 14, 2)
            text('Rukh never writes the reference letter. Your referee writes it in their own words; this summary '
                 'only reminds them of your work.', 'rz-caption', 'p')

    def _save_points(self, referee_id: int) -> None:
        current = referees.get(self.user_id, referee_id)
        value = (self.points.value or '').strip()
        if current is None or current.points == value:
            return
        referees.set_points(self.user_id, referee_id, value)
        toast('Points saved')

    def _summary_pdf(self, referee_id: int) -> None:
        self._save_points(referee_id)
        person = referees.get(self.user_id, referee_id)
        if person is None:
            return
        pdf = referees.summary_pdf(self.user_id, referee_id)
        name = referees.pdf_filename(person)
        ui.download.content(pdf, name, 'application/pdf')
        toast(f'Downloading {name}')

    def _open_add_referee(self) -> None:
        self.editing_ref = None
        self.ref_title.text = 'Add Referee'
        self.ref_save.text = 'Add Referee'
        self.r_name.value = self.r_role.value = self.r_rel.value = ''
        self.r_date.value = date.today().isoformat()
        self.ref_msg.clear()
        self.ref_dialog.open()

    def _open_edit_referee(self, referee_id: int) -> None:
        person = referees.get(self.user_id, referee_id)
        if person is None:
            return
        self.editing_ref = referee_id
        self.ref_title.text = 'Edit Referee'
        self.ref_save.text = 'Save'
        self.r_name.value, self.r_role.value, self.r_rel.value = person.name, person.role, person.relation
        self.r_date.value = person.asked_on.isoformat() if person.asked_on else ''
        self.ref_msg.clear()
        self.ref_dialog.open()

    def _save_referee(self) -> None:
        self.ref_msg.clear()
        raw = (self.r_date.value or '').strip()
        try:
            asked = date.fromisoformat(raw) if raw else None
        except ValueError:
            with self.ref_msg:
                alert('Check the date you asked.')
            return
        try:
            if self.editing_ref is not None:
                person = referees.update(self.user_id, self.editing_ref, name=self.r_name.value or '',
                                         role=self.r_role.value or '', relation=self.r_rel.value or '',
                                         asked_on=asked)
                message = f'{person.name} updated'
            else:
                person = referees.add(self.user_id, self.r_name.value or '', self.r_role.value or '',
                                      self.r_rel.value or '', asked)
                admin.record('referees.added')
                message = f'{person.name} added'
        except referees.RefereeError as error:
            with self.ref_msg:
                alert(str(error))
            return
        self.ref_id = person.id
        self.ref_dialog.close()
        toast(message)
        self.body.refresh()

    def _open_delete_referee(self, referee_id: int) -> None:
        person = referees.get(self.user_id, referee_id)
        if person is None:
            return
        self.deleting_ref = referee_id
        self.ref_delete_text.text = f'{person.name} and their progress will be removed from your Referee Kit.'
        self.ref_delete_dialog.open()

    def _delete_referee(self) -> None:
        referee_id = self.deleting_ref
        if referee_id is None:
            return
        try:
            referees.delete(self.user_id, referee_id)
        except referees.RefereeError as error:
            error_toast(str(error))
            return
        self.ref_delete_dialog.close()
        if self.ref_id == referee_id:
            self.ref_id = None
        toast('Referee removed')
        self.body.refresh()


def page(shell: AppShell, tab: str = 'sop', draft: str = '') -> None:
    LettersPage(shell, tab, draft).build()
