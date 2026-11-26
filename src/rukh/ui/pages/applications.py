"""Applications: a private board of jobs and internships, with the next step for each. Rukh never applies for anyone."""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from nicegui import ui

from rukh.services import admin, matching
from rukh.services import applications as service
from rukh.services.catalog import get_catalog
from rukh.ui.components import (
    alert,
    area,
    box,
    button,
    error_toast,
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

SUBTITLE = ('Track every job and internship you apply for, with the next step for each. Rukh never applies or '
            'contacts employers for you.')
DOTS = {'saved': '', 'applied': 'rz-dot--blue', 'interview': 'rz-dot--indigo', 'offer': 'rz-dot--green',
        'closed': ''}
EMPTY = {
    'saved': 'Save roles you want to apply for. Add one with Add application.',
    'applied': 'Nothing applied for yet.',
    'interview': 'Interviews you are invited to appear here.',
    'offer': 'Offers you receive appear here.',
    'closed': 'Applications you close appear here.',
}
MORE_SVG = ('<svg width="17" height="17" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false">'
            '<circle cx="6" cy="12" r="1.6"></circle><circle cx="12" cy="12" r="1.6"></circle>'
            '<circle cx="18" cy="12" r="1.6"></circle></svg>')


def day_label(value: date | datetime | None) -> str:
    """'20 Sep', with the year added when it is not this year."""
    if value is None:
        return ''
    day = value.date() if isinstance(value, datetime) else value
    label = f'{day.day} {day.strftime("%b")}'
    return label if day.year == service.today().year else f'{label} {day.year}'


def date_line(item: service.Application) -> str:
    if item.stage == 'saved':
        return f'Saved {day_label(item.created_at)}'
    if item.stage == 'closed':
        return f'Closed {day_label(item.updated_at)}'
    return f'Applied {day_label(item.applied_on)}' if item.applied_on else f'Added {day_label(item.created_at)}'


def when_line(item: service.Application, today: date) -> str:
    if item.next_date is None:
        return ''
    if item.due(today):
        return 'Due today' if item.next_date == today else f'Due since {day_label(item.next_date)}'
    if item.stage == 'interview':
        return f'On {day_label(item.next_date)}'
    return f'By {day_label(item.next_date)}'


class ApplicationsPage:
    def __init__(self, shell: AppShell) -> None:
        self.shell = shell
        self.user_id = shell.user_id
        self.editing: int | None = None
        self.deleting: int | None = None
        catalog = get_catalog()
        self.careers: dict[str, str] = {'': 'Not linked to a career'}
        self.careers.update({o.key: o.title for o in sorted(catalog.occupation_list(), key=lambda o: o.title.lower())})

    def build(self) -> None:
        ui.page_title('Applications · Rukh')
        self._dialogs()
        with box('rz-page'):
            with page_header('Applications', SUBTITLE):
                button('Add Application', lambda: self.open_dialog(None), icon_name='plus').mark('add-application')
            self.content()
            text('Only you can see this board. Match scores come from your profile; they are guidance, not a '
                 'promise of an offer.', 'rz-caption rz-in rz-d3', 'p')

    # Board

    def _match_scores(self, items: list[service.Application]) -> dict[str, int]:
        keys = {a.occupation_key for a in items if a.occupation_key}
        if not keys:
            return {}
        ranking = matching.rank_for_user(self.user_id)
        if not ranking.ready:
            return {}
        scores: dict[str, int] = {}
        for key in keys:
            found = ranking.find(key)
            if found is not None:
                scores[key] = found[1].rounded
        return scores

    @ui.refreshable_method
    def content(self) -> None:
        items = service.list_applications(self.user_id)
        today = service.today()
        stats = service.stats(self.user_id, today)
        tiles = (
            ('applications', 'rz-box--blue', stats.active,
             'Active application' if stats.active == 1 else 'Active applications', 'stat-active'),
            ('clock', 'rz-app-box--grey', stats.waiting, 'Waiting for a reply', 'stat-waiting'),
            ('interview', 'rz-box--indigo', stats.interviews, 'Interview' if stats.interviews == 1 else 'Interviews',
             'stat-interviews'),
            ('calendar', 'rz-box--royal', stats.follow_up_due, 'Follow-up due', 'stat-due'),
        )
        with box('rz-app-stats rz-in rz-d1', 'ul').props('aria-label="Summary"'):
            for name, tone, value, label, mark in tiles:
                with box('rz-card rz-app-stat', 'li').mark(mark):
                    with box(f'rz-item__box {tone}', 'span'):
                        icon(name, 17, 1.8)
                    with box('rz-col rz-gap-2'):
                        text(str(value), 'rz-num rz-app-stat__num')
                        text(label, 'rz-caption')
        scores = self._match_scores(items)
        lanes: dict[str, list[service.Application]] = {stage: [] for stage in service.STAGES}
        for item in items:
            lanes.setdefault(item.stage, []).append(item)
        with box('rz-board rz-app-board rz-in rz-d2').props('aria-label="Applications board"'):
            for stage in service.STAGES:
                lane = lanes[stage]
                label = service.STAGE_LABELS[stage]
                with box('rz-lane rz-app-lane', 'section').props(f'aria-label="{attr(label)}"'):
                    with box('rz-lane__head'):
                        with box('rz-row rz-gap-8'):
                            box(f'rz-dot {DOTS[stage]}'.strip(), 'span')
                            text(label, 'rz-app-lane__title', 'h2')
                        text(str(len(lane)), 'rz-caption rz-num').props(
                            f'aria-label="{attr(len(lane))} application{"s" if len(lane) != 1 else ""}"')
                    if not lane:
                        text(EMPTY[stage], 'rz-app-empty', 'p')
                    for item in lane:
                        self._card(item, scores.get(item.occupation_key), today)

    def _card(self, item: service.Application, score: int | None, today: date) -> None:
        where = f' at {item.organisation}' if item.organisation else ''
        with box('rz-job rz-app-job', 'article').props(f'aria-label="{attr(item.role)}{attr(where)}"'):
            with box('rz-app-job__top'):
                text(item.role, 'rz-app-job__role', 'h3')
                self._menu(item)
            if item.organisation:
                text(item.organisation, 'rz-caption')
            with box('rz-app-job__meta'):
                text(date_line(item), 'rz-app-job__date')
                if score is not None:
                    text(f'Match {score}', 'rz-pill rz-pill--blue rz-num').props(
                        f'title="Match Score for {attr(self.careers.get(item.occupation_key, "this career"))}"')
            if item.next_step or item.next_date:
                due = item.due(today)
                with box('rz-app-next' + (' is-due' if due else '')):
                    if due:
                        icon('clock', 13, 2.2)
                    with box('rz-col rz-gap-2'):
                        if item.next_step:
                            text(item.next_step, 'rz-app-next__step')
                        when = when_line(item, today)
                        if when:
                            text(when, 'rz-app-next__when')
            helper = self._helper(item)
            if item.link or helper or item.next_stage:
                with box('rz-app-job__foot'):
                    if item.link:
                        with ui.link(target=item.link, new_tab=True).classes('rz-link rz-app-job__post').props(
                                'rel="noopener noreferrer"'):
                            text('Job post')
                            icon('external', 12, 2.2)
                            text(' (opens in a new tab)', 'rz-sr')
                    if helper:
                        link(helper[0], helper[1], 'rz-link rz-app-job__action')
                    if item.next_stage:
                        nxt = service.STAGE_LABELS[item.next_stage]
                        text_button(f'Move to {nxt}', lambda _, i=item.id: self.advance(i),
                                    'rz-link rz-app-job__action rz-app-job__move').props(
                            f'aria-label="Move {attr(item.role)} to {attr(nxt)}"').mark(f'move-{item.id}')

    @staticmethod
    def _helper(item: service.Application) -> tuple[str, str] | None:
        if item.stage == 'saved':
            return 'ATS Check', '/ats'
        if item.stage == 'interview':
            return 'Interview Room', '/interview'
        return None

    def _menu(self, item: service.Application) -> None:
        trigger = ui.element('button').classes('rz-icon-btn rz-app-job__more').props(
            f'type=button aria-label="More actions for {attr(item.role)}" aria-haspopup=menu').mark(f'more-{item.id}')
        with trigger:
            ui.html(MORE_SVG, sanitize=False, tag='span').classes('rz-ico')
            with ui.menu().props('anchor="bottom right" self="top right"').classes('rz-app-menu'):
                ui.menu_item('Edit', lambda _, i=item.id: self.open_dialog(i)).mark(f'edit-{item.id}')
                if item.stage == 'closed':
                    ui.menu_item('Reopen', lambda _, i=item.id: self.reopen(i)).mark(f'reopen-{item.id}')
                else:
                    ui.menu_item('Close', lambda _, i=item.id: self.close(i)).mark(f'close-{item.id}')
                ui.menu_item('Delete…', lambda _, i=item.id: self.ask_delete(i)).classes(
                    'rz-app-menu__danger').mark(f'delete-{item.id}')

    # Actions

    def advance(self, application_id: int) -> None:
        try:
            item = service.advance(self.user_id, application_id)
        except service.ApplicationError as error:
            error_toast(str(error))
            return
        toast(f'Moved to {item.stage_label}')
        self.content.refresh()

    def close(self, application_id: int) -> None:
        try:
            service.close(self.user_id, application_id)
        except service.ApplicationError as error:
            error_toast(str(error))
            return
        toast('Moved to Closed')
        self.content.refresh()

    def reopen(self, application_id: int) -> None:
        try:
            item = service.reopen(self.user_id, application_id)
        except service.ApplicationError as error:
            error_toast(str(error))
            return
        toast(f'Moved back to {item.stage_label}')
        self.content.refresh()

    def ask_delete(self, application_id: int) -> None:
        item = service.get(self.user_id, application_id)
        if item is None:
            return
        self.deleting = application_id
        where = f' at {item.organisation}' if item.organisation else ''
        self.delete_text.set_text(f'{item.role}{where} is removed from your board. You can’t undo this.')
        self.confirm.open()

    def delete(self) -> None:
        if self.deleting is not None and service.delete(self.user_id, self.deleting):
            toast('Application deleted')
        self.deleting = None
        self.confirm.close()
        self.content.refresh()

    # Add and edit dialog

    def _input(self, label: str, key: str, placeholder: str = '', *, kind: str = '', limit: int = 0) -> ui.input:
        with box('rz-col rz-gap-6'):
            text(label, 'rz-label', 'label').props(f'for=rz-app-{key}')
            element = field(placeholder=placeholder).props(f'for=rz-app-{key}').mark(f'app-{key}')
            if kind:
                element.props(f'type={kind}')
            if limit:
                element.props(f'maxlength={limit}')
        return element

    def _dialogs(self) -> None:
        with ui.dialog() as self.dialog, box('rz-sheet rz-app-sheet'):
            self.dialog_title = text('Add Application', 'rz-sheet__title', 'h2')
            with box('rz-form-grid'):
                self.f_role = self._input('Role', 'role', 'Type the role', limit=160)
                self.f_org = self._input('Organisation', 'org', 'Type the name and city', limit=160)
            self.f_link = self._input('Link to the job post (optional)', 'link', 'https://', kind='url', limit=500)
            with box('rz-form-grid'):
                with box('rz-col rz-gap-6'):
                    text('Career (optional)', 'rz-label')
                    self.f_career = select(self.careers, '', label='Career').props(
                        'use-input input-debounce=0 fill-input hide-selected').mark('app-career')
                with box('rz-col rz-gap-6'):
                    text('Stage', 'rz-label')
                    self.f_stage = select(dict(service.STAGE_LABELS), 'saved', label='Stage').mark('app-stage')
                self.f_applied = self._input('Applied on', 'applied', kind='date')
                self.f_next_date = self._input('Next step date', 'next-date', kind='date')
            self.f_next = self._input('Next step', 'next', 'Type the next step', limit=200)
            with box('rz-col rz-gap-6'):
                text('Notes', 'rz-label', 'label').props('for=rz-app-notes')
                self.f_notes = area(placeholder='Type your notes').props(
                    'for=rz-app-notes maxlength=1000').mark('app-notes')
            self.dialog_msg = box('rz-col')
            with box('rz-sheet__actions'):
                button('Cancel', self.dialog.close, variant='secondary')
                button('Save', self.save).mark('app-save')

        with ui.dialog() as self.confirm, box('rz-sheet rz-sheet--small').props('role=alertdialog'):
            with box('rz-item__box rz-app-box--danger', 'span'):
                icon('trash', 18, 1.9)
            text('Delete this application?', '', 'h2').style('font-size: 15px; font-weight: 700; margin-top: 6px')
            self.delete_text = text('', 'rz-note', 'p')
            with box().style('display: grid; grid-template-columns: 1fr 1fr; gap: 8px; width: 100%; margin-top: 12px'):
                button('Cancel', self.confirm.close, variant='secondary', size='sm')
                button('Delete', self.delete, variant='danger', size='sm').mark('confirm-delete-application')

    def open_dialog(self, application_id: int | None) -> None:
        item = service.get(self.user_id, application_id) if application_id is not None else None
        self.editing = item.id if item else None
        self.dialog_title.set_text('Edit Application' if item else 'Add Application')
        self.f_role.value = item.role if item else ''
        self.f_org.value = item.organisation if item else ''
        self.f_link.value = item.link if item else ''
        self.f_career.value = item.occupation_key if item and item.occupation_key in self.careers else ''
        self.f_stage.value = item.stage if item else 'saved'
        self.f_applied.value = item.applied_on.isoformat() if item and item.applied_on else ''
        self.f_next.value = item.next_step if item else ''
        self.f_next_date.value = item.next_date.isoformat() if item and item.next_date else ''
        self.f_notes.value = item.notes if item else ''
        self.dialog_msg.clear()
        self.dialog.open()

    def save(self) -> None:
        role, org, link_value = self.f_role.value or '', self.f_org.value or '', self.f_link.value or ''
        career, stage = str(self.f_career.value or ''), str(self.f_stage.value or 'saved')
        applied, step, step_date = self.f_applied.value or None, self.f_next.value or '', self.f_next_date.value or None
        notes = self.f_notes.value or ''
        try:
            if self.editing is None:
                item = service.add(self.user_id, role=role, organisation=org, link=link_value, occupation_key=career,
                                   stage=stage, applied_on=applied, next_step=step, next_date=step_date, notes=notes)
                admin.record('applications.added')
            else:
                item = service.update(self.user_id, self.editing, role=role, organisation=org, link=link_value,
                                      occupation_key=career, stage=stage, applied_on=applied, next_step=step,
                                      next_date=step_date, notes=notes)
        except service.ApplicationError as error:
            self.dialog_msg.clear()
            with self.dialog_msg:
                alert(str(error))
            return
        self.dialog.close()
        toast(f'Added {item.role} to {item.stage_label}' if self.editing is None else 'Application saved')
        self.editing = None
        self.content.refresh()


def page(shell: AppShell) -> None:
    ApplicationsPage(shell).build()
