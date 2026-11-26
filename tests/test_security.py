"""Security: script injection, sessions, rate limits, uploads, the admin panel, sharing and redaction."""

from __future__ import annotations

import io
import os
import zipfile
import zlib
from typing import Any

import pytest
from nicegui.props import Props
from nicegui.testing import User
from sqlmodel import select

from rukh.config import reset_settings
from rukh.db.engine import session_scope
from rukh.db.models import User as UserRow
from rukh.domain.text import clean_label
from rukh.services import (
    account,
    admin,
    assistant,
    ats,
    auth,
    contact,
    documents,
    limits,
    referees,
    statements,
    vault,
)
from rukh.services.demo import sample_pdf
from rukh.services.redact import redact
from rukh.ui import middleware
from rukh.ui.safety import attr, is_safe
from test_ui import sign_in_demo

pytestmark = pytest.mark.usefixtures('db')

INJECTION = 'x" :a="alert(1)" onclick="alert(2)" b="'


# Script injection through element attributes


def test_props_parser_drops_anything_that_could_run_code() -> None:
    parsed = Props.parse('aria-label="ok" :a="alert(1)" v-html="x" onclick="alert(2)" onmouseover=x innerHTML="<b>" '
                         'href="javascript:alert(3)" src=" JavaScript:x" onsubmit="return false" :done=true')
    assert parsed == {'aria-label': 'ok', 'onsubmit': 'return false', ':done': 'true'}
    assert not is_safe('srcdoc', '<script>')
    assert is_safe('href', 'https://www.coursera.org')
    # Browsers ignore tabs and line breaks inside an address and control characters before it.
    for sneaky in ('java\tscript:alert(1)', 'java\nscript:alert(1)', '\x01javascript:alert(1)',
                   '\x00 data:text/html,x'):
        assert not is_safe('href', sneaky), sneaky


def test_control_characters_never_break_a_page() -> None:
    label = attr('Ali\x00 Khan\x1b')
    parsed = Props.parse(f'aria-label="{label}"')
    assert parsed == {'aria-label': 'Ali  Khan '}
    assert clean_label('Ali\x00 \x07Khan') == 'Ali Khan'


def test_escaped_values_stay_inside_their_quotes() -> None:
    parsed = Props.parse(f'type=button aria-label="Add {attr(INJECTION)} to Skills"')
    assert set(parsed) == {'type', 'aria-label'}
    assert parsed['aria-label'] == f'Add {INJECTION} to Skills'
    assert attr('back\\slash "quote"\nnew line') == 'back\\\\slash \\"quote\\" new line'


def _no_code_props(user: User) -> None:
    for element in user.client.layout.descendants():
        for key in element.props:
            assert not key.startswith(':') and not key.lower().startswith('onclick'), (element, key)


async def test_resume_link_cannot_inject_script(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/resume?add=' + INJECTION)
    await user.should_see('Resume')
    _no_code_props(user)


async def test_a_name_with_quotes_stays_text(user: User) -> None:
    account.prepare_database()
    auth.create_account('Sara "Khan', 'sara.k@example.com', 'a-long-password-1', adult=True, terms=True)
    await user.open('/signin')
    user.find(marker='email').type('sara.k@example.com')
    user.find(marker='password').type('a-long-password-1').trigger('keydown.enter')
    await user.should_see('Welcome to Rukh')
    await user.open('/settings')
    _no_code_props(user)


# Sessions


def test_account_numbers_are_never_reused() -> None:
    first = auth.create_account('Ali Raza', 'ali.raza@example.com', 'a-long-password-1', adult=True, terms=True)
    assert first.id is not None
    auth.delete_user(first.id)
    guest = auth.create_guest()
    assert guest.id is not None and guest.id > first.id
    assert first.session_key and guest.session_key and first.session_key != guest.session_key


def test_changing_the_password_gives_a_new_session_key() -> None:
    user = auth.create_account('Ali Raza', 'ali.raza@example.com', 'a-long-password-1', adult=True, terms=True)
    assert user.id is not None
    key = auth.change_password(user.id, 'a-long-password-1', 'a-new-password-22')
    assert key != user.session_key
    stored = auth.get_user(user.id)
    assert stored is not None and stored.session_key == key
    auth.reset_password('ali.raza@example.com', 'a-third-password-3')
    again = auth.get_user(user.id)
    assert again is not None and again.session_key not in (key, user.session_key)


async def test_other_browsers_are_signed_out_when_the_key_changes(user: User) -> None:
    await sign_in_demo(user)
    demo = auth.authenticate(account.DEMO_EMAIL, 'demo-password-1')
    assert demo.id is not None
    auth.rotate_session_key(demo.id)
    await user.open('/profile')
    await user.should_see('Sign In to Rukh')


async def test_an_open_tab_stops_working_when_the_account_is_deleted(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/profile')
    demo = auth.authenticate(account.DEMO_EMAIL, 'demo-password-1')
    assert demo.id is not None
    auth.delete_user(demo.id)
    user.find('Matches').click()  # a page change inside the open tab, not a new page load
    await user.should_see('Sign In to Rukh')


# Rate limits


def test_failed_sign_ins_lock_one_connection_not_the_account() -> None:
    auth.create_account('Ali Raza', 'ali.raza@example.com', 'a-long-password-1', adult=True, terms=True)
    for _ in range(auth.throttle.limit):
        with pytest.raises(auth.AuthError, match='incorrect'):
            auth.authenticate('ali.raza@example.com', 'wrong-password-0', ip='203.0.113.9')
    with pytest.raises(auth.AuthError, match='Too many attempts'):
        auth.authenticate('ali.raza@example.com', 'a-long-password-1', ip='203.0.113.9')
    # The real owner, on another connection, is not locked out.
    assert auth.authenticate('ali.raza@example.com', 'a-long-password-1', ip='198.51.100.4').email


def test_one_connection_cannot_guess_across_many_emails() -> None:
    for n in range(limits.sign_in_failures.limit):
        with pytest.raises(auth.AuthError, match='incorrect'):
            auth.authenticate(f'person{n}@example.com', 'wrong-password-0', ip='203.0.113.9')
    with pytest.raises(auth.AuthError, match='from this connection'):
        auth.authenticate('someone.else@example.com', 'wrong-password-0', ip='203.0.113.9')


def test_new_accounts_and_guests_are_limited_per_connection() -> None:
    for n in range(limits.new_accounts.limit):
        auth.create_account('Ali Raza', f'ali{n}@example.com', 'a-long-password-1', adult=True, terms=True,
                            ip='203.0.113.9')
    with pytest.raises(auth.AuthError, match='Too many accounts'):
        auth.create_account('Ali Raza', 'one.more@example.com', 'a-long-password-1', adult=True, terms=True,
                            ip='203.0.113.9')
    for _ in range(limits.new_guests.limit):
        auth.create_guest('203.0.113.9')
    with pytest.raises(auth.AuthError, match='Too many guest'):
        auth.create_guest('203.0.113.9')
    assert auth.create_guest('198.51.100.4').is_guest


def test_emails_that_could_change_a_mail_link_are_refused() -> None:
    for bad in ('a@b.co?cc=x%40evil.com', 'a b@example.com', 'a@b', 'x@localhost', 'a"b@example.com'):
        with pytest.raises(auth.AuthError):
            auth.check_email(bad)
    assert auth.check_email(' Sara.Khan+cv@Uni.edu.pk ') == 'sara.khan+cv@uni.edu.pk'


def test_contact_messages_are_limited_per_connection_and_overall() -> None:
    for n in range(limits.contact_per_address.limit):
        contact.send('Sara Ahmed', f'sara{n}@example.com', 'general', 'A real question about Rukh.', ip='203.0.113.9')
    with pytest.raises(contact.ContactError, match='several messages'):
        contact.send('Sara Ahmed', 'new@example.com', 'general', 'A real question about Rukh.', ip='203.0.113.9')


async def test_questions_per_hour_are_limited() -> None:
    user = auth.create_guest()
    assert user.id is not None
    for _ in range(limits.questions_per_person.limit):
        limits.questions_per_person.hit(str(user.id))
    reply = await assistant.answer(user.id, 'What should I learn first?')
    assert 'short break' in reply.text


async def test_a_link_can_fill_ask_rukh_but_not_send(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/assistant?q=Send this for me please')
    await user.should_see('Ask Rukh')
    demo = auth.authenticate(account.DEMO_EMAIL, 'demo-password-1')
    assert demo.id is not None
    assert assistant.list_threads(demo.id) == []


# Uploads


def test_word_bombs_are_refused_before_reading() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('word/document.xml', b'<a>' + b'0' * (60 * 1024 * 1024) + b'</a>')
    with pytest.raises(documents.DocumentError, match='too large'):
        documents.extract_text('cv.docx', buffer.getvalue())


def _one_page_pdf(content: bytes, stream_dict: bytes) -> bytes:
    """A small but complete PDF whose only page draws the given content stream."""
    objects = [
        b'<</Type/Catalog/Pages 2 0 R>>',
        b'<</Type/Pages/Kids[3 0 R]/Count 1>>',
        b'<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<<>>>>',
        b'<</Length ' + str(len(content)).encode() + stream_dict + b'>>stream\n' + content + b'\nendstream',
    ]
    out = bytearray(b'%PDF-1.4\n')
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f'{number} 0 obj\n'.encode() + body + b'\nendobj\n'
    start = len(out)
    out += f'xref\n0 {len(objects) + 1}\n0000000000 65535 f \n'.encode()
    out += b''.join(f'{offset:010d} 00000 n \n'.encode() for offset in offsets)
    out += f'trailer<</Size {len(objects) + 1}/Root 1 0 R>>\nstartxref\n{start}\n%%EOF'.encode()
    return bytes(out)


BIG = 100 * 1024 * 1024


@pytest.mark.parametrize('content, stream_dict', [
    (zlib.compress(b'BT ET ' * (BIG // 6), 9), b'/Filter/FlateDecode'),
    (zlib.compress(b' ' * BIG, 9).hex().encode() + b'>', b'/Filter[/ASCIIHexDecode/FlateDecode]'),
    (b'\x81 ' * 400_000 + b'\x80', b'/Filter/RunLengthDecode'),
    (b'\x00' * 64, b'/Filter/CCITTFaxDecode/DecodeParms<</K -1/Columns 100000>>'),
], ids=['zip', 'hex-then-zip', 'run-length', 'fax'])
def test_the_reader_stops_any_part_that_unpacks_too_much(content: bytes, stream_dict: bytes) -> None:
    pdf = _one_page_pdf(content, stream_dict)
    assert len(pdf) < documents.MAX_UPLOAD_BYTES
    with pytest.raises(documents.DocumentError, match='too complex'):
        documents.extract_text('cv.pdf', pdf)
    # The budget belongs to that one upload: a normal CV read straight afterwards is fine.
    assert 'Experience' in documents.extract_text('cv.pdf', sample_pdf('Experience')).text


async def test_limits_hold_in_the_worker_threads_uploads_use() -> None:
    import asyncio

    bomb = _one_page_pdf(zlib.compress(b'BT ET ' * (BIG // 6), 9), b'/Filter/FlateDecode')
    good = sample_pdf('Experience')
    results = await asyncio.gather(*(asyncio.to_thread(documents.extract_text, 'cv.pdf', data)
                                     for data in (bomb, good, bomb, good)), return_exceptions=True)
    assert [type(r).__name__ for r in results] == ['DocumentError', 'Extracted', 'DocumentError', 'Extracted']


def test_the_budget_covers_every_part_together() -> None:
    from pdfminer.pdftypes import PDFStream
    from pdfminer.psparser import LIT

    part = zlib.compress(b'0' * (documents.MAX_EXPANDED_BYTES // 2 + 1000), 9)
    first, second = (PDFStream({'Filter': LIT('FlateDecode')}, part) for _ in range(2))
    with documents._reading_budget():
        assert len(first.get_data()) > documents.MAX_EXPANDED_BYTES // 2  # each part alone is under the limit
        with pytest.raises(documents._TooComplex):
            second.get_data()
    # Outside an upload the reader works as normal.
    assert len(PDFStream({'Filter': LIT('FlateDecode')}, part).get_data()) > documents.MAX_EXPANDED_BYTES // 2


def test_too_much_page_content_is_refused_before_it_is_read() -> None:
    line = b'BT /F1 12 Tf 72 450 Td (Hello) Tj ET\n'
    pdf = _one_page_pdf(line * (documents.MAX_PAGE_CONTENT_BYTES // len(line) + 10), b'/Filter/FlateDecode')
    pdf = pdf.replace(b'/Filter/FlateDecode', b'')  # plain content, no packing tricks at all
    assert len(pdf) < documents.MAX_UPLOAD_BYTES
    with pytest.raises(documents.DocumentError, match='too complex'):
        documents.extract_text('cv.pdf', pdf)


def test_reading_one_upload_has_a_time_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(documents, 'READ_SECONDS', 0.0)
    line = b'BT /F1 12 Tf 72 450 Td (Hello) Tj ET\n'
    with pytest.raises(documents.DocumentError, match='too complex'):
        documents.extract_text('cv.pdf', _one_page_pdf(line * 2000, b''))


def test_a_large_photo_does_not_count_against_the_limit() -> None:
    photo = zlib.compress(bytes(3000 * 3000 * 3), 9)  # 27 MB once unpacked, but text reading never unpacks it
    page = b'q 200 0 0 200 50 500 cm /Im1 Do Q BT /F1 12 Tf 72 450 Td (Ali Raza Software Engineer) Tj ET'
    pdf = _one_page_pdf(page, b'')
    pdf = pdf.replace(b'/Resources<<>>', b'/Resources<</XObject<</Im1 5 0 R>>/Font<</F1 6 0 R>>>>')
    image = (b'<</Type/XObject/Subtype/Image/Width 3000/Height 3000/ColorSpace/DeviceRGB/BitsPerComponent 8'
             b'/Filter/FlateDecode/Length ' + str(len(photo)).encode() + b'>>')
    extra = (b'5 0 obj\n' + image + b'stream\n' + photo + b'\nendstream\nendobj\n'
             b'6 0 obj\n<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>\nendobj\n')
    pdf = pdf.replace(b'xref', extra + b'xref', 1)  # pdfminer finds the extra objects even with offsets out of date
    assert 'Ali Raza' in documents.extract_text('cv.pdf', pdf).text


def test_cv_uploads_per_hour_are_limited() -> None:
    from rukh.services import resume

    user = auth.create_guest()
    assert user.id is not None
    cv = sample_pdf('Python developer with SQL')
    for _ in range(limits.cv_reads_per_person.limit):
        resume.store_upload(user.id, 'cv.pdf', cv)
    with pytest.raises(documents.DocumentError, match='a lot of files'):
        resume.store_upload(user.id, 'cv.pdf', cv)


def test_each_person_has_a_document_quota(monkeypatch: pytest.MonkeyPatch) -> None:
    user = auth.create_guest()
    assert user.id is not None
    monkeypatch.setattr(vault, 'MAX_FILES_PER_GUEST', 3)
    for n in range(3):
        vault.add_file(user.id, 'certificates', f'certificate-{n}.pdf', sample_pdf('Certificate'))
    with pytest.raises(vault.VaultError, match=r'up to 3 files.*Create an account'):
        vault.add_file(user.id, 'certificates', 'one-more.pdf', sample_pdf('Certificate'))
    # Replacing a single-file item does not count as an extra file.
    monkeypatch.setattr(vault, 'MAX_FILES_PER_GUEST', 4)
    vault.add_file(user.id, 'transcripts', 'transcripts.pdf', sample_pdf('Transcripts'))
    vault.add_file(user.id, 'transcripts', 'transcripts-2.pdf', sample_pdf('Transcripts'))
    # A full account gets more room than a guest.
    member = auth.create_account('Quota Test', 'quota@example.com', 'a long password 1', adult=True, terms=True)
    assert member.id is not None
    monkeypatch.setattr(vault, 'MAX_FILES_PER_PERSON', 5)
    for n in range(5):
        vault.add_file(member.id, 'certificates', f'certificate-{n}.pdf', sample_pdf('Certificate'))
    with pytest.raises(vault.VaultError, match='up to 5 files'):
        vault.add_file(member.id, 'certificates', 'one-more.pdf', sample_pdf('Certificate'))


def test_uploads_pause_before_the_disk_is_full(monkeypatch: pytest.MonkeyPatch) -> None:
    user = auth.create_guest()
    assert user.id is not None
    monkeypatch.setattr(vault, 'KEEP_FREE_BYTES', 10 ** 18)
    with pytest.raises(vault.VaultError, match='almost out of space'):
        vault.add_file(user.id, 'certificates', 'certificate.pdf', sample_pdf('Certificate'))


def test_records_per_person_are_capped() -> None:
    user = auth.create_guest()
    assert user.id is not None
    for n in range(statements.MAX_DRAFTS):
        statements.create(user.id, 'sop', title=f'Programme {n}')
    with pytest.raises(statements.StatementError, match='up to'):
        statements.create(user.id, 'sop', title='One more programme')
    for n in range(referees.MAX_REFEREES):
        referees.add(user.id, f'Dr Referee {n}')
    with pytest.raises(referees.RefereeError, match='up to'):
        referees.add(user.id, 'Dr One More')
    for _ in range(ats.KEEP_CHECKS + 3):
        ats.run_check(user.id, 'Python SQL projects', 'We need Python and SQL.', 'Data Analyst')
    from sqlmodel import select

    from rukh.db.engine import session_scope
    from rukh.db.models import ATSCheck

    with session_scope() as session:
        assert len(session.exec(select(ATSCheck).where(ATSCheck.user_id == user.id)).all()) == ats.KEEP_CHECKS


# The web server layer


async def _call(headers: dict[str, str], scheme: str = 'http', body: bytes = b'') -> tuple[int, dict[str, str]]:
    sent: list[dict[str, Any]] = []

    async def app(scope: Any, receive: Any, send: Any) -> None:
        await receive()
        await send({'type': 'http.response.start', 'status': 200, 'headers': [(b'server', b'uvicorn')]})
        await send({'type': 'http.response.body', 'body': b'ok'})

    scope = {'type': 'http', 'scheme': scheme, 'method': 'POST', 'path': '/',
             'headers': [(k.encode(), v.encode()) for k, v in headers.items()]}
    messages = iter([{'type': 'http.request', 'body': body, 'more_body': False}])

    async def receive() -> dict[str, Any]:
        return next(messages)

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    await middleware.SecurityMiddleware(app)(scope, receive, send)
    start = sent[0]
    return start['status'], {k.decode(): v.decode() for k, v in start['headers']}


async def test_unknown_host_names_are_refused() -> None:
    status, _ = await _call({'host': 'attacker.example'})
    assert status == 400
    for host in ('localhost:8080', '127.0.0.1:8080', '[::1]:8080', 'calm-sea-abc.trycloudflare.com'):
        status, _ = await _call({'host': host})
        assert status == 200, host
    assert not middleware.host_allowed('trycloudflare.com.attacker.example')


async def test_large_bodies_are_refused_and_headers_are_set() -> None:
    status, _ = await _call({'host': 'localhost', 'content-length': str(middleware.MAX_BODY_BYTES + 1)})
    assert status == 413
    status, headers = await _call({'host': 'localhost'}, body=b'x' * 10)
    assert status == 200
    assert "frame-ancestors 'none'" in headers['content-security-policy']
    assert headers['x-frame-options'] == 'DENY' and headers['x-content-type-options'] == 'nosniff'
    assert 'server' not in headers and 'strict-transport-security' not in headers
    _, secure = await _call({'host': 'calm-sea-abc.trycloudflare.com'}, scheme='https')
    assert secure['strict-transport-security'].startswith('max-age=')


async def test_streamed_bodies_are_counted_too() -> None:
    sent: list[dict[str, Any]] = []
    chunk = b'x' * (6 * 1024 * 1024)
    messages = iter([{'type': 'http.request', 'body': chunk, 'more_body': True},
                     {'type': 'http.request', 'body': chunk, 'more_body': False}])

    async def app(scope: Any, receive: Any, send: Any) -> None:
        while (await receive()).get('more_body'):
            pass
        await send({'type': 'http.response.start', 'status': 200, 'headers': []})
        await send({'type': 'http.response.body', 'body': b'ok'})

    async def receive() -> dict[str, Any]:
        return next(messages)

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    scope = {'type': 'http', 'scheme': 'http', 'method': 'POST', 'path': '/upload',
             'headers': [(b'host', b'localhost'), (b'transfer-encoding', b'chunked')]}
    await middleware.SecurityMiddleware(app)(scope, receive, send)
    assert sent[0]['status'] == 413


async def test_pages_carry_the_security_headers(user: User) -> None:
    response = await user.http_client.get('/signin')
    assert response.status_code == 200
    assert "default-src 'self'" in response.headers['content-security-policy']


# Administrators


def test_admin_actions_check_the_role_again() -> None:
    owner = account.create_demo_admin('demo-password-1')
    student = auth.create_account('Ali Raza', 'ali.raza@example.com', 'a-long-password-1', adult=True, terms=True)
    assert owner.id is not None and student.id is not None
    with pytest.raises(admin.AdminError, match='Only administrators'):
        admin.set_admin(student, student.id, True)
    admin.set_admin(owner, student.id, True)
    promoted = auth.get_user(student.id)
    assert promoted is not None and promoted.is_admin
    admin.set_admin(promoted, owner.id, False)
    # The old admin's stale copy can no longer act.
    with pytest.raises(admin.AdminError, match='Only administrators'):
        admin.set_admin(owner, student.id, False)


async def test_a_removed_administrator_cannot_keep_reading_accounts(user: User) -> None:
    account.prepare_database()
    account.create_demo_account('demo-password-1')
    owner = account.create_demo_admin('demo-password-1')
    await user.open('/signin')
    user.find(marker='email').type(account.DEMO_ADMIN_EMAIL)
    user.find(marker='password').type('demo-password-1').trigger('keydown.enter')
    await user.should_see('Needs attention')
    await user.open('/admin?section=users')
    await user.should_see(account.DEMO_EMAIL)
    with session_scope() as db:  # another administrator removes the role while this tab stays open
        row = db.get(UserRow, owner.id)
        assert row is not None
        row.is_admin = False
        db.add(row)
    user.find('Students').click()
    await user.should_not_see(account.DEMO_EMAIL)
    await user.should_not_see('cannot open a student’s resume')


def test_the_last_administrator_cannot_be_removed(monkeypatch: pytest.MonkeyPatch) -> None:
    owner = account.create_demo_admin('demo-password-1')
    other = auth.create_account('Ali Raza', 'ali.raza@example.com', 'a-long-password-1', adult=True, terms=True)
    assert owner.id is not None and other.id is not None
    with pytest.raises(admin.AdminError, match='own admin role'):
        admin.set_admin(owner, owner.id, False)
    # Two administrators removing each other at the same moment must still leave one. Simulate the second request
    # arriving before the first one's change is visible to its role check.
    admin.set_admin(owner, other.id, True)
    second = auth.get_user(other.id)
    assert second is not None
    admin.set_admin(second, owner.id, False)
    monkeypatch.setattr(admin, 'require_admin', lambda actor: actor)
    with pytest.raises(admin.AdminError, match='at least one administrator'):
        admin.set_admin(owner, other.id, False)


async def test_link_checker_never_reaches_this_computer() -> None:
    for url in ('https://127.0.0.1/', 'https://localhost:8080/', 'http://example.com/', 'https://10.1.2.3/x',
                'https://[::1]/', 'https://192.168.1.10/'):
        assert not await admin.public_address(url), url


# Demo accounts and sharing


def test_a_published_demo_password_is_locked_until_env_sets_one(tmp_path: Any,
                                                                monkeypatch: pytest.MonkeyPatch) -> None:
    account.create_demo_account('rukh-demo-2026')
    account.create_demo_admin('rukh-demo-2026')
    message = account.secure_demo_accounts()
    assert message is not None and 'locked' in message and 'rukh-' not in message.replace('rukh-demo', '')
    for email in (account.DEMO_EMAIL, account.DEMO_ADMIN_EMAIL):
        with pytest.raises(auth.AuthError):
            auth.authenticate(email, 'rukh-demo-2026')
    assert account.secure_demo_accounts() is None
    # Once .env has the fixed password, the next start gives it to the demo student.
    monkeypatch.setenv('RUKH_DEMO_PASSWORD', 'fixed-demo-pass-1')
    reset_settings()
    account.apply_fixed_accounts()
    assert auth.authenticate(account.DEMO_EMAIL, 'fixed-demo-pass-1').email == account.DEMO_EMAIL
    details = (tmp_path / 'var' / account.DEMO_DETAILS_FILE).read_text(encoding='utf-8')
    assert 'fixed-demo-pass-1' not in details and 'RUKH_DEMO_PASSWORD' in details
    if os.name == 'posix':
        assert oct((tmp_path / 'var' / account.DEMO_DETAILS_FILE).stat().st_mode & 0o777) == '0o600'


def test_seed_never_makes_up_a_password(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    from rukh.cli import main

    monkeypatch.delenv('RUKH_DEMO_PASSWORD', raising=False)
    reset_settings()
    assert main(['seed', '--demo']) == 0
    out = capsys.readouterr().out
    assert 'needs a password' in out and 'RUKH_DEMO_PASSWORD' in out
    with session_scope() as session:
        assert session.exec(select(UserRow).where(UserRow.email == account.DEMO_EMAIL)).first() is None
    monkeypatch.setenv('RUKH_DEMO_PASSWORD', 'fixed-demo-pass-1')
    reset_settings()
    assert main(['seed', '--demo']) == 0
    out = capsys.readouterr().out
    assert f'Demo student ready: {account.DEMO_EMAIL} / the password you set' in out and 'fixed-demo' not in out
    assert 'admin@example.com' not in out  # the demo administrator is gone: the owner sets up their own
    assert main(['share-check']) == 0
    assert 'Anyone who has the link' in capsys.readouterr().out


def test_the_owner_sets_up_their_own_administrator(capsys: pytest.CaptureFixture[str],
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    from rukh.cli import main

    account.create_demo_account('demo-password-1')
    account.create_demo_admin('demo-password-1')
    account.save_demo_details()
    (account.get_settings().ensure_data_dir() / account.DEMO_DETAILS_FILE).write_text(
        '  Student login:        muaz.rajput@example.com   password demo-password-1\n'
        '  Administrator login:  admin@example.com         password demo-password-1\n', encoding='utf-8')
    assert not account.owner_ready()
    # Typed twice, hidden; a mismatch and a short password are asked again.
    answers = iter(['first-password-1', 'different-pass-2', 'short', 'short', 'my own password 9', 'my own password 9'])
    monkeypatch.setattr('getpass.getpass', lambda prompt='': next(answers))
    monkeypatch.setattr('sys.stdin.isatty', lambda: True)
    assert main(['setup-owner', '--ask']) == 0
    out = capsys.readouterr().out
    assert 'different' in out and 'at least 10 characters' in out and 'my own password' not in out
    owner = auth.authenticate('muazrajput84@gmail.com', 'my own password 9')
    assert owner.is_admin and owner.name == 'Muhammad Muaz'
    assert account.owner_ready()
    # The demo administrator, whose password nobody chose, is gone, and so is its line in the details file.
    with pytest.raises(auth.AuthError):
        auth.authenticate(account.DEMO_ADMIN_EMAIL, 'demo-password-1')
    details = (account.get_settings().ensure_data_dir() / account.DEMO_DETAILS_FILE).read_text(encoding='utf-8')
    assert 'admin@example.com' not in details and 'muaz.rajput@example.com' in details
    # Running it again changes nothing and asks nothing.
    assert main(['setup-owner']) == 0
    assert 'Administrator account: muazrajput84@gmail.com' in capsys.readouterr().out


def test_an_account_squatting_the_owner_email_does_not_become_administrator(
        capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    """Sign-up has no email check, so someone else could register the owner's address first. Setting up the owner
    replaces that account's password with the one in .env, so only the person running Rukh can sign in as the
    administrator."""
    from rukh.cli import main

    auth.create_account('Someone Else', 'muazrajput84@gmail.com', 'a squatter pass 1', adult=True, terms=True)
    monkeypatch.setenv('RUKH_ADMIN_PASSWORD', 'the owner pass 1')
    reset_settings()
    assert main(['setup-owner']) == 0
    out = capsys.readouterr().out
    assert 'old password stops working' in out and 'the owner pass 1' not in out
    with pytest.raises(auth.AuthError):
        auth.authenticate('muazrajput84@gmail.com', 'a squatter pass 1')
    assert auth.authenticate('muazrajput84@gmail.com', 'the owner pass 1').is_admin


def test_setup_owner_never_waits_when_nobody_can_type(capsys: pytest.CaptureFixture[str],
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    from rukh.cli import main

    monkeypatch.setattr('sys.stdin.isatty', lambda: False)
    assert main(['setup-owner', '--ask']) == 1
    assert 'uv run rukh setup-owner' in capsys.readouterr().out
    assert not account.owner_exists()


def test_the_administrator_uses_the_fixed_password_from_env(capsys: pytest.CaptureFixture[str],
                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    from rukh.cli import main

    monkeypatch.delenv('RUKH_ADMIN_PASSWORD', raising=False)
    monkeypatch.delenv('RUKH_OWNER_PASSWORD', raising=False)
    reset_settings()
    assert main(['setup-owner']) == 0
    assert 'No administrator password yet' in capsys.readouterr().out
    assert not account.owner_exists()  # nothing random was made up
    monkeypatch.setenv('RUKH_ADMIN_PASSWORD', 'first fixed pass 1')
    reset_settings()
    assert main(['setup-owner']) == 0
    assert 'first fixed pass 1' not in capsys.readouterr().out
    assert auth.authenticate('muazrajput84@gmail.com', 'first fixed pass 1').is_admin
    assert not (account.get_settings().ensure_data_dir() / account.ADMIN_DETAILS_FILE).exists()
    # A new password in .env is applied on request (and at every start); the old one stops working.
    monkeypatch.setenv('RUKH_ADMIN_PASSWORD', 'second fixed pass 2')
    reset_settings()
    assert main(['setup-owner', '--new-password']) == 0
    assert 'Administrator: muazrajput84@gmail.com' in capsys.readouterr().out
    with pytest.raises(auth.AuthError):
        auth.authenticate('muazrajput84@gmail.com', 'first fixed pass 1')
    assert auth.authenticate('muazrajput84@gmail.com', 'second fixed pass 2').is_admin


def test_secret_and_database_are_private(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    if os.name != 'posix':
        pytest.skip('file modes are POSIX only')
    from rukh.config import get_settings, reset_settings

    monkeypatch.setenv('RUKH_STORAGE_SECRET', '')
    reset_settings()
    get_settings().resolve_storage_secret()
    assert oct((tmp_path / 'var' / 'secret.key').stat().st_mode & 0o777) == '0o600'
    assert oct((tmp_path / 'var' / 'rukh.db').stat().st_mode & 0o777) == '0o600'


# Redaction before cloud AI


@pytest.mark.parametrize(('text', 'kept'), [
    ('my name is ali khan and I want a job', 'my name is [NAME] and I want a job'),
    ('I am Ali Khan from Multan', 'I am [NAME] from Multan'),
    ('I am interested in AI', 'I am interested in AI'),
    ('Call (0300) 1234567 or +92 (300) 1234567', 'Call [PHONE] or [PHONE]'),
    ('0300.1234567 and wa.me/923001234567', '[PHONE] and [PROFILE LINK]'),
    ('passport AB1234567, CNIC 12345 1234567 1', 'passport [ID NUMBER], CNIC [ID NUMBER]'),
    ('BS from 2019-2023, IELTS 7.5 in 2024', 'BS from 2019-2023, IELTS 7.5 in 2024'),
])
def test_redaction_removes_personal_details(text: str, kept: str) -> None:
    assert redact(text).text == kept


def test_referee_and_resume_names_are_redacted_too() -> None:
    from rukh.services import resume
    from rukh.services.redact import known_names

    user = auth.create_guest()
    assert user.id is not None
    referees.add(user.id, 'Dr Farah Siddiqui')
    data, _, _ = resume.get(user.id)
    data['contact']['name'] = 'Bilal Ahmed'
    resume.save(user.id, data)
    names = known_names(user.id, 'Guest')
    assert 'Dr Farah Siddiqui' in names and 'Bilal Ahmed' in names and 'Guest' not in names
    assert redact('Farah said Bilal is ready', names).text == '[NAME] said [NAME] is ready'
