"""The signed-in application frame: sidebar, toolbar and the pages inside it."""

from __future__ import annotations

import asyncio
import functools
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from fastapi import Request
from fastapi.responses import RedirectResponse
from nicegui import ui

from rukh.db.models import User
from rukh.services import auth, profiles
from rukh.services.catalog import get_catalog
from rukh.ui import session, theme
from rukh.ui.components import box, icon, icon_button, logo, text
from rukh.ui.safety import attr


@dataclass(frozen=True, slots=True)
class NavItem:
    key: str
    label: str
    path: str
    icon: str


NAV_GROUPS: tuple[tuple[str, tuple[NavItem, ...]], ...] = (
    ('', (
        NavItem('home', 'Home', '/', 'home'),
        NavItem('assistant', 'Ask Rukh', '/assistant', 'assistant'),
    )),
    ('My Path', (
        NavItem('profile', 'Profile', '/profile', 'profile'),
        NavItem('interests', 'Interest Test', '/interests', 'interests'),
        NavItem('matches', 'Matches', '/matches', 'matches'),
        NavItem('explore', 'Explore Careers', '/explore', 'explore'),
        NavItem('roadmap', 'Roadmap', '/roadmap', 'roadmap'),
    )),
    ('Get Hired', (
        NavItem('resume', 'Resume', '/resume', 'resume'),
        NavItem('ats', 'ATS Check', '/ats', 'ats'),
        NavItem('cover', 'Cover Letter', '/cover-letter', 'cover'),
        NavItem('interview', 'Interview Room', '/interview', 'interview'),
        NavItem('applications', 'Applications', '/applications', 'applications'),
    )),
    ('Study Abroad', (
        NavItem('scholarships', 'Scholarships', '/scholarships', 'scholarships'),
        NavItem('documents', 'Documents', '/documents', 'documents'),
        NavItem('letters', 'SOP and Letters', '/letters', 'letters'),
        NavItem('guides', 'Guides', '/guides', 'guides'),
    )),
)
ADMIN_GROUPS: tuple[tuple[str, tuple[NavItem, ...]], ...] = (
    ('', (
        NavItem('admin:overview', 'Overview', '/admin?section=overview', 'overview'),
    )),
    ('People', (
        NavItem('admin:users', 'Users', '/admin?section=users', 'users'),
        NavItem('admin:messages', 'Messages', '/admin?section=messages', 'inbox'),
        NavItem('admin:feedback', 'Feedback', '/admin?section=feedback', 'feedback'),
    )),
    ('Content', (
        NavItem('admin:careers', 'Careers', '/admin?section=careers', 'careers'),
        NavItem('admin:scholarships', 'Scholarships', '/admin?section=scholarships', 'scholarships'),
        NavItem('admin:resources', 'Learning Resources', '/admin?section=resources', 'resources'),
        NavItem('admin:questions', 'Interview Questions', '/admin?section=questions', 'questions'),
    )),
    ('AI', (
        NavItem('admin:providers', 'AI Providers', '/admin?section=providers', 'providers'),
        NavItem('admin:model', 'Ranking Model', '/admin?section=model', 'model'),
    )),
    ('System', (
        NavItem('admin:reports', 'Reports', '/admin?section=reports', 'reports'),
        NavItem('admin:audit', 'Audit Log', '/admin?section=audit', 'audit'),
    )),
)
SETTINGS_ITEM = NavItem('settings', 'Settings', '/settings', 'settings')
HELP_ITEM = NavItem('help', 'Help and About', '/help', 'help')
ADMIN_ITEM = NavItem('admin', 'Admin Console', '/admin', 'audit')
BACK_ITEM = NavItem('back', 'Student View', '/explore', 'back')
ALL_ITEMS = [item for _, items in NAV_GROUPS for item in items] + [HELP_ITEM, SETTINGS_ITEM]
PATHS = {item.path for item in ALL_ITEMS} | {'/admin'}


def initials(name: str) -> str:
    parts = [p for p in name.split() if p[:1].isalpha()]
    if not parts:
        return 'R'
    if len(parts) == 1:
        return parts[0][:1].upper()
    return (parts[0][:1] + parts[-1][:1]).upper()


def active_key(path: str) -> str:
    clean, _, query = path.partition('?')
    clean = clean.rstrip('/') or '/'
    if clean == '/admin':
        section = next((part.split('=', 1)[1] for part in query.split('&') if part.startswith('section=')), 'overview')
        return f'admin:{section}'
    for item in ALL_ITEMS:
        if item.path == clean:
            return item.key
    return ''


class AppShell:
    def __init__(self, user: User, routes: dict[str, Callable]) -> None:
        assert user.id is not None
        self.user_id = user.id
        self._routes = routes
        self._nav: dict[str, ui.element] = {}
        self._leaving = False
        self._theme = user.theme
        # Parts of a page that use the microphone or read answers aloud (Ask Rukh's question box), by element id.
        # The Talk to Rukh panel passes them the browser's voice events.
        self.voice_targets: dict[int, Any] = {}
        self.dark = theme.apply(user.theme, reduce_motion=user.reduce_motion, text_size=user.text_size)

    @property
    def user(self) -> User:
        user = auth.get_user(self.user_id)
        if user is None:
            self.signed_out()
        assert user is not None
        return user

    def signed_out(self) -> bool:
        """True, and off to the sign-in page, when this tab's account is no longer signed in on this browser: it
        signed out in another tab, its password was changed, it was deleted, or its session expired."""
        if session.current_user_id() == self.user_id:
            return False
        if not self._leaving:
            # Only once: moving to the sign-in page passes through this check again on its way out.
            self._leaving = True
            ui.navigate.to('/signin')
        return True

    def _guard(self, builder: Callable) -> Callable:
        """Check the session again before every page is drawn, not only when the browser first loads Rukh."""
        @functools.wraps(builder)
        def guarded(*args: Any, **kwargs: Any) -> Any:
            if self.signed_out():
                return None
            return builder(*args, **kwargs)
        return guarded

    def build(self, path: str) -> None:
        client = ui.context.client
        skip = text('Skip to content', 'rz-skip', 'button').props('type=button')
        skip.on('click', js_handler='() => { const m = document.getElementById("rz-main"); '
                                    'if (m) { m.focus(); m.scrollIntoView(); } }')
        with ui.left_drawer(value=None, fixed=True, bordered=False, elevated=False, top_corner=True,
                            bottom_corner=True) as self.drawer:
            self.drawer.classes('rz-drawer').props('width=232 breakpoint=1000')
            self._sidebar()
        with ui.header(elevated=False, wrap=False).classes('rz-header'):
            self._toolbar()
        routes = {route: self._guard(builder) for route, builder in self._routes.items()}
        ui.sub_pages(routes, show_404=False, data={'shell': self}).props('id=rz-main tabindex=-1')
        client.sub_pages_router.on_path_changed(self._on_navigate)
        from rukh.ui.voice import VoicePanel

        self.voice = VoicePanel(self)
        self.voice.build()
        self._on_path(path)
        # A tab left open keeps checking, so it cannot act for an account that has signed out elsewhere.
        ui.timer(30, self.signed_out)

    # Sidebar

    def _sidebar(self) -> None:
        with box('rz-side', 'nav').props('aria-label=Main'):
            with ui.link(target='/').classes('rz-brand rz-plain').props('aria-label="Rukh home"'):
                logo('sm')
                text('Rukh', 'rz-grow')
                self.admin_badge = text('Admin', 'rz-pill').style('height: 20px; font-size: 11px')
            self.search_box = box()
            with self.search_box:
                self._search()
            self.student_nav = self._nav_groups(NAV_GROUPS)
            self.admin_nav = self._nav_groups(ADMIN_GROUPS, self._admin_badges() if self.user.is_admin else {})
            with box('rz-side__foot'):
                self.student_foot = box('rz-col rz-gap-2')
                with self.student_foot:
                    if self.user.is_admin:
                        self._nav_link(ADMIN_ITEM)
                    self._nav_link(HELP_ITEM)
                    self._nav_link(SETTINGS_ITEM)
                self.admin_foot = box('rz-col rz-gap-2')
                with self.admin_foot:
                    self._nav_link(BACK_ITEM)
                box('rz-side__sep', 'span')
                self._account()

    def _nav_groups(self, groups: tuple[tuple[str, tuple[NavItem, ...]], ...],
                    badges: dict[str, int] | None = None) -> ui.element:
        with box('rz-nav') as nav:
            for title, items in groups:
                with box('rz-nav__group'):
                    if title:
                        text(title, 'rz-nav__title')
                    for item in items:
                        self._nav_link(item, (badges or {}).get(item.key, 0))
        return nav

    def _nav_link(self, item: NavItem, badge: int = 0) -> None:
        with ui.link(target=item.path).classes('rz-nav__item rz-plain') as element:
            text(item.label, 'rz-grow')
            icon(item.icon, 17, 1.7)
            if badge:
                text(str(badge), 'rz-nav__badge').props(f'aria-label="{attr(badge)} to review"')
        self._nav[item.key] = element

    @staticmethod
    def _admin_badges() -> dict[str, int]:
        from rukh.services import admin

        return admin.nav_badges()

    @ui.refreshable_method
    def _account(self) -> None:
        from rukh.services import photos

        user = self.user
        role = 'Guest session' if user.is_guest else ('Administrator' if user.is_admin else 'Student')
        if role == 'Student' and user.headline:
            role = user.headline
        photo = photos.photo_url(user.id, 96) if not user.is_admin else None
        with ui.link(target='/settings').classes('rz-account rz-plain').props(
                f'aria-label="{attr(user.name)}, account settings"'):
            if photo:
                ui.image(photo).classes('rz-avatar rz-avatar--photo').props('alt=""').mark('side-photo')
            else:
                text(initials(user.name), 'rz-avatar')
            with box('rz-col rz-gap-2').style('min-width: 0'):
                text(user.name, 'rz-strong rz-ellipsis').style('font-size: 13px')
                text(role, 'rz-caption rz-ellipsis')

    def refresh_account(self) -> None:
        self._account.refresh()

    def _on_path(self, path: str) -> None:
        key = active_key(path)
        for item_key, element in self._nav.items():
            if item_key == key:
                element.classes(add='is-active').props('aria-current=page')
            else:
                element.classes(remove='is-active').props(remove='aria-current')
        admin = key.startswith('admin:')
        for element in (self.admin_nav, self.admin_foot, self.admin_badge):
            element.set_visibility(admin)
        for element in (self.student_nav, self.student_foot, self.search_box):
            element.set_visibility(not admin)
        if hasattr(self, 'ask_button'):
            self.ask_button.set_visibility(key not in ('assistant',) and not admin)
        if hasattr(self, 'admin_note'):
            self.admin_note.set_visibility(admin)
        if hasattr(self, 'voice'):
            # Ask Rukh has its own microphone in the message box, and the Interview Room is a conversation of its own,
            # so the floating button is not needed on either.
            self.voice.set_visible(not admin and key not in ('assistant', 'interview'))

    def _on_navigate(self, path: str) -> None:
        if self.signed_out():
            return
        self._on_path(path)
        # On narrow screens the sidebar floats over the page, so close it after moving to another page.
        ui.run_javascript(f'if (window.innerWidth < 1000) {{ getElement({self.drawer.id})?.hide(); }}')

    # Search

    def _search(self) -> None:
        with box('rz-search').props('role=search'):
            self.query = ui.input(placeholder='Search').props(
                'borderless dense hide-bottom-space type=search autocomplete=off '
                'aria-label="Search careers, skills and pages"'
            ).classes('rz-field rz-field--search')
            with self.query.add_slot('prepend'):
                icon('search', 14, 2.1)
            self.query.on_value_change(lambda: self._results.refresh())
            self.query.on('keydown.escape', self._clear_search)
            self.query.on('keydown.enter', self._open_first)
            self.query.on('blur', self._on_blur)
            self._results()

    def _hits(self) -> list[tuple[str, str, str]]:
        q = (self.query.value or '').strip().lower()
        if not q:
            return []
        catalog = get_catalog()
        hits: list[tuple[str, str, str]] = []
        for item in ALL_ITEMS:
            if q in item.label.lower():
                hits.append((item.label, 'Page', item.path))
        for occ in catalog.occupation_list():
            if q in occ.title.lower() or q in occ.field.lower():
                hits.append((occ.title, f'Career · {occ.field}', f'/explore?career={quote(occ.key)}'))
        from rukh.services import scholarships

        for programme in scholarships.programmes():
            if q in programme.name.lower():
                hits.append((programme.name, f'Scholarship · {programme.country.split(" (")[0]}',
                             f'/scholarships?key={quote(programme.key)}'))
        owned = {s.key for s in profiles.list_skills(self.user_id) if s.key}
        for match in catalog.index.search(q, limit=4):
            note = 'Skill · In your profile' if match.key in owned else 'Skill · Add to your profile'
            hits.append((match.label, note, f'/profile?skill={quote(match.key)}'))
        seen: set[str] = set()
        unique = []
        for hit in hits:
            if hit[2] not in seen:
                seen.add(hit[2])
                unique.append(hit)
        return unique[:7]

    @ui.refreshable_method
    def _results(self) -> None:
        q = (self.query.value or '').strip()
        if not q:
            return
        hits = self._hits()
        with box('rz-search__menu'):
            if not hits:
                text(f'No results for “{q}”', 'rz-note').style('display: block; padding: 6px 8px')
                return
            with box('rz-col rz-gap-2', 'ul').props('aria-label="Search results"'):
                for label, kind, target in hits:
                    with box('', 'li'):
                        item = ui.link(target=target).classes('rz-search__item rz-plain')
                        item.on('click', self._clear_search)
                        with item:
                            text(label).style('font-size: 13px; font-weight: 500')
                            text(kind, 'rz-caption')

    def _clear_search(self) -> None:
        self.query.value = ''
        self._results.refresh()

    async def _on_blur(self) -> None:
        # Wait so that a click on a result still lands before the list closes.
        await asyncio.sleep(0.25)
        self._clear_if_idle()

    def _clear_if_idle(self) -> None:
        if self.query.value:
            self.query.value = ''
            self._results.refresh()

    def _open_first(self) -> None:
        hits = self._hits()
        if hits:
            target = hits[0][2]
            self._clear_search()
            ui.navigate.to(target)

    # Toolbar

    def _toolbar(self) -> None:
        with box('rz-top'):
            icon_button('menu', 'Show or hide the sidebar', self.drawer.toggle, cls='rz-menu-btn')
            self.admin_note = text('Admin Console · Changes are recorded in the Audit Log', 'rz-caption rz-top__note')
            box('rz-top__spacer')
            self._theme_button()
            with ui.link('Ask Rukh', '/assistant').classes('rz-btn rz-btn--tinted rz-btn--sm') as self.ask_button:
                icon('assistant', 15, 2)

    @ui.refreshable_method
    def _theme_button(self) -> None:
        dark = self._theme == 'dark'
        label = 'Switch to light appearance' if dark else 'Switch to dark appearance'
        if self._theme == 'auto':
            label = 'Switch appearance'
        icon_button('sun' if dark else 'moon', label, self.toggle_theme)

    async def toggle_theme(self) -> None:
        current = self._theme
        if current == 'auto':
            is_dark = await ui.run_javascript('window.matchMedia("(prefers-color-scheme: dark)").matches', timeout=2)
            current = 'dark' if is_dark else 'light'
        self.set_theme('light' if current == 'dark' else 'dark')

    def set_theme(self, value: str) -> None:
        self._theme = value
        self.dark.value = theme.dark_value(value)
        profiles.update_preferences(self.user_id, theme=value)
        self._theme_button.refresh()

    @property
    def theme(self) -> str:
        return self._theme


def make_root(routes: dict[str, Callable]) -> Callable:
    """The page function for every address that is not the sign-in page."""

    def root(request: Request) -> RedirectResponse | None:
        path = request.url.path.rstrip('/') or '/'
        user = session.current_user()
        if user is None:
            if path == '/':
                # Visitors see the landing page; signed-in students get their Home dashboard at the same address.
                from rukh.ui.pages import landing

                landing.page()
                return None
            full = path + (f'?{request.url.query}' if request.url.query else '')
            target = '/signin' if path not in PATHS else f'/signin?next={quote(full)}'
            return RedirectResponse(target)
        if path not in PATHS:
            return RedirectResponse('/')
        if path == '/admin' and not user.is_admin:
            return RedirectResponse('/')
        if path == '/' and user.is_admin:
            # Administrators start in the Admin Console; the student pages stay one click away.
            return RedirectResponse('/admin')
        if path == '/settings' and request.query_params.get('section') == 'about':
            # About used to be a Settings section; keep old bookmarks working.
            return RedirectResponse('/help')
        auth.touch(user.id or 0)
        full = path + (f'?{request.url.query}' if request.url.query else '')
        AppShell(user, routes).build(full)
        return None

    return root
