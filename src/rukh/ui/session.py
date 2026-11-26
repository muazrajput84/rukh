"""Who is signed in. The browser keeps only a signed session id; the user id, session key and expiry live on the
server. A session counts only while its key matches the account's current key, so changing the password or deleting
the account signs it out everywhere."""

from __future__ import annotations

import ipaddress
import time

from nicegui import app, ui

from rukh.config import get_settings
from rukh.db.models import User
from rukh.services import auth

USER_KEY = 'uid'
SESSION_KEY = 'key'
EXPIRES_KEY = 'exp'
THEME_KEY = 'theme'
LOOPBACK = {'127.0.0.1', '::1', 'localhost'}


def _store() -> dict:
    return app.storage.user


def sign_in(user: User, *, remember: bool = False, count: bool = True) -> None:
    """Start a session for this browser. ``count`` adds a sign-in, so Home greets a returning person; a guest who
    just turned their session into an account is not returning."""
    settings = get_settings()
    if user.is_guest:
        lifetime = settings.guest_ttl_hours * 3600
    elif remember:
        lifetime = settings.remember_days * 86400
    else:
        lifetime = settings.session_hours * 3600
    store = _store()
    store[USER_KEY] = user.id
    store[SESSION_KEY] = user.session_key
    store[EXPIRES_KEY] = time.time() + lifetime
    if count and user.id is not None:
        auth.record_sign_in(user.id)


def renew_key(key: str) -> None:
    """Keep this browser signed in after the account's key changed here (for example after a password change)."""
    _store()[SESSION_KEY] = key


def sign_out() -> None:
    store = _store()
    for key in (USER_KEY, SESSION_KEY, EXPIRES_KEY):
        store.pop(key, None)


def current_user() -> User | None:
    store = _store()
    user_id = store.get(USER_KEY)
    if not user_id:
        return None
    if time.time() > float(store.get(EXPIRES_KEY) or 0):
        sign_out()
        return None
    try:
        user = auth.get_user(int(user_id))
    except (TypeError, ValueError):
        user = None
    if user is None or not auth.same_key(store.get(SESSION_KEY), user.session_key):
        sign_out()
        return None
    return user


def current_user_id() -> int | None:
    user = current_user()
    return user.id if user else None


def client_ip() -> str:
    """The visitor's address, used only for rate limits. Behind the Cloudflare tunnel every request reaches Rukh from
    this computer, so the address Cloudflare reports is used instead; that header is trusted only when the request
    really came from this computer, so nobody on the network can fake it."""
    try:
        request = ui.context.client.request
    except Exception:  # no page context, for example in a background task
        return ''
    if request is None:
        return ''
    peer = request.client.host if request.client else ''
    if peer in LOOPBACK:
        forwarded = request.headers.get('cf-connecting-ip', '').strip()
        try:
            return str(ipaddress.ip_address(forwarded))
        except ValueError:
            pass
    return peer[:64]


PENDING_KEY = 'ask'


def ask_rukh(question: str) -> None:
    """Open Ask Rukh and send this question. The question is kept on the server for this browser only, so a link
    from another website can fill in the question box but can never send a question in someone's name."""
    _store()[PENDING_KEY] = question[:1000]
    ui.navigate.to('/assistant')


def take_pending_question() -> str:
    value = _store().pop(PENDING_KEY, '')
    return value if isinstance(value, str) else ''


def visitor_theme() -> str:
    """Appearance chosen on the sign-in page before an account exists."""
    value = _store().get(THEME_KEY, 'light')
    return value if value in ('light', 'dark', 'auto') else 'light'


def set_visitor_theme(value: str) -> None:
    _store()[THEME_KEY] = value
