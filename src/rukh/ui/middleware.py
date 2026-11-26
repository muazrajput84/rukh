"""Protections every request passes through before it reaches a page.

* Host check: Rukh answers only to the names it is really served under (this computer, a Cloudflare quick tunnel and
  any names set in RUKH_ALLOWED_HOSTS). This stops a website from pointing its own domain at 127.0.0.1 and driving
  Rukh from the visitor's browser (DNS rebinding).
* Size limit: request bodies, which in practice means file uploads, are refused above a fixed size before Rukh reads
  them, so nobody can fill the memory or the disk with a huge upload.
* Health check: GET or HEAD /health answers {"status":"ok"} straight away, for Render and uptime monitors.
* Security headers: a Content Security Policy and related headers tell the browser to load scripts, styles and
  connections only from Rukh itself, never to show Rukh inside another site's frame, and not to guess file types.
"""

from __future__ import annotations

import contextlib
import ipaddress
import os
import socket
from collections.abc import Awaitable, Callable, MutableMapping
from functools import cache
from typing import Any

from rukh.config import get_settings

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

HEALTH_PATH = '/health'  # for Render's health check and uptime monitors such as UptimeRobot
HEALTH_BODY = b'{"status":"ok"}'
MAX_BODY_BYTES = 11 * 1024 * 1024  # the largest upload is 10 MB, plus room for the form wrapper

CSP = ("default-src 'self'; "
       # NiceGUI's Vue runtime needs inline scripts and eval; everything still has to come from Rukh itself.
       "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
       "style-src 'self' 'unsafe-inline'; "
       "img-src 'self' data: blob:; "
       "font-src 'self' data:; "
       "connect-src 'self'; "
       "media-src 'self' blob:; "
       "object-src 'none'; "
       "base-uri 'self'; "
       "form-action 'self'; "
       "frame-ancestors 'none'")
HEADERS = [
    (b'content-security-policy', CSP.encode()),
    (b'x-frame-options', b'DENY'),
    (b'x-content-type-options', b'nosniff'),
    (b'referrer-policy', b'same-origin'),
    # The microphone is for Talk to Rukh, on Rukh's own pages only.
    (b'permissions-policy', b'camera=(), microphone=(self), geolocation=(), payment=(), usb=()'),
    (b'cross-origin-opener-policy', b'same-origin'),
]
HSTS = (b'strict-transport-security', b'max-age=31536000')
DEFAULT_HOSTS = ('localhost', '127.0.0.1', '::1', '*.trycloudflare.com')


def is_loopback(host: str) -> bool:
    if host == 'localhost':
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@cache
def _this_computer() -> tuple[str, ...]:
    """Names and addresses of this computer, allowed only when Rukh is served to the local network."""
    names = {socket.gethostname().lower()}
    with contextlib.suppress(OSError):
        names.update(socket.gethostbyname_ex(socket.gethostname())[2])
    return tuple(sorted(names))


def hosting_address() -> str:
    """The public address a hosting service gives this app, for example rukh.onrender.com on Render."""
    return os.environ.get('RENDER_EXTERNAL_HOSTNAME', '').strip().lower()


def allowed_hosts() -> tuple[str, ...]:
    settings = get_settings()
    hosts = list(DEFAULT_HOSTS)
    hosts += [h.strip().lower() for h in settings.allowed_hosts.split(',') if h.strip()]
    if hosting_address():
        hosts.append(hosting_address())
    if settings.host not in ('127.0.0.1', 'localhost', '::1'):
        if settings.host in ('0.0.0.0', '::'):
            hosts += list(_this_computer())
        else:
            hosts.append(settings.host.lower())
    return tuple(hosts)


def host_allowed(header: str) -> bool:
    value = header.strip().lower()
    if value.startswith('['):  # IPv6, for example [::1]:8080
        value = value[1:value.find(']')] if ']' in value else value
    else:
        value = value.rsplit(':', 1)[0] if value.count(':') == 1 else value
    if not value:
        return False
    for pattern in allowed_hosts():
        if pattern == '*':
            return True
        if pattern.startswith('*.') and value.endswith(pattern[1:]) and len(value) > len(pattern) - 1:
            return True
        if value == pattern:
            return True
    return False


def _header(scope: Scope, name: bytes) -> str:
    for key, value in scope.get('headers', []):
        if key == name:
            return value.decode('latin-1')
    return ''


class SecurityMiddleware:
    """Host check, body size limit and security headers, as one small ASGI layer."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        kind = scope.get('type')
        if kind not in ('http', 'websocket'):
            await self.app(scope, receive, send)
            return
        if kind == 'http' and scope.get('path') == HEALTH_PATH and scope.get('method') in ('GET', 'HEAD'):
            # Answered before everything else: hosting health checks and uptime monitors may use any address, and the
            # reply holds no data, so it opens no session, writes nothing and counts as no visit.
            await _health(send, head=scope['method'] == 'HEAD')
            return
        if not host_allowed(_header(scope, b'host')):
            if kind == 'websocket':
                await send({'type': 'websocket.close', 'code': 1008})
            else:
                await _plain(send, 400, b'This address is not allowed. Open Rukh at http://localhost:8080.')
            return
        if kind == 'websocket':
            await self.app(scope, receive, send)
            return

        length = _header(scope, b'content-length')
        if length and (not length.isdigit() or int(length) > MAX_BODY_BYTES):
            await _plain(send, 413, b'The file is too large.')
            return

        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message.get('type') == 'http.request':
                received += len(message.get('body', b''))
                if received > MAX_BODY_BYTES:
                    raise _TooLarge
            return message

        https = scope.get('scheme') == 'https'
        started = False

        async def send_with_headers(message: Message) -> None:
            nonlocal started
            if message.get('type') == 'http.response.start':
                started = True
                headers = [(k, v) for k, v in message.get('headers', []) if k.lower() != b'server']
                headers += HEADERS
                if https:
                    headers.append(HSTS)
                message['headers'] = headers
            await send(message)

        try:
            await self.app(scope, limited_receive, send_with_headers)
        except _TooLarge:
            if not started:
                await _plain(send, 413, b'The file is too large.')


class _TooLarge(Exception):
    pass


async def _plain(send: Send, status: int, body: bytes) -> None:
    await send({'type': 'http.response.start', 'status': status,
                'headers': [(b'content-type', b'text/plain; charset=utf-8'), *HEADERS]})
    await send({'type': 'http.response.body', 'body': body})


async def _health(send: Send, *, head: bool) -> None:
    await send({'type': 'http.response.start', 'status': 200,
                'headers': [(b'content-type', b'application/json'), (b'cache-control', b'no-store'),
                            (b'content-length', str(len(HEALTH_BODY)).encode()), *HEADERS]})
    await send({'type': 'http.response.body', 'body': b'' if head else HEALTH_BODY})


def install(app: Any) -> None:
    """Add the middleware once (NiceGUI may build the app more than once in tests)."""
    if any(m.cls is SecurityMiddleware for m in app.user_middleware):
        return
    app.add_middleware(SecurityMiddleware)
