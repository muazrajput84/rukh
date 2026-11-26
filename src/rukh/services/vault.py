"""Documents: one checklist for every application.

Academic files can be uploaded once and reused. Identity documents (CNIC, passport, domicile, medical certificate) are
tracked by status and expiry date only: Rukh never stores copies or numbers of them. Files are kept in the data folder
on the computer that runs Rukh, never in the database, and are never sent to an AI service.
"""

from __future__ import annotations

import calendar
import re
import shutil
import uuid
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from sqlmodel import col, select

from rukh.config import get_settings, private
from rukh.db.engine import session_scope
from rukh.db.models import Referee, Statement, User, VaultFile, VaultItem, utcnow
from rukh.services import scholarships

MAX_BYTES = 10 * 1024 * 1024
# Space for one person's documents, so nobody can fill the computer's disk.
MAX_FILES_PER_PERSON = 40
MAX_BYTES_PER_PERSON = 80 * 1024 * 1024
# Guest sessions need no sign-up, so they get less space; an account gets the full amount.
MAX_FILES_PER_GUEST = 10
MAX_BYTES_PER_GUEST = 20 * 1024 * 1024
# Uploads stop while the disk that holds the data folder has less than this free, whoever is uploading.
KEEP_FREE_BYTES = 1024 * 1024 * 1024
ALLOWED = {'pdf': 'application/pdf', 'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png'}
ACCEPT = '.pdf,.jpg,.jpeg,.png'


@dataclass(frozen=True, slots=True)
class ItemSpec:
    key: str
    name: str
    hint: str


APPLICATION = (
    ItemSpec('photo', 'Profile photo', 'Plain background, recent. Also shown on your Home page'),
    ItemSpec('matric', 'Matric certificate', 'Secondary School Certificate (SSC)'),
    ItemSpec('inter', 'Intermediate certificate', 'Higher Secondary School Certificate (HSSC)'),
    ItemSpec('transcripts', 'Transcripts', 'All semesters so far'),
    ItemSpec('degree', 'University degree', 'Final-year letter until you graduate'),
    ItemSpec('english', 'English test result', 'IELTS, TOEFL, PTE or Duolingo English Test'),
    ItemSpec('moi', 'Medium of instruction letter', 'From your university; accepted by some courses'),
    ItemSpec('cv', 'CV', 'From your Rukh resume or a file you upload'),
    ItemSpec('sop', 'Statement of purpose', 'Written in SOP and Letters'),
    ItemSpec('motivation', 'Motivation letter', 'One for each programme'),
    ItemSpec('references', 'Reference letters', 'Two, from teachers who know your work'),
)
IDENTITY = (
    ItemSpec('cnic', 'CNIC', 'Needed for attestation and most forms'),
    ItemSpec('passport', 'Passport', 'Should stay valid for your whole course'),
    ItemSpec('domicile', 'Domicile certificate', 'Asked for by HEC and some government scholarships'),
    ItemSpec('medical', 'Medical certificate', 'Get it within three months of applying'),
)
EXTRAS = (
    ItemSpec('certificates', 'Course certificates', 'Online courses and short trainings'),
    ItemSpec('awards', 'Awards', 'Merit awards, competitions and hackathons'),
    ItemSpec('research', 'Research papers', 'Final year project report, papers or posters'),
    ItemSpec('experience', 'Experience letters', 'Internships and jobs'),
)
# Identity documents without an expiry date: tracked by whether the student has them.
NO_EXPIRY = {'domicile'}
PHOTO_KINDS = {'jpg', 'png'}


@dataclass(frozen=True, slots=True)
class Section:
    key: str
    number: int
    title: str
    intro: str
    keys: tuple[str, ...]


# The order universities and scholarship forms ask for documents in.
SECTIONS = (
    Section('personal', 1, 'Personal and identity',
            'Your photo, plus the official papers most forms ask for. CNIC, passport, domicile and medical '
            'certificate are tracked by date and status only: Rukh never stores copies or numbers of them.',
            ('photo', 'cnic', 'passport', 'domicile', 'medical')),
    Section('education', 2, 'Education',
            'School, college and university records, in order. Keep the names on them the same as on your passport.',
            ('matric', 'inter', 'transcripts', 'degree')),
    Section('english', 3, 'English',
            'One test result, or a medium of instruction letter where a programme accepts it instead.',
            ('english', 'moi')),
    Section('application', 4, 'Application documents',
            'Written for each application. Draft them in Resume and in SOP and Letters; your referees write their '
            'own letters.', ('cv', 'sop', 'motivation', 'references')),
    Section('extras', 5, 'Certificates, awards and research',
            'Not required by your saved scholarships, but they make your profile stronger. Add as many as you like.',
            ('certificates', 'awards', 'research', 'experience')),
)
SPECS = {s.key: s for s in (*APPLICATION, *IDENTITY, *EXTRAS)}
UPLOADABLE = {s.key for s in (*APPLICATION, *EXTRAS)} - {'sop', 'motivation', 'references'}
MULTI = {s.key for s in EXTRAS}
STATUS_LABELS = {'ready': 'Ready', 'draft': 'Draft', 'requested': 'Requested', 'missing': 'Missing',
                 'not-started': 'Not started', 'renew': 'Renew soon', 'expired': 'Expired', 'not-yet': 'Not yet'}
STATUS_TONES = {'ready': 'green', 'draft': 'orange', 'requested': 'orange', 'missing': 'red', 'not-started': '',
                'renew': 'orange', 'expired': 'red', 'not-yet': ''}
PROGRAMME_KEYS = {'cv', 'transcripts', 'degree', 'matric', 'inter', 'photo', 'moi', 'sop', 'motivation', 'references',
                  'english', 'passport', 'cnic', 'medical', 'domicile'}


class VaultError(Exception):
    """A problem the person can fix, with a message safe to show."""


@dataclass(frozen=True, slots=True)
class FileInfo:
    id: int
    filename: str
    size: int
    uploaded: object

    @property
    def size_label(self) -> str:
        if self.size >= 1024 * 1024:
            return f'{self.size / (1024 * 1024):.1f} MB'
        return f'{max(1, round(self.size / 1024))} KB'


@dataclass(frozen=True, slots=True)
class Row:
    key: str
    name: str
    hint: str
    status: str
    detail: str
    files: tuple[FileInfo, ...]
    expires_on: date | None = None
    note: str = ''

    @property
    def ready(self) -> bool:
        return self.status in ('ready', 'renew')

    @property
    def label(self) -> str:
        return STATUS_LABELS.get(self.status, self.status.title())

    @property
    def tone(self) -> str:
        return STATUS_TONES.get(self.status, '')


@dataclass(frozen=True, slots=True)
class CheckResult:
    tone: str  # warn, ok, info
    title: str
    text: str


@dataclass(frozen=True, slots=True)
class Overview:
    application: tuple[Row, ...]
    identity: tuple[Row, ...]
    extras: tuple[Row, ...]
    checks: tuple[CheckResult, ...]

    @property
    def counted(self) -> tuple[Row, ...]:
        return self.application + self.identity

    @property
    def ready(self) -> int:
        return sum(1 for r in self.counted if r.ready)

    @property
    def total(self) -> int:
        return len(self.counted)

    @property
    def percent(self) -> int:
        return round(100 * self.ready / self.total) if self.total else 0

    @property
    def left(self) -> list[Row]:
        return [r for r in self.counted if not r.ready]

    @property
    def warnings(self) -> int:
        return sum(1 for c in self.checks if c.tone == 'warn')

    def row(self, key: str) -> Row | None:
        return next((r for r in (*self.counted, *self.extras) if r.key == key), None)

    def sections(self) -> list[tuple[Section, list[Row]]]:
        rows = {r.key: r for r in (*self.counted, *self.extras)}
        return [(section, [rows[k] for k in section.keys if k in rows]) for section in SECTIONS]


def _folder(user_id: int) -> Path:
    return get_settings().ensure_data_dir() / 'vault' / str(int(user_id))


def _month_year(value: date) -> str:
    return f'{scholarships.MONTHS[value.month - 1]} {value.year}'


def overview(user_id: int, today: date | None = None) -> Overview:
    now = today or date.today()
    d = scholarships.details(user_id)
    intake = date(d.intake_year, 9, 1)
    with session_scope() as session:
        items = {i.key: i for i in session.exec(select(VaultItem).where(VaultItem.user_id == user_id)).all()}
        files: dict[str, list[FileInfo]] = {}
        for f in session.exec(select(VaultFile).where(VaultFile.user_id == user_id)
                              .order_by(col(VaultFile.uploaded_at))).all():
            assert f.id is not None
            files.setdefault(f.item_key, []).append(FileInfo(f.id, f.filename, f.size, f.uploaded_at))
        statements = session.exec(select(Statement).where(Statement.user_id == user_id)).all()
        referees = session.exec(select(Referee).where(Referee.user_id == user_id)).all()
        from rukh.db.models import Resume

        has_resume = session.exec(select(Resume.id).where(Resume.user_id == user_id)).first() is not None

    def explicit(key: str) -> str | None:
        item = items.get(key)
        return item.status if item else None

    rows: list[Row] = []
    for spec in APPLICATION:
        stored = tuple(files.get(spec.key, []))
        status, detail, note = 'missing', 'Not added yet', ''
        if spec.key in ('sop', 'motivation'):
            mine = [s for s in statements if s.kind == spec.key]
            written = max((sum(1 for v in s.parts.values() if len((v or '').split()) >= 20) for s in mine), default=0)
            if explicit(spec.key) == 'ready':
                status, detail = 'ready', 'Marked as final'
            elif mine:
                status, detail = 'draft', f'{written} of 5 parts written'
            else:
                status, detail = 'not-started', 'No draft yet'
        elif spec.key == 'references':
            received = sum(1 for r in referees if r.status == 'uploaded')
            asked = min((r.asked_on for r in referees if r.asked_on), default=None)
            if received >= 2 or explicit(spec.key) == 'ready':
                status, detail = 'ready', f'{received} of 2 received' if received else 'Marked as ready'
            elif referees:
                status, detail = 'requested', f'{received} of 2 received'
                if asked:
                    note = f'Asked on {asked.day} {scholarships.SHORT_MONTHS[asked.month - 1]} with the Referee Kit'
            else:
                status, detail = 'missing', 'No referees asked yet'
        elif stored:
            status, detail = 'ready', stored[-1].filename
        elif spec.key == 'cv' and has_resume:
            status, detail = 'ready', 'Your Rukh resume'
        elif spec.key == 'english' and d.has_english:
            when = f', {d.english_date.day} {scholarships.SHORT_MONTHS[d.english_date.month - 1]} ' \
                   f'{d.english_date.year}' if d.english_date else ''
            status = 'ready'
            detail = f'{scholarships.ENGLISH_TESTS[d.english_test]} {d.english_score}'.strip() + when
        elif spec.key == 'english':
            detail = 'Not taken yet'
        elif explicit(spec.key) == 'ready':
            status, detail = 'ready', 'Marked as ready'
        rows.append(Row(spec.key, spec.name, spec.hint, status, detail, stored, None, note))

    identity: list[Row] = []
    for spec in IDENTITY:
        item = items.get(spec.key)
        expires = item.expires_on if item else None
        if item is None or item.status != 'ready':
            if spec.key == 'medical':
                identity.append(Row(spec.key, spec.name, spec.hint, 'not-yet', spec.hint, ()))
            else:
                identity.append(Row(spec.key, spec.name, spec.hint, 'missing', 'Add when you have it', ()))
            continue
        if spec.key in NO_EXPIRY:
            identity.append(Row(spec.key, spec.name, spec.hint, 'ready', 'You have it', ()))
        elif expires is None:
            identity.append(Row(spec.key, spec.name, spec.hint, 'ready', 'No expiry date added', (), None))
        elif expires < now:
            identity.append(Row(spec.key, spec.name, spec.hint, 'expired', f'Expired in {_month_year(expires)}', (),
                                expires))
        elif spec.key == 'passport' and expires < scholarships._add_years(intake, 2):
            identity.append(Row(spec.key, spec.name, spec.hint, 'renew', f'Valid until {_month_year(expires)}', (),
                                expires))
        else:
            identity.append(Row(spec.key, spec.name, spec.hint, 'ready', f'Valid until {_month_year(expires)}', (),
                                expires))

    extras = []
    for spec in EXTRAS:
        stored = tuple(files.get(spec.key, []))
        detail = f'{len(stored)} file{"s" if len(stored) != 1 else ""}' if stored else 'Nothing added'
        extras.append(Row(spec.key, spec.name, spec.hint, 'ready' if stored else 'missing', detail, stored))

    return Overview(tuple(rows), tuple(identity), tuple(extras), _checks(d, rows, identity, intake, now))


def _norm_name(value: str) -> str:
    return ' '.join(re.sub(r'[^a-z ]', ' ', value.lower()).split())


def _checks(d: scholarships.Details, rows: list[Row], identity: list[Row], intake: date,
            now: date) -> tuple[CheckResult, ...]:
    out: list[CheckResult] = []
    if d.name_passport and d.name_documents:
        if _norm_name(d.name_passport) != _norm_name(d.name_documents):
            out.append(CheckResult('warn', 'Name spelling differs',
                                   f'“{d.name_passport}” on your passport, “{d.name_documents}” on your degree '
                                   'documents. Ask your university or board about a correction before you apply.'))
        else:
            out.append(CheckResult('ok', 'Same name on your documents',
                                   'Your passport and degree documents use the same spelling.'))
    else:
        out.append(CheckResult('info', 'Compare the names on your documents',
                               'Add your name as printed on your passport and on your degree to check the spelling.'))
    passport = next(r for r in identity if r.key == 'passport')
    if passport.expires_on and passport.status in ('renew', 'expired'):
        out.append(CheckResult('warn', 'Passport ends before a two-year course',
                               f'It expires in {_month_year(passport.expires_on)}. Renew it before a visa '
                               'application.'))
    elif passport.expires_on:
        out.append(CheckResult('ok', 'Passport covers a two-year course',
                               f'Valid until {_month_year(passport.expires_on)}.'))
    else:
        out.append(CheckResult('info', 'Get a passport early', 'A new passport can take several weeks. Track its '
                               'expiry date here once you have it.'))
    if d.has_english and d.english_date:
        until = scholarships._add_years(d.english_date, 2)
        if until < intake:
            out.append(CheckResult('warn', 'English result will expire',
                                   f'It is usually accepted until {_month_year(until)}, before a September '
                                   f'{intake.year} start.'))
        else:
            out.append(CheckResult('info', 'English results last about two years',
                                   f'Yours is usually accepted until {_month_year(until)}.'))
    else:
        out.append(CheckResult('info', 'English results last about two years',
                               'Book your test so the result is still valid when you apply.'))
    ready = {r.key for r in rows if r.ready}
    if {'transcripts', 'degree'} <= ready:
        out.append(CheckResult('ok', 'Transcripts and degree letter are both ready',
                               'Check that the name, university and programme are the same on both.'))
    else:
        out.append(CheckResult('info', 'Transcripts and degree letter',
                               'Add both, then check that the name, university and programme match.'))
    cnic = next(r for r in identity if r.key == 'cnic')
    if cnic.expires_on and cnic.expires_on < scholarships._add_years(now, 1):
        out.append(CheckResult('warn', 'CNIC expires soon', f'It expires in {_month_year(cnic.expires_on)}. '
                               'Attestation offices ask for a valid CNIC.'))
    return tuple(out)


def by_scholarship(user_id: int, view: Overview | None = None) -> list[tuple[scholarships.Programme, int, int,
                                                                              list[str]]]:
    """For each saved programme: documents ready, documents counted and the names still missing."""
    view = view or overview(user_id)
    ready = {r.key for r in view.counted if r.ready}
    out = []
    for key in scholarships.saved(user_id):
        programme = scholarships.get(key)
        if programme is None:
            continue
        counted = [doc for doc in programme.documents if doc.key in PROGRAMME_KEYS or doc.key == 'test']
        done = [doc for doc in counted if doc.key in ready]
        missing = [doc.name for doc in counted if doc.key not in ready]
        out.append((programme, len(done), len(counted), missing))
    return out


def needed_by(user_id: int) -> dict[str, list[str]]:
    """For each checklist item, the saved programmes (not yet applied to) that ask for it, by name."""
    out: dict[str, list[str]] = {}
    for key, row in scholarships.saved(user_id).items():
        programme = scholarships.get(key)
        if programme is None or row.status in ('applied', 'result'):
            continue
        for doc in programme.documents:
            names = out.setdefault(doc.key, [])
            if programme.name not in names:
                names.append(programme.name)
    return out


_KEEP_CASE = {'English', 'CV', 'CNIC', 'SOP', 'IELTS', 'TOEFL', 'GRE', 'HAT'}


def lower_first(name: str) -> str:
    """'Reference letters' -> 'reference letters', keeping names such as English and CV as they are."""
    first = name.split(' ', 1)[0]
    if first in _KEEP_CASE or not name[:1].isupper():
        return name
    return name[:1].lower() + name[1:]


def names_list(names: list[str]) -> str:
    """'a, b and c' for running text."""
    names = [lower_first(n) for n in names]
    if len(names) <= 1:
        return ''.join(names)
    return ', '.join(names[:-1]) + ' and ' + names[-1]


def month_end(year: int, month: int) -> date:
    """The last day of a month, so a document that expires in March counts as valid for all of March."""
    return date(year, month, calendar.monthrange(year, month)[1])


def doc_status(view: Overview, key: str) -> tuple[str, str]:
    """How one programme document stands: a label and a tone, for the scholarship page."""
    if key == 'form':
        return 'Fill online', ''
    if key == 'later':
        return 'Later', ''
    if key == 'test':
        return 'Missing', 'red'
    row = view.row(key)
    if row is None:
        return 'Later', ''
    if row.status == 'renew':
        return 'Renew soon', 'orange'
    if row.status == 'expired':
        return 'Expired', 'red'
    if row.status == 'not-yet':
        return 'Not yet', ''
    if row.ready:
        return 'Ready', 'green'
    if key in ('sop', 'motivation'):
        return 'Write it', 'orange'
    if row.status == 'requested':
        return 'Requested', 'orange'
    return 'Missing', 'red'


# Changes


def set_status(user_id: int, key: str, status: str) -> None:
    if key not in SPECS:
        raise VaultError('Unknown document.')
    if status not in ('ready', 'missing', 'draft'):
        raise VaultError('Unknown status.')
    with session_scope() as session:
        item = session.exec(select(VaultItem).where(VaultItem.user_id == user_id, VaultItem.key == key)).first()
        item = item or VaultItem(user_id=user_id, key=key)
        item.status = status
        item.updated_at = utcnow()
        session.add(item)


def set_identity(user_id: int, key: str, have: bool, expires_on: date | None) -> None:
    """Record whether an identity document is in hand and when it expires. Never a number or a copy."""
    if key not in {s.key for s in IDENTITY}:
        raise VaultError('Only identity documents are tracked by date.')
    if expires_on is not None and not date(1990, 1, 1) <= expires_on <= date(2100, 1, 1):
        raise VaultError('Check the expiry date.')
    if key in NO_EXPIRY:
        expires_on = None
    with session_scope() as session:
        item = session.exec(select(VaultItem).where(VaultItem.user_id == user_id, VaultItem.key == key)).first()
        item = item or VaultItem(user_id=user_id, key=key)
        item.status = 'ready' if have else 'missing'
        item.expires_on = expires_on if have else None
        item.updated_at = utcnow()
        session.add(item)


def _kind(filename: str, data: bytes) -> str:
    ext = filename.rsplit('.', 1)[-1].lower() if '.' in filename else ''
    if ext not in ALLOWED:
        raise VaultError('Choose a PDF, JPG or PNG file.')
    if ext == 'pdf' and not data.startswith(b'%PDF'):
        raise VaultError('This file is not a readable PDF.')
    if ext == 'png' and not data.startswith(b'\x89PNG'):
        raise VaultError('This file is not a readable PNG image.')
    if ext in ('jpg', 'jpeg') and not data.startswith(b'\xff\xd8'):
        raise VaultError('This file is not a readable JPG image.')
    return 'jpg' if ext == 'jpeg' else ext


def clean_filename(name: str) -> str:
    base = re.sub(r'[^\w.\- ]', '', name.replace('\\', '/').rsplit('/', 1)[-1]).strip() or 'document'
    return base[:120]


def add_file(user_id: int, key: str, filename: str, data: bytes) -> FileInfo:
    if key not in UPLOADABLE:
        raise VaultError('Files cannot be uploaded for this item. Identity documents are tracked by date only.')
    if not data:
        raise VaultError('This file is empty.')
    if len(data) > MAX_BYTES:
        raise VaultError('Choose a file of up to 10 MB.')
    ext = _kind(filename, data)
    if key == 'photo':
        if ext not in PHOTO_KINDS:
            raise VaultError('Choose a JPG or PNG photo.')
        from rukh.services import photos

        photos.check(data)
    _check_space(user_id, key, len(data))
    folder = _folder(user_id)
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    stored = f'{uuid.uuid4().hex}.{ext}'
    (folder / stored).write_bytes(data)
    private(folder / stored)
    replaced: list[str] = []
    try:
        with session_scope() as session:
            if key not in MULTI:
                for old in session.exec(select(VaultFile).where(VaultFile.user_id == user_id,
                                                                VaultFile.item_key == key)).all():
                    replaced.append(old.stored_name)
                    session.delete(old)
            row = VaultFile(user_id=user_id, item_key=key, filename=clean_filename(filename), stored_name=stored,
                            size=len(data))
            session.add(row)
            session.flush()
            session.refresh(row)
            assert row.id is not None
            info = FileInfo(row.id, row.filename, row.size, row.uploaded_at)
    except Exception:
        # Nothing was saved, so the new file goes and the old one stays where it was.
        (folder / stored).unlink(missing_ok=True)
        raise
    # Old files are removed only once the database no longer points at them.
    for name in replaced:
        _unlink(user_id, name)
    return info


def _check_space(user_id: int, key: str, size: int) -> None:
    """Refuse a file that would take a person past the number of files or the space Rukh allows, or that would leave
    the computer's disk nearly full."""
    with session_scope() as session:
        rows = session.exec(select(VaultFile).where(VaultFile.user_id == user_id)).all()
        owner = session.get(User, user_id)
    guest = bool(owner and owner.is_guest)
    max_files = MAX_FILES_PER_GUEST if guest else MAX_FILES_PER_PERSON
    max_bytes = MAX_BYTES_PER_GUEST if guest else MAX_BYTES_PER_PERSON
    more = ' Create an account in Settings to keep more.' if guest else ''
    kept = [r for r in rows if key in MULTI or r.item_key != key]  # a single-file item replaces its old file
    if len(kept) + 1 > max_files:
        raise VaultError(f'You can keep up to {max_files} files. Remove one you no longer need first.{more}')
    if sum(r.size for r in kept) + size > max_bytes:
        raise VaultError(f'Your documents already use the {max_bytes // (1024 * 1024)} MB Rukh allows. '
                         f'Remove a file you no longer need first.{more}')
    if shutil.disk_usage(get_settings().ensure_data_dir()).free - size < KEEP_FREE_BYTES:
        raise VaultError('The computer running Rukh is almost out of space, so uploads are paused. '
                         'Please tell the Rukh team.')


def stored_path(user_id: int, stored_name: str) -> Path | None:
    """Where a stored file lives, or None for a name Rukh did not make (so no name can point outside the folder)."""
    if not re.fullmatch(r'[0-9a-f]{32}\.(pdf|jpg|png)', stored_name):
        return None
    return _folder(user_id) / stored_name


def _unlink(user_id: int, stored_name: str) -> None:
    path = stored_path(user_id, stored_name)
    if path is not None:
        path.unlink(missing_ok=True)


def read_file(user_id: int, file_id: int) -> tuple[str, bytes, str]:
    with session_scope() as session:
        row = session.get(VaultFile, file_id)
        if row is None or row.user_id != user_id:
            raise VaultError('File not found.')
        name, stored = row.filename, row.stored_name
    path = _folder(user_id) / stored
    if not path.exists():
        raise VaultError('The file is missing from the data folder.')
    ext = stored.rsplit('.', 1)[-1]
    return name, path.read_bytes(), ALLOWED[ext]


def delete_file(user_id: int, file_id: int) -> None:
    with session_scope() as session:
        row = session.get(VaultFile, file_id)
        if row is None or row.user_id != user_id:
            raise VaultError('File not found.')
        _unlink(user_id, row.stored_name)
        session.delete(row)


def delete_item_files(user_id: int, key: str) -> int:
    """Delete every file kept for one checklist item, for example the profile photo. Returns how many went."""
    with session_scope() as session:
        rows = session.exec(select(VaultFile).where(VaultFile.user_id == user_id, VaultFile.item_key == key)).all()
        for row in rows:
            _unlink(user_id, row.stored_name)
            session.delete(row)
        return len(rows)


def remove_user_files(user_id: int) -> None:
    """Delete every stored file of a person. Called when the account is deleted."""
    folder = _folder(user_id)
    shutil.rmtree(folder, ignore_errors=True)


def file_list(user_id: int) -> list[dict[str, object]]:
    with session_scope() as session:
        rows = session.exec(select(VaultFile).where(VaultFile.user_id == user_id)).all()
    return [{'document': SPECS[r.item_key].name if r.item_key in SPECS else r.item_key, 'filename': r.filename,
             'size_bytes': r.size} for r in rows]


def export(user_id: int) -> dict[str, Any]:
    """What the document checklist stores about a person: statuses, expiry months and file names. Never file bytes,
    and identity documents only as a status and an expiry month."""
    view = overview(user_id)
    with session_scope() as session:
        uploaded = {r.id: r.uploaded_at for r in session.exec(select(VaultFile).where(VaultFile.user_id == user_id))}
    files = []
    for row in (*view.application, *view.extras):
        for f in row.files:
            when = uploaded.get(f.id)
            files.append({'document': row.name, 'filename': f.filename, 'size_bytes': f.size,
                          'uploaded_at': when.isoformat() if when else None})
    return {
        'checklist': [{'document': r.name, 'status': r.label, 'detail': r.detail} for r in view.application],
        'identity_documents': [{'document': r.name, 'status': r.label,
                                'expires': r.expires_on.strftime('%Y-%m') if r.expires_on else None}
                               for r in view.identity],
        'files': files,
    }
