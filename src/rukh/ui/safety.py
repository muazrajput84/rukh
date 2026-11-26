"""Keeps text that people type from turning into code in the browser.

NiceGUI builds element attributes from strings such as ``props('aria-label="..."')``. If a value placed in such a
string contains a double quote, it can end the attribute early and add new ones, including Vue bindings that start
with a colon and run as JavaScript. Two layers stop that:

1. ``attr()`` escapes every value before it goes into a props string, so it always stays inside its quotes.
2. ``install()`` makes the props parser drop anything that could run code (bindings, event handlers, innerHTML and
   ``javascript:`` addresses), so a value that was missed still cannot run.
"""

from __future__ import annotations

import logging
import re
from typing import Any

log = logging.getLogger('rukh.safety')

_CODE_KEY = re.compile(r'^(?::|v-|on[a-z]|(?:inner|outer)html$|innertext$|textcontent$|srcdoc$)', re.IGNORECASE)
_URL_KEYS = {'href', 'src', 'action', 'formaction', 'xlink:href', 'data', 'poster', 'background', 'srcset'}
_BAD_URL = re.compile(r'^\s*(?:(?:javascript|vbscript)\s*:|data\s*:\s*text/html)', re.IGNORECASE)
_PLAIN_BINDING = re.compile(r'^(?:true|false|\d{1,9}(?:\.\d{1,6})?)$')
# Static handlers Rukh's own pages use. Anything else that starts with "on" is dropped.
_ALLOWED = {('onsubmit', 'return false')}
# Control characters cannot appear in a props string at all, and browsers ignore tabs and line breaks inside an
# address and any spaces or control characters before it, so "java<tab>script:" still counts as "javascript:".
_CONTROL = re.compile(r'[\x00-\x1f\x7f]')
_IGNORED_IN_URL = re.compile(r'[\t\r\n]')

_installed = False


def attr(value: Any) -> str:
    """A value made safe to place between double quotes in a props string."""
    return _CONTROL.sub(' ', str(value)).replace('\\', '\\\\').replace('"', '\\"')


def is_safe(key: str, value: Any) -> bool:
    """False for a prop that could run code in the browser."""
    lowered = key.lower()
    if (lowered, value) in _ALLOWED:
        return True
    if key.startswith(':'):
        # ui.stepper uses ':done=true'; plain true, false and numbers cannot run code.
        return isinstance(value, str) and bool(_PLAIN_BINDING.fullmatch(value.strip()))
    if _CODE_KEY.match(key):
        return False
    if lowered in _URL_KEYS and isinstance(value, str):
        address = _IGNORED_IN_URL.sub('', value).lstrip(''.join(map(chr, range(33))))
        return not _BAD_URL.match(address)
    return True


def install() -> None:
    """Wrap NiceGUI's props parser once, for the whole process."""
    global _installed
    if _installed:
        return
    from nicegui.props import Props

    original = Props.parse

    def safe_parse(text: str | None) -> dict[str, Any]:
        try:
            props = original(text)
        except (SyntaxError, ValueError):  # a control character that was missed; drop it rather than fail the page
            props = original(_CONTROL.sub(' ', text or ''))
        for key in [k for k, v in props.items() if not is_safe(k, v)]:
            log.warning('Dropped an unsafe attribute from the page: %s', key)
            props.pop(key)
        return props

    Props.parse = staticmethod(safe_parse)  # type: ignore[method-assign]
    _installed = True
