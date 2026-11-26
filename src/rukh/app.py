"""Wires the pages, static files and background jobs into the NiceGUI application."""

from __future__ import annotations

import logging
from collections.abc import Callable

from nicegui import app, ui

from rukh.services import assistant, auth
from rukh.services.account import prepare_database
from rukh.ui import middleware, theme
from rukh.ui.pages import (
    admin,
    applications,
    ats,
    cover,
    documents,
    explore,
    guides,
    home,
    interests,
    interview,
    letters,
    matches,
    profile,
    public,
    resume,
    roadmap,
    scholarships,
    settings,
    signin,
    welcome,
)
from rukh.ui.pages import assistant as assistant_page
from rukh.ui.pages import help as help_page
from rukh.ui.shell import make_root

log = logging.getLogger('rukh')

GUEST_CLEANUP_SECONDS = 3600


def routes() -> dict[str, Callable]:
    return {
        '/': home.page,
        '/explore': explore.page,
        '/assistant': assistant_page.page,
        '/profile': profile.page,
        '/interests': interests.page,
        '/matches': matches.page,
        '/roadmap': roadmap.page,
        '/resume': resume.page,
        '/ats': ats.page,
        '/cover-letter': cover.page,
        '/interview': interview.page,
        '/applications': applications.page,
        '/scholarships': scholarships.page,
        '/documents': documents.page,
        '/letters': letters.page,
        '/guides': guides.page,
        '/help': help_page.page,
        '/settings': settings.page,
        '/admin': admin.page,
    }


def _startup() -> None:
    report = prepare_database()
    if report.changed:
        log.info('Loaded starter catalogue (%s): %s skills, %s careers', report.version, report.skills,
                 report.occupations)


def _cleanup() -> None:
    removed = auth.cleanup_guests()
    if removed:
        log.info('Removed %s expired guest session(s)', removed)
    chats = assistant.cleanup_old_chats()
    if chats:
        log.info('Removed %s chat(s) older than the retention period', chats)


def create_app() -> Callable:
    """Register everything and return the root page function for ui.run."""
    theme.install()
    middleware.install(app)
    ui.page('/signin', title='Sign In to Rukh')(signin.signin_page)
    ui.page('/welcome', title='Welcome to Rukh')(welcome.welcome_page)
    ui.page('/about', title='About Rukh')(public.about_page)
    ui.page('/terms', title='Terms of Use · Rukh')(public.terms_page)
    ui.page('/privacy', title='Privacy Notice · Rukh')(public.privacy_page)
    ui.page('/credits', title='Credits · Rukh')(public.credits_page)
    app.on_startup(_startup)
    app.timer(GUEST_CLEANUP_SECONDS, _cleanup)
    return make_root(routes())
