"""Admin Console: overview, people, content, AI providers, the ranking model, reports and the audit log.

Administrators see accounts, counts and content. They never see a student's resume, documents, chats or test answers.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

from nicegui import ui

from rukh.config import get_settings
from rukh.domain.text import preview
from rukh.services import admin, providers
from rukh.services.catalog import get_catalog
from rukh.ui.components import (
    Checkbox,
    Segmented,
    Switch,
    alert,
    box,
    button,
    error_toast,
    field,
    icon,
    link,
    select,
    text,
    time_label,
    toast,
    track,
    when_label,
)
from rukh.ui.safety import attr

if TYPE_CHECKING:
    from rukh.ui.shell import AppShell

SECTIONS = {
    'overview': ('Overview', 'How Rukh is doing, and what needs your attention.'),
    'users': ('Users', 'Student, guest and admin accounts.'),
    'messages': ('Messages', 'Messages sent from the contact form on the About page.'),
    'feedback': ('Feedback', 'Votes and reports on Ask Rukh answers and career matches.'),
    'careers': ('Careers', 'The career catalogue students are matched against.'),
    'scholarships': ('Scholarships', 'Programmes shown in Study Abroad, written in Rukh’s own words.'),
    'resources': ('Learning Resources', 'Free courses and guides linked from every roadmap.'),
    'questions': ('Interview Questions', 'The question bank the Interview Room uses, and questions students reported.'),
    'providers': ('AI Providers', 'The order Ask Rukh and the Interview Room try providers in.'),
    'model': ('Ranking Model', 'How the Match Score is calculated, and how it is evaluated.'),
    'reports': ('Reports', 'Anonymous usage, so the team knows which features help most.'),
    'audit': ('Audit Log', 'Every admin change, with who made it and when.'),
}
KIND_LABELS = {'course': 'Course', 'docs': 'Guide', 'video': 'Videos', 'practice': 'Practice'}
METRICS = (('hit_at_3', 'Hit@3'), ('ndcg_at_5', 'NDCG@5'), ('mrr', 'MRR'))


def _stat(label: str, value: str, note: str) -> None:
    with box('rz-card rz-card--pad rz-kpi'):
        text(label, 'rz-note')
        text(value, 'rz-kpi__value rz-num')
        text(note, 'rz-caption')


AUDIT_TEXT = {
    'admin.granted': 'Gave admin role to {detail}', 'admin.removed': 'Removed admin role from {detail}',
    'resource.added': 'Added course {detail}', 'resource.updated': 'Updated course {detail}',
    'resource.activated': 'Showed course {detail}', 'resource.deactivated': 'Hid course {detail}',
    'resources.checked': 'Checked course links: {detail}', 'providers.order': 'Changed provider order: {detail}',
    'providers.checked': 'Checked AI providers', 'scholarship.checked': 'Marked {detail} as checked',
    'scholarship.flagged': 'Flagged scholarship {detail}', 'message.done': 'Answered a message',
    'message.new': 'Reopened a message', 'message.deleted': 'Deleted a message',
}


def _audit_text(action: str, detail: str) -> str:
    template = AUDIT_TEXT.get(action)
    return template.format(detail=detail) if template else f'{action} {detail}'.strip()


def _initials(name: str) -> str:
    parts = [p for p in name.split() if p[:1].isalpha()]
    return ''.join(p[0] for p in parts[:2]).upper() or 'G'


class AdminPage:
    def __init__(self, shell: AppShell, section: str = 'overview') -> None:
        self.shell = shell
        self.section = section if section in SECTIONS else 'overview'
        self.status: dict[str, tuple[bool | None, str]] = {}
        self.checking = False
        self.filter = ''
        self.editing: int | None = None
        self._sent_home = False

    def build(self) -> None:
        user = self.shell.user
        if not user.is_admin:
            with box('rz-page'), box('rz-card rz-empty'):
                text('This page is for administrators.', 'rz-h2', 'h2')
                link('Back to Home', '/')
            return
        title, subtitle = SECTIONS[self.section]
        ui.page_title(f'{title} · Rukh Admin')
        ui.timer(30, self._can_view)
        with box('rz-page'):
            with box('rz-head rz-in', 'header'):
                with box('rz-head__text'):
                    text(title, 'rz-title', 'h1')
                    text(subtitle, 'rz-subtitle', 'p')
                self._actions()
            with box('rz-col rz-gap-16 rz-in rz-d1'):
                {'overview': self._overview, 'users': self._users, 'messages': self._messages,
                 'feedback': self._feedback, 'careers': self._careers, 'scholarships': self._scholarships,
                 'resources': self._resources, 'questions': self._questions, 'providers': self._providers,
                 'model': self._model, 'reports': self._reports, 'audit': self._audit}[self.section]()
        if self.section == 'resources':
            self._resource_dialog()

    def _still_admin(self) -> bool:
        """Every change is checked again against the database, so an administrator who was removed, or who signed
        out in another tab, cannot keep changing things from a page that is still open."""
        if self.shell.signed_out():
            return False
        if not self.shell.user.is_admin:
            error_toast('Only administrators can do this.')
            return False
        return True

    def _can_view(self) -> bool:
        """Checked again whenever a list is drawn or redrawn and every 30 seconds, so an administrator who was
        removed cannot keep reading accounts or messages from a page that is still open."""
        if self.shell.signed_out():
            return False
        if self.shell.user.is_admin:
            return True
        if not self._sent_home:
            self._sent_home = True
            ui.navigate.to('/')
        return False

    def _actions(self) -> None:
        with box('rz-row rz-gap-8 rz-row--wrap'):
            if self.section == 'providers':
                self.check_btn = button('Check Providers', self._check_providers, variant='secondary',
                                        icon_name='refresh')
            elif self.section == 'resources':
                self.links_btn = button('Check All Links', self._check_links, variant='secondary', icon_name='refresh')
                button('Add Resource', lambda: self._open_resource(None), icon_name='plus').mark('add-resource')

    # Overview

    def _overview(self) -> None:
        data = admin.tiles()
        with box('rz-grid-4'):
            delta = data.sessions_week - data.sessions_last_week
            for label, value, note, good in (
                    ('Students', f'{data.students:,}', f'+{data.new_this_month:,} this month', data.new_this_month > 0),
                    ('Active this week', f'{data.active_week:,}',
                     f'{round(100 * data.active_week / data.students)}% of students' if data.students else
                     'No students yet', False),
                    ('Ask Rukh answers this week', f'{data.answers_week:,}',
                     f'{data.cloud_share}% answered by a cloud model' if data.cloud_share is not None else
                     'No questions this week', False),
                    ('Interview sessions this week', f'{data.sessions_week:,}',
                     f'{delta:+d} on last week' if data.sessions_week or data.sessions_last_week else
                     'None this week', delta > 0)):
                with box('rz-card rz-card--pad rz-kpi'):
                    text(label, 'rz-note')
                    text(value, 'rz-kpi__value rz-num')
                    text(note, 'rz-caption rz-adm-up' if good else 'rz-caption')
        with box('rz-split rz-split--wide'):
            self._weekly_chart()
            with box('rz-card rz-card--lg', 'section').props('aria-labelledby=h-attn'):
                text('Needs attention', 'rz-h2', 'h2').props('id=h-attn')
                items = admin.needs_attention()
                if not items:
                    with box('rz-okbox'):
                        icon('check', 16, 2.4)
                        text('Nothing needs your attention right now.', 'rz-note')
                with box('rz-col', 'ul'):
                    for item in items:
                        with box('', 'li'), ui.link(target=f'/admin?section={item.section}').classes(
                                'rz-item rz-plain').style('padding: 10px 8px'):
                            with box(f'rz-item__box rz-box--{item.tone}', 'span'):
                                icon(item.icon, 16, 1.9)
                            with box('rz-col rz-gap-2 rz-grow', 'span'):
                                text(item.title).style('font-weight: 500')
                                text(item.note, 'rz-caption')
                            icon('chevron', 14, 2.2, 'rz-muted')
        with box('rz-grid-3'):
            with box('rz-card rz-card--lg', 'section').props('aria-labelledby=h-health'):
                with box('rz-sec-head'):
                    text('AI providers', 'rz-h2', 'h2').props('id=h-health')
                    self.check_btn = button('Check', self._check_providers, variant='secondary', size='sm',
                                            icon_name='refresh')
                self.health()
                text('API keys stay in the server’s .env file. They are never shown here or saved in the database.',
                     'rz-caption', 'p')
            with box('rz-card rz-card--lg', 'section').props('aria-labelledby=h-top'):
                with box('rz-col rz-gap-2'):
                    text('Most common top match', 'rz-h2', 'h2').props('id=h-top')
                    text('Students whose first match is this career.', 'rz-note')
                rows = admin.top_match_counts()
                if not rows:
                    text('No student has added skills yet.', 'rz-note', 'p')
                most = max((n for _, n in rows), default=1)
                with box('rz-col rz-gap-12'):
                    for title, n in rows:
                        with box('rz-col rz-gap-6'):
                            with box('rz-row rz-row--between'):
                                text(title)
                                text(f'{n:,}', 'rz-num rz-strong')
                            track(100 * n / most)
            with box('rz-card rz-card--lg', 'section').props('aria-labelledby=h-changes'):
                with box('rz-sec-head'):
                    text('Recent changes', 'rz-h2', 'h2').props('id=h-changes')
                    link('Audit Log', '/admin?section=audit').style('font-size: 13px')
                entries = admin.audit_log(5)
                if not entries:
                    text('No changes yet.', 'rz-note', 'p')
                with box('rz-col rz-rows', 'ul'):
                    for entry in entries:
                        with box('rz-col rz-gap-2', 'li').style('padding: 10px 0'):
                            text(_audit_text(entry.action, entry.detail)).style('font-weight: 500')
                            text(f'{entry.actor} · {time_label(entry.created_at)}', 'rz-caption')

    def _weekly_chart(self) -> None:
        weeks = admin.new_students_per_week()
        with box('rz-card rz-card--lg', 'section').props('aria-labelledby=h-weekly'):
            with box('rz-sec-head'):
                with box('rz-col rz-gap-2'):
                    text('New students per week', 'rz-h2', 'h2').props('id=h-weekly')
                    text('Accounts created in the last 12 weeks. Hover a column for the number.', 'rz-note')
                Segmented((('chart', 'Chart'), ('table', 'Table')), 'chart', lambda v: self._chart_view(v, weeks),
                          label='Show as', role='radiogroup')
            self.chart_box = box()
            self._chart_view('chart', weeks)

    def _chart_view(self, view: str, weeks: list[tuple[str, int]]) -> None:
        self.chart_box.clear()
        most = max((n for _, n in weeks), default=0)
        top = next((t for t in (2, 4, 6, 10, 20, 40, 50, 100, 150, 200, 300, 400, 500, 1000, 2000, 5000, 10000)
                    if t >= most), -(-most // 1000) * 1000)
        with self.chart_box:
            if view == 'table':
                with box('rz-tablewrap'), box('', 'table').classes('rz-dtable'):
                    with box('', 'thead'), box('', 'tr'):
                        text('Week starting', '', 'th')
                        text('New students', 'is-num', 'th')
                    with box('', 'tbody'):
                        for label, n in reversed(weeks):
                            with box('', 'tr'):
                                text(label, '', 'td')
                                text(str(n), 'is-num', 'td')
                return
            with box('rz-adm-chart').props('role=img aria-label="New students per week, last 12 weeks"'):
                with box('rz-adm-chart__axis', 'span'):
                    for value in (top, top // 2, 0):
                        text(str(value), 'rz-caption')
                with box('rz-adm-chart__cols'):
                    for index, (label, n) in enumerate(weeks):
                        with box('rz-adm-col').props(
                                f'title="Week of {attr(label)}: {attr(n)} new students" tabindex=0'):
                            text(str(n), 'rz-adm-col__tip')
                            box('rz-adm-col__bar').style(f'height: {100 * n / top:.1f}%')
                            text(label if index % 2 == 1 else '', 'rz-adm-col__label')

    # People

    def _users(self) -> None:
        counts = admin.account_counts()
        self.user_kind = getattr(self, 'user_kind', 'all')
        with box('rz-row rz-row--between rz-row--wrap rz-gap-10'):
            Segmented([(k, f'{label} {counts[k]}') for k, label in (('all', 'All'), ('students', 'Students'),
                                                                     ('guests', 'Guests'), ('admins', 'Admins'))],
                      self.user_kind, self._set_user_kind, label='Accounts', cls='rz-seg--auto')
            search = field(placeholder='Search by name or email').classes('rz-field--search').props(
                'debounce=250 type=search aria-label="Search accounts"').style('width: 280px; max-width: 100%')
            search.on_value_change(lambda e: self._set_user_query(e.value or ''))
        self.user_query = ''
        with box('rz-card rz-card--list'):
            self.user_rows()
        with box('rz-infobox'):
            icon('lock', 16, 2)
            text('Admins see names, emails and activity only. They cannot open a student’s resume, documents, chats '
                 'or test answers.', 'rz-note')

    def _set_user_kind(self, kind: str) -> None:
        self.user_kind = kind
        self.user_rows.refresh()

    def _set_user_query(self, query: str) -> None:
        self.user_query = query
        self.user_rows.refresh()

    @ui.refreshable_method
    def user_rows(self) -> None:
        if not self._can_view():
            return
        rows = admin.accounts(self.user_kind, self.user_query)
        if not rows:
            text('No accounts match.', 'rz-note', 'p').style('padding: 16px')
            return
        me = self.shell.user_id
        with box('rz-tablewrap'), box('', 'table').classes('rz-dtable'):
            with box('', 'thead'), box('', 'tr'):
                for head in ('Name', 'Role', 'Joined', 'Last active', 'Status', ''):
                    text(head, '', 'th')
            with box('', 'tbody'):
                for row in rows:
                    with box('', 'tr'):
                        with box('', 'td'), box('rz-row rz-gap-10'):
                            text(_initials(row.name), 'rz-avatar').style('width: 28px; height: 28px; font-size: 11px')
                            with box('rz-col rz-gap-2'):
                                text(row.name).style('font-weight: 500')
                                text(row.email or 'No email', 'rz-caption')
                        with box('', 'td'):
                            text(row.role, 'rz-pill rz-pill--blue' if row.role == 'Admin' else 'rz-pill')
                        text(when_label(row.joined), '', 'td')
                        text(when_label(row.last_seen), '', 'td')
                        with box('', 'td'), box('rz-row rz-gap-6'):
                            box('rz-dot ' + ('rz-dot--green' if row.active else ''), 'span')
                            text('Active' if row.active else 'Inactive', 'rz-note')
                        with box('', 'td').style('text-align: right'):
                            if row.role == 'Student':
                                button('Make Admin', lambda _, r=row: self._set_admin(r.id, True),
                                       variant='secondary', size='sm')
                            elif row.role == 'Admin' and row.id != me:
                                button('Remove Admin', lambda _, r=row: self._set_admin(r.id, False),
                                       variant='secondary', size='sm')

    def _set_admin(self, user_id: int, value: bool) -> None:
        if not self._still_admin():
            return
        try:
            admin.set_admin(self.shell.user, user_id, value)
        except admin.AdminError as error:
            toast(str(error))
            return
        toast('Admin role given' if value else 'Admin role removed')
        self.user_rows.refresh()

    def _messages(self) -> None:
        self.message_id: int | None = None
        self.inbox()

    @ui.refreshable_method
    def inbox(self) -> None:
        if not self._can_view():
            return
        from rukh.services import contact

        messages = contact.inbox()
        if not messages:
            with box('rz-card rz-empty'):
                with box('rz-empty__icon'):
                    icon('inbox', 24, 1.8)
                text('No messages yet. Messages sent from the About page appear here.', 'rz-note')
            return
        chosen = next((m for m in messages if m.id == self.message_id), messages[0])
        with box('rz-split rz-split--top'):
            with box('rz-card rz-card--list', 'ul').props('aria-label="Messages"'):
                for message in messages:
                    on = message.id == chosen.id
                    with box('', 'li'), ui.element('button').classes('rz-adm-msg' + (' is-on' if on else '')).props(
                            f'type=button aria-pressed={"true" if on else "false"}').on(
                            'click', lambda _, m=message: self._open_message(m.id)):
                        box('rz-dot ' + ('rz-dot--blue' if message.status == 'new' else ''), 'span')
                        with box('rz-col rz-gap-2 rz-grow', 'span'):
                            with box('rz-row rz-row--between rz-gap-8', 'span'):
                                text(message.name).style('font-weight: 600')
                                text(when_label(message.created_at), 'rz-caption')
                            text(message.topic_label, 'rz-caption')
                            text(preview(message.text), 'rz-note')
            with box('rz-card rz-card--lg', 'article').props('aria-label="Message"'):
                with box('rz-sec-head'):
                    with box('rz-col rz-gap-2'):
                        text(chosen.name, 'rz-h2', 'h2')
                        text(f'{chosen.email} · {time_label(chosen.created_at)}', 'rz-caption')
                    text('New' if chosen.status == 'new' else 'Done',
                         'rz-pill rz-pill--blue' if chosen.status == 'new' else 'rz-pill rz-pill--green')
                text(chosen.topic_label, 'rz-overline')
                text(chosen.text, 'rz-adm-msg__body', 'p')
                with box('rz-row rz-row--wrap rz-gap-8'):
                    subject = quote('Re: your message to Rukh')
                    with ui.link(target=f'mailto:{chosen.email}?subject={subject}').classes(
                            'rz-btn rz-btn--primary rz-btn--sm'):
                        text('Reply by email')
                        icon('mail', 14, 2)
                    if chosen.status == 'new':
                        button('Mark as Done', lambda: self._message_status(chosen.id, 'done'), variant='secondary',
                               size='sm')
                    else:
                        button('Mark as New', lambda: self._message_status(chosen.id, 'new'), variant='secondary',
                               size='sm')
                    button('Delete', lambda: self._delete_message(chosen.id), variant='danger-text', size='sm')
                text('Replies are sent from your own email app. Rukh does not send email.', 'rz-caption', 'p')

    def _open_message(self, message_id: int) -> None:
        if not self._still_admin():
            return
        self.message_id = message_id
        self.inbox.refresh()

    def _message_status(self, message_id: int, status: str) -> None:
        if not self._still_admin():
            return
        from rukh.services import contact

        contact.set_status(message_id, status)
        admin.log('message.' + status, f'Message {message_id}', self.shell.user)
        self.message_id = message_id
        self.inbox.refresh()

    def _delete_message(self, message_id: int) -> None:
        if not self._still_admin():
            return
        from rukh.services import contact

        contact.delete(message_id)
        admin.log('message.deleted', f'Message {message_id}', self.shell.user)
        self.message_id = None
        toast('Message deleted')
        self.inbox.refresh()

    # Content

    def _careers(self) -> None:
        rows = admin.careers_table()
        self.career_rows_all = rows
        self.career_tab = 'ai'
        self.career_query = ''
        tabs = (('ai', f'AI and computing ({sum(r.ai for r in rows)})'), ('new', f'New ({sum(r.new for r in rows)})'),
                ('all', f'All careers ({len(rows)})'))
        with box('rz-row rz-row--between rz-row--wrap rz-gap-10'):
            Segmented(tabs, 'ai', self._set_career_tab, label='Careers', cls='rz-seg--auto')
            search = field(placeholder='Search careers').classes('rz-field--search').props(
                'debounce=200 type=search aria-label="Search careers"').style('width: 260px; max-width: 100%')
            search.on_value_change(lambda e: self._set_career_query(e.value or ''))
        with box('rz-card rz-card--list'):
            self.career_rows()
        ready, courses, questions = admin.READY_RULES
        text(f'A career is ready when it has at least {ready} skills, {courses} skills with linked courses and '
             f'{questions} interview questions. Careers come from the catalogue file or an ESCO import; see the '
             'README for how to add one.', 'rz-caption', 'p')

    def _set_career_tab(self, tab: str) -> None:
        self.career_tab = tab
        self.career_rows.refresh()

    def _set_career_query(self, query: str) -> None:
        self.career_query = query.strip().lower()
        self.career_rows.refresh()

    @ui.refreshable_method
    def career_rows(self) -> None:
        if not self._can_view():
            return
        rows = [r for r in self.career_rows_all if self.career_tab == 'all' or (self.career_tab == 'new' and r.new)
                or (self.career_tab == 'ai' and r.ai)]
        if self.career_query:
            rows = [r for r in rows if self.career_query in r.title.lower() or self.career_query in r.field.lower()]
        with box('rz-tablewrap'), box('', 'table').classes('rz-dtable'):
            with box('', 'thead'), box('', 'tr'):
                for head, cls in (('Career', ''), ('Field', ''), ('ISCO-08', ''), ('Skills', 'is-num'),
                                  ('Courses', 'is-num'), ('Questions', 'is-num'), ('Status', '')):
                    text(head, cls, 'th')
            with box('', 'tbody'):
                for row in rows:
                    with box('', 'tr'):
                        with box('', 'td'), box('rz-row rz-gap-8'):
                            link(row.title, f'/explore?career={quote(row.key)}').style('font-weight: 500')
                            if row.new:
                                text('New', 'rz-pill rz-pill--blue rz-tag-new')
                        text(row.field, 'rz-note', 'td')
                        text(row.isco, 'rz-num', 'td')
                        text(str(row.skills), 'is-num', 'td')
                        text(str(row.courses), 'is-num', 'td')
                        text(str(row.questions), 'is-num', 'td')
                        with box('', 'td'):
                            text(row.status, 'rz-pill rz-pill--green' if row.ready else 'rz-pill rz-pill--orange')
        text(f'Showing {len(rows)} of {len(self.career_rows_all)}', 'rz-caption').style('padding: 8px 12px')

    def _scholarships(self) -> None:
        from rukh.services import scholarships

        self.review_filter = 'all'
        reviews = scholarships.reviews()
        due = sum(1 for r in reviews if r.due or r.status != 'ok')
        with box('rz-row rz-row--between rz-row--wrap rz-gap-10'):
            Segmented((('all', f'All ({len(reviews)})'), ('review', f'To review ({due})'),
                       ('ok', f'Up to date ({len(reviews) - due})')), 'all', self._set_review_filter,
                      label='Scholarships', cls='rz-seg--auto')
            text(f'Facts checked on {scholarships.checked_label()} unless shown otherwise.', 'rz-caption')
        with box('rz-card rz-card--list'):
            self.review_rows()
        text(f'A programme is due for review {scholarships.REVIEW_MONTHS} months after its last check. Confirm the '
             'facts on the official website, then mark it as checked. Programme text lives in scholarships.json; '
             'Rukh shows no links or logos and only usual months.', 'rz-caption', 'p')

    def _set_review_filter(self, value: str) -> None:
        self.review_filter = value
        self.review_rows.refresh()

    @ui.refreshable_method
    def review_rows(self) -> None:
        if not self._can_view():
            return
        from rukh.services import scholarships

        rows = scholarships.reviews()
        if self.review_filter == 'review':
            rows = [r for r in rows if r.due or r.status != 'ok']
        elif self.review_filter == 'ok':
            rows = [r for r in rows if not r.due and r.status == 'ok']
        with box('rz-tablewrap'), box('', 'table').classes('rz-dtable'):
            with box('', 'thead'), box('', 'tr'):
                for head in ('Programme', 'Country', 'Level', 'Funding', 'Last checked', 'Status', ''):
                    text(head, '', 'th')
            with box('', 'tbody'):
                for review in rows:
                    p = review.programme
                    with box('', 'tr'):
                        with box('', 'td'):
                            link(p.name, f'/scholarships?key={quote(p.key)}').style('font-weight: 500')
                        text(p.country.split(' (')[0], 'rz-note', 'td')
                        text(p.level, 'rz-note', 'td')
                        text('Full' if p.fully_funded else 'Partial', '', 'td')
                        text(f'{review.checked_on.day} {review.checked_on.strftime("%b %Y")}', 'rz-num', 'td')
                        with box('', 'td'):
                            label = 'Review due' if review.due and review.status == 'ok' else \
                                scholarships.REVIEW_STATUSES[review.status]
                            ok = review.status == 'ok' and not review.due
                            text(label, 'rz-pill rz-pill--green' if ok else 'rz-pill rz-pill--orange')
                        with box('', 'td'), box('rz-row rz-gap-6').style('justify-content: flex-end'):
                            select({k: v for k, v in scholarships.REVIEW_STATUSES.items() if k != 'ok'} | {'': 'Flag'},
                                   '', lambda e, k=p.key: self._flag(k, e.value), label=f'Flag {p.name}').classes(
                                'rz-field--mini').style('width: 140px')
                            button('Checked', lambda _, k=p.key: self._mark_checked(k), variant='secondary',
                                   size='sm', aria_label=f'Mark {p.name} as checked today')

    def _mark_checked(self, key: str) -> None:
        if not self._still_admin():
            return
        from rukh.services import scholarships

        scholarships.set_review(key, 'ok')
        admin.log('scholarship.checked', key, self.shell.user)
        toast('Marked as checked today')
        self.review_rows.refresh()

    def _flag(self, key: str, status: str | None) -> None:
        if not self._still_admin():
            return
        from rukh.services import scholarships

        if not status:
            return
        scholarships.set_review(key, status)
        admin.log('scholarship.flagged', f'{key}: {scholarships.REVIEW_STATUSES[status]}', self.shell.user)
        toast('Flagged for review')
        self.review_rows.refresh()

    def _questions(self) -> None:
        from rukh.services import interview

        stats = interview.bank_stats()
        with box('rz-grid-4'):
            other = stats.general_technical + stats.career_specific
            for label, value, note in (('Questions in the bank', stats.total, 'Used when no AI provider answers'),
                                       ('Behavioural and HR', stats.behavioural, 'Asked in HR interviews'),
                                       ('Technical, by skill', stats.technical, f'{len(stats.per_skill)} skills'),
                                       ('General and career', other,
                                        f'{len(stats.uncovered)} core skills need more questions'
                                        if stats.uncovered else 'Every core skill has 2 or more')):
                with box('rz-card rz-card--pad rz-kpi'):
                    text(label, 'rz-note')
                    text(f'{value:,}', 'rz-kpi__value rz-num')
                    text(note, 'rz-caption')
        reported = interview.reported_questions()
        with box('rz-card rz-card--lg', 'section').props('aria-labelledby=h-reported'):
            text('Reported by students', 'rz-h2', 'h2').props('id=h-reported')
            if not reported:
                text('No questions have been reported.', 'rz-note', 'p')
            with box('rz-col rz-rows', 'ul'):
                for question, n in reported[:20]:
                    with box('rz-row rz-gap-12', 'li').style('padding: 10px 0'):
                        icon('flag', 15, 2, 'rz-muted')
                        text(question, 'rz-grow')
                        text(f'{n} report{"s" if n != 1 else ""}', 'rz-pill rz-pill--orange')
        with box('rz-card rz-card--list', 'section').props('aria-label="Technical questions by skill"'), \
                box('rz-tablewrap'), box('', 'table').classes('rz-dtable'):
            with box('', 'thead'), box('', 'tr'):
                for head, cls in (('Skill', ''), ('Questions', 'is-num'), ('Status', '')):
                    text(head, cls, 'th')
            with box('', 'tbody'):
                for _, label, n in stats.per_skill:
                    with box('', 'tr'):
                        text(label, '', 'td')
                        text(str(n), 'is-num', 'td')
                        with box('', 'td'):
                            text('Ready' if n >= 2 else 'Needs more',
                                 'rz-pill rz-pill--green' if n >= 2 else 'rz-pill rz-pill--orange')
        text('A guard blocks any question about religion, sect, caste, marital status or family plans, in the bank '
             'and from AI providers. Questions live in interview_questions.json and skill_questions.json.',
             'rz-caption', 'p')

    # Reports

    def _reports(self) -> None:
        self.report_days = 30
        with box('rz-row rz-row--between rz-row--wrap rz-gap-10'):
            Segmented((('7', '7 days'), ('30', '30 days'), ('365', '12 months')), '30', self._set_report_days,
                      label='Period', role='radiogroup')
            text('Counts only. No names, ids or answers are kept with these numbers.', 'rz-caption')
        with box('rz-card rz-card--lg', 'section').props('aria-labelledby=h-usage'):
            text('Feature use', 'rz-h2', 'h2').props('id=h-usage')
            self.usage_rows()

    def _set_report_days(self, value: str) -> None:
        self.report_days = int(value)
        self.usage_rows.refresh()

    @ui.refreshable_method
    def usage_rows(self) -> None:
        if not self._can_view():
            return
        rows = admin.feature_usage(self.report_days)
        most = max((n for _, n in rows), default=0) or 1
        if not any(n for _, n in rows):
            text('No activity in this period yet.', 'rz-note', 'p')
        with box('rz-col rz-gap-12'):
            for label, n in rows:
                with box('rz-col rz-gap-6'):
                    with box('rz-row rz-row--between'):
                        text(label)
                        text(f'{n:,}', 'rz-num rz-strong')
                    track(100 * n / most)

    def _default_status(self, key: str) -> tuple[bool | None, str]:
        if key == 'builtin':
            return True, 'Available'
        if not providers.configured(key):
            return False, 'No API key set'
        return None, 'Not checked yet'

    @ui.refreshable_method
    def health(self) -> None:
        with box('rz-col rz-rows', 'ol'):
            for position, key in enumerate(providers.get_order(), start=1):
                info = providers.info(key)
                ok, message = self.status.get(key) or self._default_status(key)
                if key == 'builtin':
                    message = 'Ready'
                elif ok:
                    message = 'Working'
                with box('rz-row rz-gap-12', 'li').style('padding: 11px 0'):
                    text(str(position), 'rz-num rz-note').style('width: 12px')
                    with box('rz-col rz-gap-2 rz-grow'):
                        text(info.label if key != 'ollama' else 'Ollama on this server').style('font-weight: 500')
                        text(info.model if key != 'builtin' else 'No AI model, always available', 'rz-caption')
                    text(message, 'rz-pill rz-pill--green' if ok else 'rz-pill').style('white-space: nowrap')

    async def _check_providers(self) -> None:
        if not self._still_admin():
            return
        if self.checking:
            return
        self.checking = True
        label = self.check_btn.text
        self.check_btn.set_disabled(True)
        self.check_btn.text = 'Checking…'
        keys = providers.get_order()
        results = await asyncio.gather(*(providers.check(k) for k in keys))
        self.status = dict(zip(keys, results, strict=True))
        admin.log('providers.checked', ', '.join(f'{k}: {m}' for k, (_, m) in self.status.items()), self.shell.user)
        self.checking = False
        self.check_btn.set_disabled(False)
        self.check_btn.text = label
        self.health.refresh()
        if self.section == 'providers':
            self.order_list.refresh()

    # Providers

    def _providers(self) -> None:
        with box('rz-card rz-card--pad', 'section').props('aria-labelledby=h-order'):
            with box('rz-col rz-gap-2'):
                text('Order', 'rz-h2', 'h2').props('id=h-order')
                text('Rukh tries each provider in turn and uses the first that answers. Built-in answers are always '
                     'last, so Ask Rukh keeps working without any AI service.', 'rz-note', 'p')
            self.order_list()
        with box('rz-grid-2'):
            with box('rz-card rz-card--pad', 'section').props('aria-labelledby=h-keys'):
                text('API Keys', 'rz-h2', 'h2').props('id=h-keys')
                text('Keys are read from the environment when Rukh starts and are never stored in the database. Add '
                     'them to the .env file next to Rukh, then restart it.', 'rz-note', 'p')
                with box('rz-group'):
                    for name, key in (('RUKH_GROQ_API_KEY', 'groq'), ('RUKH_GEMINI_API_KEY', 'gemini')):
                        with box('rz-group__row'):
                            text(name, 'rz-code rz-grow')
                            set_now = providers.configured(key)
                            text('Set' if set_now else 'Not set', 'rz-pill rz-pill--green' if set_now else 'rz-pill')
                    with box('rz-group__row'):
                        text('RUKH_OLLAMA_URL', 'rz-code rz-grow')
                        text(get_settings().ollama_url, 'rz-code rz-muted')
            with box('rz-card rz-card--pad', 'section').props('aria-labelledby=h-privacy'):
                text('Privacy Safeguards', 'rz-h2', 'h2').props('id=h-privacy')
                with box('rz-col rz-gap-10', 'ul').classes('rz-bullets'):
                    for line in ('Names, email addresses, phone numbers, CNIC numbers and profile links are removed '
                                 'before any text is sent to a cloud model.',
                                 'Students can choose Local Only, which skips every cloud provider.',
                                 'Models answer only from Rukh’s numbered sources and never set Match Scores.',
                                 'Interview Room questions from a model must pass the fairness guard, and every '
                                 'interview score comes from Rukh’s own rules.',
                                 'Chats are deleted automatically after 30 days.'):
                        text(line, '', 'li')

    @ui.refreshable_method
    def order_list(self) -> None:
        order = providers.get_order()
        movable = [k for k in order if k != 'builtin']
        with box('rz-group', 'ol'):
            for position, key in enumerate(order, start=1):
                info = providers.info(key)
                ok, message = self.status.get(key) or self._default_status(key)
                tone = 'green' if ok else ('grey' if ok is None else 'orange')
                with box('rz-group__row rz-row--wrap rz-adm-provider', 'li').style('align-items: center'):
                    text(str(position), 'rz-num rz-muted').style('width: 16px')
                    with box('rz-col rz-gap-2 rz-grow'):
                        with box('rz-row rz-gap-8'):
                            text(info.label).style('font-weight: 500')
                            if key != 'builtin':
                                text(info.model, 'rz-code rz-caption')
                            text('Cloud' if info.cloud else 'On this computer',
                                 'rz-pill rz-pill--blue' if info.cloud else 'rz-pill')
                        text(info.note, 'rz-caption')
                    with box('rz-row rz-gap-6', 'span'):
                        box(f'rz-status rz-status--{tone}', 'span')
                        text(message, 'rz-note').style('white-space: nowrap')
                    if key != 'builtin':
                        index = movable.index(key)
                        up = button('Up', lambda _, i=index: self._move(i, -1), variant='secondary', size='sm',
                                    aria_label=f'Move {info.label} up')
                        up.set_disabled(index == 0)
                        down = button('Down', lambda _, i=index: self._move(i, 1), variant='secondary', size='sm',
                                      aria_label=f'Move {info.label} down')
                        down.set_disabled(index == len(movable) - 1)
                    else:
                        text('Always last', 'rz-caption').style('width: 118px; text-align: right')

    def _move(self, index: int, step: int) -> None:
        if not self._still_admin():
            return
        order = [k for k in providers.get_order() if k != 'builtin']
        target = index + step
        if not 0 <= target < len(order):
            return
        order[index], order[target] = order[target], order[index]
        providers.set_order(order)
        admin.log('providers.order', ' then '.join(providers.info(k).label for k in order), self.shell.user)
        toast('Provider order saved')
        self.order_list.refresh()

    # Ranking model

    def _model(self) -> None:
        info = admin.model_info()
        skills, interests, education = info.weights
        with box('rz-grid-2'):
            with box('rz-card rz-card--pad', 'section').props('aria-labelledby=h-live'):
                text('Live Ranking', 'rz-h2', 'h2').props('id=h-live')
                with box('rz-group'):
                    for label, value in (
                            ('Method', info.method),
                            ('Default weights', f'Skills {skills}%, interests {interests}%, education {education}%'),
                            ('Catalogue', f'{info.careers} careers, {info.skills} skills'),
                            ('Catalogue version', info.catalogue or 'Not loaded'),
                            ('Trained ranker', 'Present, compared offline only' if info.trained_model else
                             'Not trained')):
                        with box('rz-group__row'):
                            text(label, 'rz-grow')
                            text(value, 'rz-muted').style('text-align: right')
                text('Every Match Score shown to students comes from the formula, so each one can be explained factor '
                     'by factor. A trained ranker is only compared with it in evaluation.', 'rz-caption', 'p')
            with box('rz-card rz-card--pad', 'section').props('aria-labelledby=h-eval'):
                text('Evaluation', 'rz-h2', 'h2').props('id=h-eval')
                self._evaluation(info.evaluation)
        with box('rz-card rz-card--pad', 'section').props('aria-labelledby=h-votes'):
            text('Student Feedback by Career', 'rz-h2', 'h2').props('id=h-votes')
            rows = admin.match_feedback_by_career()
            if not rows:
                text('No ratings yet. Students rate matches on the Matches page.', 'rz-note', 'p')
            else:
                with box('rz-table').style('grid-template-columns: minmax(0, 1fr) 90px 110px'):
                    for head in ('Career', 'Helpful', 'Not helpful'):
                        text(head, 'rz-table__head')
                    for title, up, down in rows[:15]:
                        text(title, 'rz-table__cell')
                        text(str(up), 'rz-table__cell rz-num')
                        text(str(down), 'rz-table__cell rz-num')

    def _evaluation(self, evaluation: dict[str, Any] | None) -> None:
        if not evaluation:
            text('No evaluation has been run yet. Run this command next to Rukh to measure the ranking on labelled '
                 'profiles:', 'rz-note', 'p')
            text('uv run rukh evaluate', 'rz-code rz-code--block', 'p')
            text('It compares the formula with simple baselines using Hit@3, NDCG@5 and MRR.', 'rz-caption', 'p')
            return
        methods: dict[str, dict[str, float]] = evaluation.get('methods', {})
        dataset = evaluation.get('dataset', {})
        text(f'{dataset.get("profiles", 0)} labelled profiles · {dataset.get("name", "evaluation set")} · run '
             f'{evaluation.get("created_at", "")[:10]}', 'rz-note', 'p')
        with box('rz-table').style('grid-template-columns: minmax(0, 1fr) repeat(3, 70px)'):
            text('Method', 'rz-table__head')
            for _, label in METRICS:
                text(label, 'rz-table__head rz-table__num')
            best = {key: max((m.get(key, 0.0) for m in methods.values()), default=0.0) for key, _ in METRICS}
            for name, values in methods.items():
                text(name, 'rz-table__cell')
                for key, _ in METRICS:
                    value = values.get(key)
                    strong = value is not None and abs(value - best[key]) < 1e-9
                    text('' if value is None else f'{value:.3f}',
                         'rz-table__cell rz-table__num rz-num' + (' rz-strong' if strong else ''))
        note = evaluation.get('note')
        if note:
            text(note, 'rz-caption', 'p')

    # Learning resources

    def _resources(self) -> None:
        with box('rz-row rz-gap-10 rz-row--wrap'):
            search = field(placeholder='Filter by skill, title or provider', value=self.filter).classes(
                'rz-field--search').props('debounce=200 type=search').style('width: 320px; max-width: 100%')
            search.on_value_change(lambda e: self._set_filter(e.value or ''))
            self.resource_count = text('', 'rz-note')
        with box('rz-card rz-card--list', 'section').props('aria-label="Learning resources"'):
            self.resource_rows()

    def _set_filter(self, value: str) -> None:
        self.filter = value.strip().lower()
        self.resource_rows.refresh()

    @ui.refreshable_method
    def resource_rows(self) -> None:
        if not self._can_view():
            return
        catalog = get_catalog()
        rows = admin.resources()
        shown = [r for r in rows if not self.filter or self.filter in ' '.join(
            (r.title, r.provider, r.skill_key, catalog.skill_label(r.skill_key))).lower()]
        broken = sum(1 for r in rows if r.last_status is not None and not 200 <= r.last_status < 400)
        summary = f'{len(shown)} of {len(rows)} resources' + (f' · {broken} broken' if broken else '')
        self.resource_count.set_text(summary)
        if not shown:
            text('No resources match this filter.', 'rz-note', 'p').style('padding: 16px')
            return
        with box('rz-col', 'ul'):
            for row in shown:
                with box('rz-resource' + ('' if row.active else ' is-off'), 'li'):
                    with box('rz-col rz-gap-2 rz-grow').style('min-width: 0'):
                        with box('rz-row rz-gap-8 rz-row--wrap'):
                            ui.link(row.title, row.url, new_tab=True).classes('rz-res-link').props(
                                'rel="noopener noreferrer"').style('font-size: 14px; font-weight: 500')
                            if row.pakistan:
                                text('Pakistan', 'rz-pill rz-pill--green')
                            if row.source == 'admin':
                                text('Added here', 'rz-pill')
                        text(f'{catalog.skill_label(row.skill_key)} · {row.provider} · '
                             f'{KIND_LABELS.get(row.kind, row.kind)} · {row.hours:g} h', 'rz-caption')
                    self._link_status(row.last_status, row.last_checked_at)
                    label_id = f'rz-res-{row.id}'
                    text('Shown', 'rz-sr').props(f'id={label_id}')
                    Switch(row.active, self._active_handler(row.id or 0), labelledby=label_id)
                    button('Edit', lambda _, r=row: self._open_resource(r), variant='secondary', size='sm',
                           aria_label=f'Edit {row.title}')

    @staticmethod
    def _link_status(status: int | None, checked: Any) -> None:
        if status is None:
            text('Not checked', 'rz-pill').style('white-space: nowrap')
        elif 200 <= status < 400:
            text('Working', 'rz-pill rz-pill--green').props(f'title="Checked {attr(when_label(checked))}"')
        else:
            label = 'Unreachable' if status == 0 else f'Broken ({status})'
            text(label, 'rz-pill rz-pill--red').props(f'title="Checked {attr(when_label(checked))}"')

    def _active_handler(self, resource_id: int) -> Callable[[bool], None]:
        return lambda active: self._set_active(resource_id, active)

    def _set_active(self, resource_id: int, active: bool) -> None:
        if not self._still_admin():
            return
        admin.set_resource_active(self.shell.user, resource_id, active)
        toast('Resource shown in roadmaps' if active else 'Resource hidden from roadmaps')
        self.resource_rows.refresh()

    async def _check_links(self) -> None:
        if not self._still_admin():
            return
        if self.checking:
            return
        self.checking = True
        self.links_btn.set_disabled(True)
        self.links_btn.text = 'Checking…'
        try:
            working, broken = await admin.check_links(self.shell.user)
        finally:
            self.checking = False
            self.links_btn.set_disabled(False)
            self.links_btn.text = 'Check All Links'
        toast(f'{working} working, {broken} broken')
        self.resource_rows.refresh()

    def _resource_dialog(self) -> None:
        catalog = get_catalog()
        skills = {key: entry.label for key, entry in sorted(catalog.skills.items(), key=lambda kv: kv[1].label.lower())}
        with ui.dialog() as self.res_dialog, box('rz-sheet'):
            self.res_title_head = text('Add Resource', 'rz-sheet__title', 'h2')
            with box('rz-col rz-gap-6'):
                text('Skill', 'rz-label')
                self.r_skill = select(skills, next(iter(skills)), label='Skill').props(
                    'use-input input-debounce=0 fill-input hide-selected').mark('res-skill')
            with box('rz-col rz-gap-6'):
                text('Title', 'rz-label', 'label').props('for=rz-r-title')
                self.r_title = field(placeholder='For example: Intro to SQL').props(
                    'for=rz-r-title maxlength=200').mark('res-title')
            with box('rz-row rz-gap-12 rz-row--wrap'):
                with box('rz-col rz-gap-6 rz-grow').style('min-width: 200px'):
                    text('Provider', 'rz-label', 'label').props('for=rz-r-provider')
                    self.r_provider = field(placeholder='For example: Khan Academy').props(
                        'for=rz-r-provider maxlength=120').mark('res-provider')
                with box('rz-col rz-gap-6').style('width: 150px'):
                    text('Type', 'rz-label')
                    self.r_kind = select(KIND_LABELS, 'course', label='Type')
            with box('rz-col rz-gap-6'):
                text('Address', 'rz-label', 'label').props('for=rz-r-url')
                self.r_url = field(placeholder='https://').props('for=rz-r-url maxlength=500 type=url').mark('res-url')
            with box('rz-row rz-gap-12 rz-row--wrap').style('align-items: flex-end'):
                with box('rz-col rz-gap-6').style('width: 150px'):
                    text('Hours to finish', 'rz-label', 'label').props('for=rz-r-hours')
                    self.r_hours = field(value='4').props('for=rz-r-hours inputmode=decimal maxlength=5').mark(
                        'res-hours')
                self.r_pakistan = Checkbox('Made for Pakistan', False)
            self.r_msg = box('rz-col')
            with box('rz-sheet__actions'):
                button('Cancel', self.res_dialog.close, variant='secondary')
                button('Save', self._save_resource).mark('res-save')

    def _open_resource(self, row: Any) -> None:
        self.editing = row.id if row is not None else None
        self.res_title_head.set_text('Edit Resource' if row is not None else 'Add Resource')
        if row is not None:
            self.r_skill.value = row.skill_key
        self.r_title.value = row.title if row is not None else ''
        self.r_provider.value = row.provider if row is not None else ''
        self.r_kind.value = row.kind if row is not None and row.kind in KIND_LABELS else 'course'
        self.r_url.value = row.url if row is not None else ''
        self.r_hours.value = f'{row.hours:g}' if row is not None else '4'
        self.r_pakistan.set_value(bool(row.pakistan) if row is not None else False)
        self.r_msg.clear()
        self.res_dialog.open()

    def _save_resource(self) -> None:
        if not self._still_admin():
            return
        try:
            hours = float((self.r_hours.value or '').strip() or 0)
        except ValueError:
            hours = -1.0
        try:
            admin.save_resource(self.shell.user, skill_key=str(self.r_skill.value), title=self.r_title.value or '',
                                provider=self.r_provider.value or '', url=self.r_url.value or '',
                                kind=str(self.r_kind.value), hours=hours, pakistan=self.r_pakistan.value,
                                resource_id=self.editing)
        except admin.AdminError as error:
            self.r_msg.clear()
            with self.r_msg:
                alert(str(error))
            return
        self.res_dialog.close()
        toast('Resource saved')
        self.resource_rows.refresh()

    # Feedback and audit

    def _feedback(self) -> None:
        with box('rz-card rz-card--pad', 'section').props('aria-label="Recent feedback"'):
            self._feedback_list(admin.feedback(50))

    @staticmethod
    def _feedback_list(items: list[admin.FeedbackItem], compact: bool = False) -> None:
        if not items:
            text('No feedback yet. Students can rate matches and answers, and report answers that look wrong.',
                 'rz-note', 'p').style('padding: 8px 0')
            return
        with box('rz-col', 'ul'):
            for item in items:
                with box('rz-feedback-item', 'li'):
                    tone = 'green' if item.positive else 'orange'
                    with box(f'rz-feedback-item__icon rz-feedback-item__icon--{tone}', 'span'):
                        if item.reported:
                            icon('flag', 13, 2.2)
                        else:
                            icon('thumb', 13, 2.2).classes('' if item.positive else 'rz-flip')
                    with box('rz-col rz-gap-2 rz-grow'):
                        text(item.text).style('font-size: 14px')
                        text(f'{item.where} · {when_label(item.at)}', 'rz-caption')

    def _audit(self) -> None:
        rows = admin.audit_log(200)
        with box('rz-card rz-card--list', 'section').props('aria-label="Audit log"'):
            if not rows:
                text('Nothing recorded yet.', 'rz-note', 'p').style('padding: 16px')
                return
            with box('rz-table rz-table--log').style('grid-template-columns: 150px 170px 170px minmax(0, 1fr)'):
                for head in ('Time', 'Who', 'Action', 'Detail'):
                    text(head, 'rz-table__head')
                for row in rows:
                    text(time_label(row.created_at), 'rz-table__cell rz-num')
                    text(row.actor, 'rz-table__cell')
                    text(row.action, 'rz-table__cell rz-code')
                    text(row.detail, 'rz-table__cell rz-muted')


def page(shell: AppShell, section: str = 'overview') -> None:
    AdminPage(shell, section).build()
