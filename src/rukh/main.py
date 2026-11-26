"""Entry point for NiceGUI. Run with `rukh run` (or `uv run rukh`) rather than executing this file directly."""

from __future__ import annotations

from nicegui import ui

from rukh.app import create_app
from rukh.config import STATIC_DIR, get_settings


def start(*, reload: bool = False) -> None:
    settings = get_settings()
    root = create_app()
    ui.run(
        root,
        host=settings.host,
        port=settings.port,
        title='Rukh',
        favicon=STATIC_DIR / 'favicon.svg',
        dark=False,
        language='en-GB',
        storage_secret=settings.resolve_storage_secret(),
        # A cookie name of Rukh's own, so other apps on localhost cannot overwrite it, and one that lasts as long as
        # "Keep me signed in". It is HttpOnly and SameSite=Lax; the signed-in state itself lives on the server.
        session_middleware_kwargs={'session_cookie': 'rukh_session', 'same_site': 'lax',
                                   'max_age': settings.remember_days * 86400},
        server_header=False,
        reload=reload,
        show=settings.open_browser,
        reconnect_timeout=10.0,
        show_welcome_message=False,
    )


if __name__ in {'__main__', '__mp_main__'}:
    start()
