"""Stylesheet, fonts, the loading screen and per-page appearance. Light is the default; dark and following the system
are choices."""

from __future__ import annotations

import hashlib
from functools import cache

from nicegui import app, ui

from rukh import __version__
from rukh.config import STATIC_DIR
from rukh.ui import icons

STATIC_URL = '/rukh-static'


def _before_mount(colour: str, text: str, media: str = '') -> str:
    """Page and loading screen colours for the moment before Quasar marks the body as light or dark. As soon as it
    does, these rules stop matching and the stylesheet takes over, so switching appearance later never leaves the wrong
    colour."""
    rules = (f'body:not(.body--light):not(.body--dark){{background:{colour}}}'
             f'html:not(:has(>body.body--light,>body.body--dark)){{background:{colour}}}'
             f'#rz-splash{{background:{colour};color:{text}}}')
    return f'@media {media}{{{rules}}}' if media else rules


_BACKGROUND = {
    'light': f'<style>{_before_mount("#F5F5F7", "#1D1D1F")}</style>',
    'dark': f'<style>{_before_mount("#000", "#F5F5F7")}</style>',
    'auto': f'<style>{_before_mount("#F5F5F7", "#1D1D1F")}'
            f'{_before_mount("#000", "#F5F5F7", "(prefers-color-scheme: dark)")}</style>',
}
# Shown while a page loads, instead of a blank screen: the Rukh mark draws its path and the name fades in. It hides
# itself as soon as the page is ready (Quasar marks the body as light or dark), and only shows its content after a
# moment, so a fast page never flashes it.
SPLASH = ('<div id="rz-splash" aria-hidden="true"><div class="rz-splash__mark">'
          f'<span class="rz-logo rz-logo--splash">{icons.logo_svg(64)}</span>'
          '<span class="rz-splash__name">Rukh</span><span class="rz-splash__bar"><i></i></span></div></div>')


@cache
def stamp(name: str) -> str:
    """A short fingerprint of a static file, added to its address so browsers fetch it again whenever it changes,
    even when the version number stays the same."""
    try:
        digest = hashlib.sha256((STATIC_DIR / name).read_bytes()).hexdigest()[:10]
    except OSError:
        digest = ''
    return f'{__version__}-{digest}' if digest else __version__


def install() -> None:
    """Serve static files and add the stylesheet to every page."""
    app.add_static_files(STATIC_URL, STATIC_DIR)
    sheets = ['rukh.css', 'rukh-patterns.css', 'rukh-palette.css',
              *sorted(f'pages/{p.name}' for p in (STATIC_DIR / 'pages').glob('*.css'))]
    links = ''.join(f'<link rel="stylesheet" href="{STATIC_URL}/{name}?v={stamp(name)}">' for name in sheets)
    ui.add_head_html(
        f'<meta name="color-scheme" content="light dark">'
        f'<link rel="preload" href="{STATIC_URL}/fonts/Geist-Variable.woff2" as="font" type="font/woff2" crossorigin>'
        f'{links}<script src="{STATIC_URL}/rukh.js?v={stamp("rukh.js")}" defer></script>'
        f'<script src="{STATIC_URL}/rukh-voice.js?v={stamp("rukh-voice.js")}" defer></script>',
        shared=True,
    )
    ui.add_body_html(SPLASH, shared=True)
    app.colors(primary='#0071E3', secondary='#636366', accent='#0071E3', positive='#34C759', negative='#D70015',
               warning='#FF9500', info='#0071E3')


def dark_value(theme: str) -> bool | None:
    """False for light, True for dark and None to follow the system. Light is the default for anything else."""
    return {'light': False, 'dark': True, 'auto': None}.get(theme, False)


def apply(theme: str, *, reduce_motion: bool = False, text_size: str = 'default') -> ui.dark_mode:
    """Set the appearance for the current page before it is first drawn, to avoid a flash of the wrong colours."""
    ui.add_head_html(_BACKGROUND.get(theme, _BACKGROUND['light']))
    dark = ui.dark_mode(dark_value(theme))
    body_classes = []
    if reduce_motion:
        body_classes.append('rz-reduce')
    if text_size in ('large', 'larger'):
        body_classes.append(f'rz-text-{text_size}')
    if body_classes:
        ui.add_head_html(f'<script>document.addEventListener("DOMContentLoaded",function(){{'
                         f'document.body.classList.add({", ".join(repr(c) for c in body_classes)});}});</script>')
    return dark


def set_body_class(name: str, on: bool) -> None:
    action = 'add' if on else 'remove'
    ui.run_javascript(f'document.body.classList.{action}("{name}")')
