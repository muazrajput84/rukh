"""Messages sent from the About page. Only administrators can read them; Rukh never emails anyone."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlmodel import col, select

from rukh.db.engine import session_scope
from rukh.db.models import ContactMessage
from rukh.domain.text import clean_label
from rukh.services import auth, limits

TOPICS = {'general': 'General question', 'feedback': 'Feedback on Rukh', 'data': 'My data and privacy',
          'partnership': 'University or partnership', 'problem': 'Something is not working'}
MIN_MESSAGE = 10
MAX_MESSAGE = 3000
LIMIT_PER_HOUR = limits.contact_per_email.limit


class ContactError(Exception):
    """A problem the person can fix, with a message safe to show."""


@dataclass(frozen=True, slots=True)
class Message:
    id: int
    name: str
    email: str
    topic: str
    text: str
    status: str
    created_at: datetime

    @property
    def topic_label(self) -> str:
        return TOPICS.get(self.topic, 'General question')


def send(name: str, email: str, topic: str, message: str, user_id: int | None = None, ip: str = '') -> Message:
    clean_name = clean_label(name, 120)
    if len(clean_name) < 2:
        raise ContactError('Enter your name.')
    try:
        clean_email = auth.check_email(email)
    except auth.AuthError as error:
        raise ContactError(str(error)) from error
    if topic not in TOPICS:
        topic = 'general'
    text = (message or '').strip()
    if len(text) < MIN_MESSAGE:
        raise ContactError('Write a little more so we can help, at least a sentence.')
    if len(text) > MAX_MESSAGE:
        raise ContactError(f'Keep your message under {MAX_MESSAGE} characters.')
    # Every limit is checked before any is counted, so a refused message does not use up anyone's allowance.
    if not limits.contact_per_email.allowed(clean_email) or (ip and not limits.contact_per_address.allowed(ip)):
        raise ContactError('You have sent several messages in the last hour. Please try again later.')
    if not limits.contact_everyone.allowed('all'):
        raise ContactError('The team has received many messages this hour. Please try again later.')
    limits.contact_per_email.hit(clean_email)
    if ip:
        limits.contact_per_address.hit(ip)
    limits.contact_everyone.hit('all')
    with session_scope() as session:
        row = ContactMessage(user_id=user_id, name=clean_name, email=clean_email, topic=topic, message=text)
        session.add(row)
        session.flush()
        session.refresh(row)
        return _view(row)


def _view(row: ContactMessage) -> Message:
    assert row.id is not None
    return Message(row.id, row.name, row.email, row.topic, row.message, row.status, row.created_at)


def inbox(status: str | None = None, limit: int = 200) -> list[Message]:
    with session_scope() as session:
        query = select(ContactMessage).order_by(col(ContactMessage.created_at).desc()).limit(limit)
        if status:
            query = query.where(ContactMessage.status == status)
        return [_view(r) for r in session.exec(query).all()]


def set_status(message_id: int, status: str) -> None:
    if status not in ('new', 'done'):
        raise ContactError('Unknown status.')
    with session_scope() as session:
        row = session.get(ContactMessage, message_id)
        if row is None:
            raise ContactError('Message not found.')
        row.status = status
        session.add(row)


def delete(message_id: int) -> None:
    with session_scope() as session:
        row = session.get(ContactMessage, message_id)
        if row is not None:
            session.delete(row)


def count_new() -> int:
    with session_scope() as session:
        return len(session.exec(select(ContactMessage.id).where(ContactMessage.status == 'new')).all())


def export(user_id: int) -> dict[str, object]:
    with session_scope() as session:
        rows = session.exec(select(ContactMessage).where(ContactMessage.user_id == user_id)).all()
    return {'contact_messages': [{'topic': r.topic, 'message': r.message, 'status': r.status,
                                  'date': r.created_at.isoformat()} for r in rows]}
