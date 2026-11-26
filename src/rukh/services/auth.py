"""Accounts, guest sessions and password handling. Passwords are stored as Argon2id hashes only."""

from __future__ import annotations

import hmac
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, col, delete, func, select

from rukh.config import get_settings
from rukh.db.engine import session_scope
from rukh.db.models import Meta, User, utcnow
from rukh.domain.text import clean_label
from rukh.services import limits

MIN_PASSWORD = 10
MAX_PASSWORD = 128
# Letters, digits and the usual symbols only: no spaces, quotes, ?, &, %, / or other characters that could change a
# mailto: link or an email header.
EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9._+\-']{1,64}@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}$")
ID_FLOOR_KEY = 'users.highest_id'
# The demo student's sign-in email. Nobody else can sign up with it, so the fixed demo password set in .env can never
# be given to someone else's account.
DEMO_STUDENT_EMAIL = 'muhammadmuaz@gmail.com'
GUEST_NAME = 'Guest'

_hasher = PasswordHasher()
_DUMMY_HASH = _hasher.hash('rukh-timing-guard')


class AuthError(Exception):
    """A problem the person can fix, with a message safe to show on screen."""


def normalise_email(email: str) -> str:
    return (email or '').strip().lower()


def check_email(email: str) -> str:
    value = normalise_email(email)
    if not value:
        raise AuthError('Enter your email address.')
    if len(value) > 254 or not EMAIL_PATTERN.match(value):
        raise AuthError('Enter a valid email address, for example name@example.com.')
    return value


def check_password(password: str) -> str:
    if len(password or '') < MIN_PASSWORD:
        raise AuthError(f'Use at least {MIN_PASSWORD} characters for your password.')
    if len(password) > MAX_PASSWORD:
        raise AuthError(f'Use no more than {MAX_PASSWORD} characters for your password.')
    if password.strip() == '' or len(set(password)) < 3:
        raise AuthError('Choose a password that is harder to guess.')
    return password


def check_name(name: str) -> str:
    value = clean_label(name, 120)
    if len(value) < 2:
        raise AuthError('Enter your full name.')
    return value


# Argon2 is slow on purpose. At most four hashes run at once, so a flood of sign-in attempts cannot use up the
# whole computer; callers run it outside the web server's event loop.
_hash_slots = threading.BoundedSemaphore(4)


def hash_password(password: str) -> str:
    with _hash_slots:
        return _hasher.hash(password)


def verify_password(stored: str | None, password: str) -> bool:
    try:
        with _hash_slots:
            return _hasher.verify(stored or _DUMMY_HASH, password) and stored is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


@dataclass
class _Attempts:
    failures: list[float] = field(default_factory=list)
    locked_until: float = 0.0


class LoginThrottle:
    """Locks an email address for a few minutes after repeated failed sign-ins."""

    def __init__(self, limit: int = 5, window: float = 900.0, lockout: float = 300.0) -> None:
        self.limit = limit
        self.window = window
        self.lockout = lockout
        self._state: dict[str, _Attempts] = {}
        self._lock = threading.Lock()

    def seconds_left(self, key: str, now: float | None = None) -> float:
        now = time.monotonic() if now is None else now
        with self._lock:
            state = self._state.get(key)
            return max(0.0, state.locked_until - now) if state else 0.0

    def failed(self, key: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        with self._lock:
            if len(self._state) > 5000:
                self._prune(now)
            state = self._state.setdefault(key, _Attempts())
            state.failures = [t for t in state.failures if now - t < self.window] + [now]
            if len(state.failures) >= self.limit:
                state.locked_until = now + self.lockout
                state.failures.clear()

    def succeeded(self, key: str) -> None:
        with self._lock:
            self._state.pop(key, None)

    def forget_email(self, email: str) -> None:
        """Clear every lock on an email address, for example after an administrator resets its password."""
        with self._lock:
            for key in [k for k in self._state if k == email or k.startswith(f'{email}|')]:
                self._state.pop(key, None)

    def _prune(self, now: float) -> None:
        for key, state in list(self._state.items()):
            if state.locked_until <= now and not [t for t in state.failures if now - t < self.window]:
                self._state.pop(key, None)


throttle = LoginThrottle()
# A second, looser lock per email address on its own. The first lock is per email and connection; behind a hosting
# proxy the connection address a visitor reports can be faked, so this one stops endless guessing of one account
# (the administrator's email is public) from many made-up addresses.
email_throttle = LoginThrottle(limit=25, window=900.0, lockout=900.0)


def new_session_key() -> str:
    return secrets.token_urlsafe(24)


def same_key(stored: object, expected: str) -> bool:
    """Compare a session key in constant time."""
    return isinstance(stored, str) and bool(expected) and hmac.compare_digest(stored, expected)


def _next_user_id(session: Session) -> int:
    """The next account number. Numbers are never reused, even after an account is deleted, so a browser tab that
    was left open for a deleted account can never reach a newer account that happens to get the same number."""
    highest = session.exec(select(func.max(User.id))).one() or 0
    meta = session.get(Meta, ID_FLOOR_KEY)
    floor = int(meta.value) if meta and meta.value.isdigit() else 0
    return max(int(highest), floor) + 1


def add_user(session: Session, user: User) -> User:
    """Store a new account with the next account number and a fresh session key."""
    user.id = _next_user_id(session)
    user.session_key = new_session_key()
    session.add(user)
    meta = session.get(Meta, ID_FLOOR_KEY) or Meta(key=ID_FLOOR_KEY)
    meta.value = str(user.id)
    session.add(meta)
    session.flush()
    session.refresh(user)
    return user


def ensure_session_keys() -> None:
    """Give accounts from earlier versions a session key and record the highest account number in use."""
    with session_scope() as session:
        for user in session.exec(select(User).where(User.session_key == '')).all():
            user.session_key = new_session_key()
            session.add(user)
        highest = session.exec(select(func.max(User.id))).one() or 0
        meta = session.get(Meta, ID_FLOOR_KEY) or Meta(key=ID_FLOOR_KEY, value='0')
        if not meta.value.isdigit() or int(meta.value) < int(highest):
            meta.value = str(highest)
            session.add(meta)


def rotate_session_key(user_id: int) -> str:
    """Sign the account out on every browser. Returns the new key for the browser that asked."""
    with session_scope() as session:
        user = session.get(User, user_id)
        if user is None:
            return ''
        user.session_key = new_session_key()
        session.add(user)
        return user.session_key


def _check_new_account_rate(ip: str) -> None:
    if ip and not limits.new_accounts.hit(ip):
        raise AuthError('Too many accounts were started from this connection. Try again in an hour.')


def _email_taken(session: Session, email: str, except_id: int | None = None) -> bool:
    user = session.exec(select(User).where(User.email == email)).first()
    return user is not None and user.id != except_id


def create_account(name: str, email: str, password: str, *, adult: bool, terms: bool, ip: str = '',
                   reserved_ok: bool = False) -> User:
    """A new account. The person must confirm they are 18 or older and accept the Terms and Privacy Notice."""
    name = check_name(name)
    email = check_email(email)
    if email == DEMO_STUDENT_EMAIL and not reserved_ok:
        raise AuthError('This email is kept for Rukh’s demo student. Use your own email address.')
    check_password(password)
    if not adult:
        raise AuthError('Rukh is only for adults. Confirm that you are 18 or older.')
    if not terms:
        raise AuthError('Agree to the Terms of Use and the Privacy Notice to continue.')
    _check_new_account_rate(ip)
    password_hash = hash_password(password)
    for attempt in range(3):
        try:
            with session_scope() as session:
                if _email_taken(session, email):
                    raise AuthError('An account with this email already exists. Sign in instead.')
                return add_user(session, User(name=name, email=email, password_hash=password_hash,
                                               adult_confirmed=True, terms_accepted_at=utcnow()))
        except IntegrityError:
            if attempt == 2:
                raise AuthError('Rukh is busy. Try again in a moment.') from None
    raise AssertionError('unreachable')


def authenticate(email: str, password: str, ip: str = '') -> User:
    """Check an email and password. Repeated failures lock that email for that connection only, so nobody can
    lock a real person out from elsewhere, and one connection cannot keep guessing across many emails."""
    email = normalise_email(email)
    if not email or not password:
        raise AuthError('Enter your email and password.')
    if len(password) > MAX_PASSWORD:
        raise AuthError('Email or password is incorrect.')
    if ip and (wait := limits.sign_in_failures.wait(ip)) > 0:
        raise AuthError(f'Too many attempts from this connection. Try again in {limits.minutes(wait)}.')
    key = f'{email}|{ip}' if ip else email
    wait = max(throttle.seconds_left(key), email_throttle.seconds_left(email))
    if wait > 0:
        raise AuthError(f'Too many attempts. Try again in {limits.minutes(wait)}.')
    with session_scope() as session:
        user = session.exec(select(User).where(User.email == email, col(User.is_guest).is_(False))).first()
        # Always hash, even for an unknown email, so the time taken does not show which emails have accounts.
        correct = verify_password(user.password_hash if user else None, password)
        if user is None or not correct:
            throttle.failed(key)
            email_throttle.failed(email)
            if ip:
                limits.sign_in_failures.hit(ip)
            raise AuthError('Email or password is incorrect.')
        throttle.succeeded(key)
        email_throttle.succeeded(email)
        assert user.password_hash is not None
        if _hasher.check_needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)
        user.last_seen_at = utcnow()
        session.add(user)
        return user


def create_guest(ip: str = '') -> User:
    if ip and not limits.new_guests.hit(ip):
        raise AuthError('Too many guest sessions were started from this connection. Try again in an hour.')
    for attempt in range(3):
        try:
            with session_scope() as session:
                return add_user(session, User(name=GUEST_NAME, is_guest=True, adult_confirmed=True,
                                               terms_accepted_at=utcnow()))
        except IntegrityError:
            if attempt == 2:
                raise AuthError('Rukh is busy. Try again in a moment.') from None
    raise AssertionError('unreachable')


def upgrade_guest(user_id: int, name: str, email: str, password: str, *, adult: bool = True,
                  terms: bool = True, ip: str = '') -> User:
    """Turn a guest session into a full account, keeping everything the guest entered."""
    name = check_name(name)
    email = check_email(email)
    if email == DEMO_STUDENT_EMAIL:
        raise AuthError('This email is kept for Rukh’s demo student. Use your own email address.')
    check_password(password)
    if not adult or not terms:
        raise AuthError('Confirm that you are 18 or older and agree to the Terms of Use and the Privacy Notice.')
    _check_new_account_rate(ip)
    with session_scope() as session:
        user = session.get(User, user_id)
        if user is None or not user.is_guest:
            raise AuthError('This session is already an account.')
        if _email_taken(session, email, user_id):
            raise AuthError('An account with this email already exists.')
        user.name = name
        user.email = email
        user.password_hash = hash_password(password)
        user.is_guest = False
        user.adult_confirmed = True
        user.terms_accepted_at = utcnow()
        session.add(user)
        return user


def change_password(user_id: int, current: str, new: str) -> str:
    """Change the password and sign the account out on every other browser. Returns the new session key."""
    check_password(new)
    with session_scope() as session:
        user = session.get(User, user_id)
        if user is None or user.is_guest:
            raise AuthError('Guests do not have a password.')
        if not verify_password(user.password_hash, current):
            raise AuthError('Your current password is incorrect.')
        if current == new:
            raise AuthError('Choose a password different from your current one.')
        user.password_hash = hash_password(new)
        user.session_key = new_session_key()
        session.add(user)
        return user.session_key


def reset_password(email: str, new: str) -> None:
    """Administrator reset from the command line. There is no email-based reset."""
    email = check_email(email)
    check_password(new)
    with session_scope() as session:
        user = session.exec(select(User).where(User.email == email)).first()
        if user is None:
            raise AuthError(f'No account uses {email}.')
        user.password_hash = hash_password(new)
        user.session_key = new_session_key()
        session.add(user)
    throttle.forget_email(email)
    email_throttle.forget_email(email)


def get_user(user_id: int) -> User | None:
    with session_scope() as session:
        return session.get(User, user_id)


def record_sign_in(user_id: int) -> None:
    """Count a sign-in (creating an account counts as the first), so Home can greet a returning person."""
    with session_scope() as session:
        user = session.get(User, user_id)
        if user is not None:
            user.sign_ins = (user.sign_ins or 0) + 1
            user.last_seen_at = utcnow()
            session.add(user)


def touch(user_id: int) -> None:
    with session_scope() as session:
        user = session.get(User, user_id)
        if user is not None:
            user.last_seen_at = utcnow()
            session.add(user)


def delete_user(user_id: int) -> None:
    from rukh.services import vault

    with session_scope() as session:
        session.exec(delete(User).where(col(User.id) == user_id))
    vault.remove_user_files(user_id)


def cleanup_guests(ttl_hours: int | None = None) -> int:
    """Delete guest sessions older than the time limit, with everything they entered."""
    hours = get_settings().guest_ttl_hours if ttl_hours is None else ttl_hours
    cutoff = utcnow() - timedelta(hours=hours)
    with session_scope() as session:
        stale = session.exec(select(User.id).where(col(User.is_guest).is_(True), User.created_at < cutoff)).all()
        if stale:
            session.exec(delete(User).where(col(User.id).in_(list(stale))))
    if stale:
        from rukh.services import vault

        for user_id in stale:
            if user_id is not None:
                vault.remove_user_files(user_id)
    return len(stale)


def guest_expires_in(user: User) -> timedelta:
    limit = user.created_at + timedelta(hours=get_settings().guest_ttl_hours)
    return max(timedelta(0), limit - utcnow())
