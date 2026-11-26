"""Statements of purpose and motivation letters, written by the student in five guided parts.

Rukh gives feedback on the words (checks for a generic opening, the wrong country, repeated words, evidence,
structure and the word limit). It never writes the statement, because programmes expect the applicant's own work.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from functools import cache
from typing import Any, NamedTuple, Protocol

from sqlmodel import col, select

from rukh.db.engine import session_scope
from rukh.db.models import Statement, utcnow
from rukh.services import scholarships

KINDS = {'sop': 'Statement of purpose', 'motivation': 'Motivation letter'}
DEFAULT_LIMITS = {'sop': 800, 'motivation': 1000}
MIN_LIMIT, MAX_LIMIT = 100, 5000
WRITTEN_WORDS = 20
"""A part counts as written from this many words (the Documents checklist uses the same rule)."""
MAX_PART_CHARS = 12_000


@dataclass(frozen=True, slots=True)
class PartSpec:
    key: str
    number: int
    title: str
    question: str
    prompts: tuple[str, ...]


PARTS = (
    PartSpec('goal', 1, 'Your goal', 'What do you want to study, and what do you want to do after?',
             ('Name the subject and the kind of work you want.', 'Keep it to three or four sentences.')),
    PartSpec('why', 2, 'Why this subject', 'What made you choose this subject?',
             ('Describe one moment or problem that got you started.', 'Avoid broad claims; show a real example.')),
    PartSpec('done', 3, 'What you have done', 'What have you done so far that prepares you?',
             ('Pick one course, project or internship.', 'Say what you did, how, and what came of it.',
              'Numbers help, if they are true.')),
    PartSpec('programme', 4, 'Why this programme', 'Why this programme, university and country?',
             ('Name modules or teachers that match your goal.', 'Write this part again for each programme.')),
    PartSpec('after', 5, 'After you finish', 'How will you use what you learn, back in Pakistan or elsewhere?',
             ('Be specific about the work you want to do.', 'Link it to the goal in part 1.')),
)
PART_KEYS = tuple(p.key for p in PARTS)
PART_BY_KEY = {p.key: p for p in PARTS}


class StatementError(Exception):
    """A problem the person can fix, with a message safe to show."""


class _HasParts(Protocol):
    """A Draft or a Statement row: anything with the fields the checks read."""

    @property
    def kind(self) -> str: ...

    @property
    def title(self) -> str: ...

    @property
    def scholarship_key(self) -> str: ...

    @property
    def word_limit(self) -> int: ...

    @property
    def parts(self) -> dict[str, str]: ...


def word_count(value: str | None) -> int:
    return len((value or '').split())


def _clean_parts(parts: dict[str, Any] | None) -> dict[str, str]:
    parts = parts or {}
    return {k: str(parts.get(k) or '') for k in PART_KEYS}


@dataclass(frozen=True, slots=True)
class Draft:
    id: int
    kind: str
    title: str
    scholarship_key: str
    word_limit: int
    parts: dict[str, str] = field(default_factory=dict)
    created_at: datetime | None = None
    updated_at: datetime | None = None

    @property
    def kind_label(self) -> str:
        return KINDS.get(self.kind, 'Statement')

    @property
    def words(self) -> int:
        return sum(word_count(v) for v in self.parts.values())

    def part_words(self, key: str) -> int:
        return word_count(self.parts.get(key))

    def written(self, key: str) -> bool:
        return self.part_words(key) >= WRITTEN_WORDS

    @property
    def parts_written(self) -> int:
        return sum(1 for k in PART_KEYS if self.written(k))

    @property
    def programme(self) -> scholarships.Programme | None:
        return scholarships.get(self.scholarship_key) if self.scholarship_key else None


class Progress(NamedTuple):
    """How far one statement has got, for other pages (Home, Documents)."""

    kind: str
    title: str
    parts_written: int
    words: int


def _view(row: Statement) -> Draft:
    assert row.id is not None
    return Draft(row.id, row.kind, row.title, row.scholarship_key, row.word_limit, _clean_parts(row.parts),
                 row.created_at, row.updated_at)


# Reading


def drafts(user_id: int, kind: str | None = None) -> list[Draft]:
    """The person's statements, oldest first, optionally of one kind."""
    with session_scope() as session:
        query = select(Statement).where(Statement.user_id == user_id)
        if kind is not None:
            query = query.where(Statement.kind == kind)
        rows = session.exec(query.order_by(col(Statement.created_at), col(Statement.id))).all()
        return [_view(r) for r in rows]


def get(user_id: int, statement_id: int) -> Draft | None:
    with session_scope() as session:
        row = session.get(Statement, statement_id)
        if row is None or row.user_id != user_id:
            return None
        return _view(row)


def progress(user_id: int) -> list[Progress]:
    return [Progress(d.kind, d.title, d.parts_written, d.words) for d in drafts(user_id)]


# Changes


def _clean_title(value: str) -> str:
    return ' '.join((value or '').split())[:160]


MAX_DRAFTS = 30


def create(user_id: int, kind: str, *, scholarship_key: str = '', title: str = '',
           word_limit: int | None = None) -> Draft:
    """A new, empty draft for a saved scholarship or for a programme the person types."""
    if kind not in KINDS:
        raise StatementError('Choose a statement of purpose or a motivation letter.')
    programme = scholarships.get(scholarship_key) if scholarship_key else None
    if scholarship_key and programme is None:
        raise StatementError('That scholarship is not in Rukh’s list.')
    name = _clean_title(title) or (programme.name if programme else '')
    if not name:
        raise StatementError('Choose a saved scholarship or type the programme name.')
    limit = _check_limit(word_limit if word_limit is not None else DEFAULT_LIMITS[kind])
    with session_scope() as session:
        if len(session.exec(select(Statement.id).where(Statement.user_id == user_id)).all()) >= MAX_DRAFTS:
            raise StatementError(f'You can keep up to {MAX_DRAFTS} statements. Delete one you no longer need first.')
        row = Statement(user_id=user_id, kind=kind, title=name, scholarship_key=programme.key if programme else '',
                        word_limit=limit, parts={k: '' for k in PART_KEYS})
        session.add(row)
        session.flush()
        session.refresh(row)
        return _view(row)


def _check_limit(value: Any) -> int:
    try:
        limit = int(value)
    except (TypeError, ValueError):
        raise StatementError('Enter the word limit as a number.') from None
    if not MIN_LIMIT <= limit <= MAX_LIMIT:
        raise StatementError(f'Enter a word limit between {MIN_LIMIT} and {MAX_LIMIT}.')
    return limit


def _owned(session: Any, user_id: int, statement_id: int) -> Statement:
    row = session.get(Statement, statement_id)
    if row is None or row.user_id != user_id:
        raise StatementError('Draft not found.')
    return row


def rename(user_id: int, statement_id: int, title: str) -> Draft:
    name = _clean_title(title)
    if not name:
        raise StatementError('Enter a name for this draft.')
    with session_scope() as session:
        row = _owned(session, user_id, statement_id)
        row.title = name
        row.updated_at = utcnow()
        session.add(row)
        return _view(row)


def set_word_limit(user_id: int, statement_id: int, limit: Any) -> Draft:
    value = _check_limit(limit)
    with session_scope() as session:
        row = _owned(session, user_id, statement_id)
        row.word_limit = value
        row.updated_at = utcnow()
        session.add(row)
        return _view(row)


def save_part(user_id: int, statement_id: int, part: str, value: str) -> Draft:
    if part not in PART_BY_KEY:
        raise StatementError('Unknown part.')
    text = (value or '').replace('\r\n', '\n')[:MAX_PART_CHARS]
    with session_scope() as session:
        row = _owned(session, user_id, statement_id)
        parts = _clean_parts(row.parts)
        parts[part] = text
        row.parts = parts
        row.updated_at = utcnow()
        session.add(row)
        return _view(row)


def delete(user_id: int, statement_id: int) -> None:
    with session_scope() as session:
        row = _owned(session, user_id, statement_id)
        session.delete(row)


# Output


def plain_text(draft: _HasParts) -> str:
    """The statement as continuous text, one paragraph block per part, without part headings."""
    parts = _clean_parts(draft.parts)
    return '\n\n'.join(parts[k].strip() for k in PART_KEYS if parts[k].strip())


def to_docx(draft: Draft, author: str = '') -> bytes:
    from rukh.services.documents import Block
    from rukh.services.documents import to_docx as write_docx

    blocks = [Block('title', draft.title), Block('subtitle', f'{draft.kind_label} · {draft.words} words'
                                                             + (f' · {author}' if author else ''))]
    for paragraph in re.split(r'\n\s*\n', plain_text(draft)):
        if paragraph.strip():
            blocks.append(Block('para', ' '.join(paragraph.split())))
    return write_docx(blocks, template='letter', title=draft.title)


def filename(draft: Draft, ext: str) -> str:
    folded = unicodedata.normalize('NFKD', draft.title).encode('ascii', 'ignore').decode()
    base = re.sub(r'[^A-Za-z0-9]+', '_', folded).strip('_')[:50]
    prefix = 'SOP' if draft.kind == 'sop' else 'Motivation_Letter'
    return f'{prefix}_{base}.{ext}' if base else f'{prefix}.{ext}'


# Checks


@dataclass(frozen=True, slots=True)
class Check:
    key: str
    tone: str  # ok, warn, info
    title: str
    text: str

    @property
    def ok(self) -> bool:
        return self.tone == 'ok'


CLICHES = tuple(re.compile(p, re.IGNORECASE) for p in (
    r'\bsince (?:my )?(?:early |very )?childhood\b',
    r'\bfrom (?:a|an|my) (?:very )?(?:young|early|tender) age\b',
    r'\bever since i (?:was|can remember|could)\b',
    r'\bsince i was (?:a|an|very) (?:child|kid|young|little|small)\b',
    r'\bin today[\'’]?s (?:world|era|age|society|fast[- ]paced world|modern world|digital world|competitive world)\b',
    r'\bin this (?:modern|digital|fast[- ]paced) (?:era|age|world)\b',
    r'\bit (?:has|had) always been my (?:dream|passion|ambition|goal|wish)\b',
    r'\bi have always (?:been|had) (?:passionate|fascinated|interested|a passion|a dream|a keen interest)\b',
    r'\bas (?:far back as|long as) i can remember\b',
    r'\bin the (?:21st|twenty[- ]first) century\b',
    r'\bi was born (?:to|in|into|with)\b',
))

_STOP_TEXT = '''
a about above after again against all also am an and any are as at be because been before being below between both
but by can could did do does doing down during each even every few for from further had has have having he her here
hers him his how i if in into is it its itself just me more most my myself no nor not now of off on once only or
other our ours out over own same she should so some such than that the their theirs them then there these they this
those through to too under until up us was we were what when where which while who whom why will with would you
your yours want wanted like many much make made well able since still within without upon among across another
going get got one two first last next new way ways part parts year years time times help helped helps
'''
STOPWORDS = frozenset(_STOP_TEXT.split())
FILLER = frozenset({'passionate', 'passion', 'dream', 'dreams', 'always', 'really', 'very', 'truly', 'deeply',
                    'extremely', 'fascinated', 'fascinating', 'amazing', 'unique', 'highly', 'great', 'hardworking',
                    'motivated', 'eager', 'enthusiastic', 'keen', 'thrilled', 'excited', 'immense', 'tremendous'})
SUBJECT = frozenset({'data', 'learning', 'machine', 'research', 'science', 'sciences', 'computer', 'computing',
                     'study', 'studies', 'studying', 'university', 'programme', 'program', 'programmes', 'master',
                     'masters', 'degree', 'project', 'projects', 'engineering', 'engineer', 'artificial',
                     'intelligence', 'model', 'models', 'pakistan', 'work', 'course', 'courses', 'field',
                     'scholarship', 'scholarships', 'students', 'student', 'skills', 'knowledge'})
NUMBER_WORDS = r'two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|fifteen|twenty|thirty|fifty|hundred|' \
               r'hundreds|thousand|thousands|half|third|quarter|dozen'
TOOLS = ('Python', 'SQL', 'PyTorch', 'TensorFlow', 'Keras', 'scikit-learn', 'Pandas', 'NumPy', 'Excel', 'Power BI',
         'Tableau', 'Java', 'JavaScript', 'TypeScript', 'C++', 'C#', 'React', 'Django', 'Flask', 'FastAPI', 'Docker',
         'Kubernetes', 'AWS', 'Azure', 'Google Cloud', 'Git', 'GitHub', 'Linux', 'MATLAB', 'Hugging Face', 'LangChain',
         'OpenCV', 'Spark', 'Hadoop', 'MongoDB', 'PostgreSQL', 'MySQL', 'Figma', 'Arduino', 'Raspberry Pi',
         'Streamlit', 'Flutter', 'Kotlin', 'Swift', 'Node.js', 'Laravel', 'PHP', 'SPSS', 'AutoCAD', 'SolidWorks',
         'Jupyter', 'BERT', 'YOLO', 'LLM', 'LLMs', 'transformer', 'transformers', 'Selenium', 'Postman')
RESULT_WORDS = re.compile(
    r'\b(improv(?:ed|ing)|reduc(?:ed|ing)|increas(?:ed|ing)|cut|saved|won|awarded|published|presented|ranked|'
    r'accuracy|grade|cgpa|gpa|prize|position|deployed|adopted|used by|launched|shipped|resulted|result|led to|'
    r'changed|faster|cheaper|winner|finalist|distinction)\b', re.IGNORECASE)
PROJECT_WORDS = re.compile(r'\b(project|fyp|thesis|internship|dissertation|hackathon|competition|research paper|'
                           r'prototype|app|application|dashboard|system|website|tool)\b', re.IGNORECASE)
_WORD = re.compile(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ'’-]*")


def _sentences(value: str) -> list[str]:
    return [s.strip() for s in re.split(r'(?<=[.!?])\s+|\n+', value or '') if s.strip()]


def _join_numbers(numbers: list[int]) -> str:
    items = [str(n) for n in numbers]
    if len(items) <= 1:
        return ''.join(items)
    return ', '.join(items[:-1]) + ' and ' + items[-1]


def _parts_phrase(numbers: list[int], state: str) -> str:
    if not numbers:
        return ''
    noun = 'part' if len(numbers) == 1 else 'parts'
    return f'{noun} {_join_numbers(numbers)} {state}'


def _snippet_after(value: str, start: int, end: int, extra: int = 4) -> str:
    tail = re.match(r'(?:\W*[\w’\'-]+){0,' + str(extra) + '}', value[end:])
    piece = value[start:end] + (tail.group(0) if tail else '')
    return piece.strip(' ,;:.!?')


def _snippet_before(value: str, start: int, end: int, extra: int = 2) -> str:
    head = re.search(r'(?:[\w’\'-]+\W+){0,' + str(extra) + '}$', value[:start])
    piece = (head.group(0) if head else '') + value[start:end]
    return piece.strip(' ,;:.!?')


def _check_opening(parts: dict[str, str]) -> Check:
    title = 'Opening'
    if not any(parts[k].strip() for k in PART_KEYS):
        return Check('opening', 'info', title, 'Write your first part; Rukh then checks how each part opens.')
    for spec in PARTS:
        sentences = _sentences(parts[spec.key])
        if not sentences:
            continue
        first = sentences[0]
        for pattern in CLICHES:
            match = pattern.search(first)
            if match:
                quote = _snippet_after(first, match.start(), match.end())
                quote = quote[:1].upper() + quote[1:]
                return Check('opening', 'warn', title,
                             f'Part {spec.number} opens with “{quote}”, a line that appears in many statements. '
                             'Say what sparked your interest instead.')
    return Check('opening', 'ok', title, 'Each part opens in your own words, not with a stock phrase.')


# Country names as they are usually written. Matched with their capital letters, so “turkey” the bird and
# “china” the plate are not taken for countries.
COUNTRIES: dict[str, tuple[str, ...]] = {
    'Türkiye': ('Türkiye', 'Turkiye', 'Turkey'),
    'Hungary': ('Hungary',),
    'United Kingdom': ('United Kingdom', 'UK', 'U.K.', 'Britain', 'Great Britain', 'England', 'Scotland', 'Wales'),
    'United States': ('United States', 'USA', 'U.S.A.', 'U.S.', 'America'),
    'Germany': ('Germany',), 'France': ('France',), 'Italy': ('Italy',), 'Spain': ('Spain',),
    'Portugal': ('Portugal',), 'Netherlands': ('Netherlands', 'Holland'), 'Belgium': ('Belgium',),
    'Sweden': ('Sweden',), 'Finland': ('Finland',), 'Norway': ('Norway',), 'Denmark': ('Denmark',),
    'Ireland': ('Ireland',), 'Austria': ('Austria',), 'Switzerland': ('Switzerland',), 'Poland': ('Poland',),
    'Czechia': ('Czechia', 'Czech Republic'), 'Romania': ('Romania',), 'Greece': ('Greece',),
    'Estonia': ('Estonia',), 'Lithuania': ('Lithuania',), 'Latvia': ('Latvia',), 'Slovenia': ('Slovenia',),
    'Canada': ('Canada',), 'Australia': ('Australia',), 'New Zealand': ('New Zealand',), 'Japan': ('Japan',),
    'South Korea': ('South Korea', 'Korea'), 'China': ('China',), 'Taiwan': ('Taiwan',), 'Malaysia': ('Malaysia',),
    'Brunei': ('Brunei',), 'Singapore': ('Singapore',), 'Thailand': ('Thailand',), 'Indonesia': ('Indonesia',),
    'Kazakhstan': ('Kazakhstan',), 'Azerbaijan': ('Azerbaijan',), 'Russia': ('Russia',),
    'Saudi Arabia': ('Saudi Arabia',), 'Qatar': ('Qatar',), 'United Arab Emirates': ('United Arab Emirates', 'UAE'),
    'Egypt': ('Egypt',), 'Hong Kong': ('Hong Kong',),
}
EUROPE = frozenset({'Türkiye', 'Hungary', 'United Kingdom', 'Germany', 'France', 'Italy', 'Spain', 'Portugal',
                    'Netherlands', 'Belgium', 'Sweden', 'Finland', 'Norway', 'Denmark', 'Ireland', 'Austria',
                    'Switzerland', 'Poland', 'Czechia', 'Romania', 'Greece', 'Estonia', 'Lithuania', 'Latvia',
                    'Slovenia'})
SCHOLARSHIP_ALIASES: dict[str, tuple[str, ...]] = {
    'erasmus-mundus': ('Erasmus Mundus',),
    'erasmus-icm': ('Erasmus+',),
    'stipendium-hungaricum': ('Stipendium Hungaricum',),
    'turkiye-burslari': ('Türkiye Scholarships', 'Turkiye Scholarships', 'Turkey Scholarships', 'Türkiye Bursları',
                         'Turkiye Burslari'),
    'fulbright': ('Fulbright',),
    'chevening': ('Chevening',),
    'daad': ('DAAD',),
    'mext': ('MEXT',),
    'gks-graduate': ('Global Korea Scholarship', 'GKS'),
    'chinese-government-scholarship': ('Chinese Government Scholarship', 'CSC Scholarship'),
    'eiffel': ('Eiffel',),
    'commonwealth-masters-phd': ('Commonwealth Scholarship', 'Commonwealth Master'),
    'australia-awards': ('Australia Awards',),
    'swiss-excellence': ('Swiss Government Excellence',),
    'gates-cambridge': ('Gates Cambridge',),
    'rhodes-scholarship-pakistan': ('Rhodes Scholarship',),
    'knight-hennessy-scholars': ('Knight-Hennessy',),
    'schwarzman-scholars': ('Schwarzman',),
    'mbzuai-scholarship': ('MBZUAI',),
    'kaust-fellowship': ('KAUST',),
    'deutschlandstipendium': ('Deutschlandstipendium',),
}


@cache
def _country_patterns() -> tuple[tuple[str, re.Pattern[str]], ...]:
    out = []
    for name, aliases in COUNTRIES.items():
        if not aliases:
            continue
        alternatives = '|'.join(re.escape(a) for a in sorted(aliases, key=len, reverse=True))
        out.append((name, re.compile(rf'(?<![\w.])(?<!North )(?<!South )(?<!Latin )(?<!Central )'
                                     rf'(?:{alternatives})(?![\w])')))
    return tuple(out)


def _countries_in(value: str) -> list[tuple[str, int, int]]:
    found = []
    for name, pattern in _country_patterns():
        for match in pattern.finditer(value):
            found.append((name, match.start(), match.end()))
    return sorted(found, key=lambda f: f[1])


@cache
def _scholarship_patterns() -> tuple[tuple[str, str, re.Pattern[str]], ...]:
    out = []
    for programme in scholarships.programmes():
        names = {re.sub(r'\s*\(.*?\)\s*', ' ', programme.name).strip(), *SCHOLARSHIP_ALIASES.get(programme.key, ())}
        for alias in sorted(n for n in names if len(n) >= 3):
            pattern = re.compile(rf'(?<![\w]){re.escape(alias)}(?![\w])', re.IGNORECASE if len(alias) > 6 else 0)
            out.append((programme.key, alias, pattern))
    return tuple(out)


def _target(draft: _HasParts) -> tuple[str, set[str] | None]:
    """The name the statement is for and the countries it may mention (None when any country is fine)."""
    programme = scholarships.get(draft.scholarship_key) if draft.scholarship_key else None
    if programme is None:
        named = {name for name, _, _ in _countries_in(draft.title)}
        return draft.title, (named or None)
    where = programme.country
    if any(word in where for word in ('Several', 'Multiple', 'Worldwide')):
        return programme.name, None
    allowed = {name for name, _, _ in _countries_in(where)}
    if 'Europe' in where:
        allowed |= EUROPE
    return programme.name, (allowed or None)


def _check_country(draft: _HasParts, parts: dict[str, str]) -> Check:
    title = 'Country and programme names'
    target_name, allowed = _target(draft)
    target_key = draft.scholarship_key
    target_lower = target_name.lower()
    own_aliases = {a.lower() for a in SCHOLARSHIP_ALIASES.get(target_key, ())}
    problems: list[tuple[int, str]] = []
    for spec in PARTS:
        value = parts[spec.key]
        if not value.strip():
            continue
        if allowed is not None:
            for name, start, end in _countries_in(value):
                if name in allowed or name == 'Pakistan':
                    continue
                problems.append((spec.number, _snippet_before(value, start, end)))
        for key, alias, pattern in _scholarship_patterns():
            if key == target_key:
                continue
            low = alias.lower()
            if low in target_lower or any(low in own for own in own_aliases):
                continue
            match = pattern.search(value)
            if match:
                problems.append((spec.number, _snippet_before(value, match.start(), match.end(), 1)))
    if not problems:
        if not any(parts[k].strip() for k in PART_KEYS):
            return Check('country', 'info', title, f'Rukh checks that the text only names {target_name}.')
        if allowed is None and not draft.scholarship_key:
            return Check('country', 'ok', title, 'No other scholarship is named. Add the country to the draft’s '
                                                 'name so Rukh can check country names too.')
        return Check('country', 'ok', title, f'Only names that fit {target_name} appear.')
    number, quote = problems[0]
    more = len(problems) - 1
    extra = f' Rukh found {more} more mention{"s" if more != 1 else ""} like this.' if more else ''
    return Check('country', 'warn', title, f'Part {number} says “{quote}”, but this {_kind_noun(draft)} is for '
                                           f'{target_name}.{extra}')


def _kind_noun(draft: _HasParts) -> str:
    return 'letter' if draft.kind == 'motivation' else 'statement'


def _check_repeats(parts: dict[str, str], draft: _HasParts) -> Check:
    title = 'Word variety'
    words = [w.lower().strip('’\'-') for k in PART_KEYS for w in _WORD.findall(parts[k])]
    total = len(words)
    if total < 40:
        return Check('repeats', 'info', title, 'Rukh looks for overused words once you have written a little more.')
    exempt = SUBJECT | {w.lower() for w in _WORD.findall(draft.title)}
    counts = Counter(w for w in words if len(w) >= 4 and w not in STOPWORDS)
    worst: tuple[float, str, int, bool] | None = None
    for word, n in counts.items():
        if word in FILLER:
            limit, filler = 3, True
        elif word in exempt:
            continue
        else:
            limit, filler = max(6, total // 70), False
        if n >= limit:
            ratio = n / limit
            if worst is None or ratio > worst[0]:
                worst = (ratio, word, n, filler)
    if worst is None:
        return Check('repeats', 'ok', title, 'No word is used too often.')
    _, word, n, filler = worst
    if filler:
        return Check('repeats', 'info', title, f'“{word}” appears {n} times. Once is enough.')
    return Check('repeats', 'info', title, f'“{word}” appears {n} times. Try another word or cut a repeat.')


def _check_evidence(parts: dict[str, str]) -> Check:
    title = 'Specific evidence'
    text = '\n'.join(parts[k] for k in PART_KEYS)
    if word_count(text) < 40:
        return Check('evidence', 'info', title, 'Rukh looks for numbers, results, named projects and tools as you '
                                                'write.')
    numbers = [m.group(0) for m in re.finditer(r'\b\d+(?:[.,]\d+)?\s?(?:%|percent|per cent)?', text)
               if not re.fullmatch(r'(19[5-9]\d|20[0-4]\d)', m.group(0).strip())]
    numbers += re.findall(rf'\b(?:{NUMBER_WORDS})\b', text, re.IGNORECASE)
    tools = []
    for tool in TOOLS:
        flags = 0 if len(tool) <= 3 else re.IGNORECASE
        if re.search(rf'(?<![\w]){re.escape(tool)}(?![\w+#])', text, flags):
            tools.append(tool)
    results = RESULT_WORDS.findall(text)
    projects = PROJECT_WORDS.findall(text)
    found = []
    if numbers:
        found.append('numbers')
    if tools:
        found.append('named tools (' + ', '.join(tools[:3]) + ')')
    if results:
        found.append('a result')
    if projects:
        found.append('a named piece of work')
    if len(found) >= 2:
        listed = ', '.join(found[:-1]) + ' and ' + found[-1]
        return Check('evidence', 'ok', title, f'Found {listed}. Facts like these make the statement believable.')
    return Check('evidence', 'info', title, 'Add facts a reader can check: a number, a result, a named project or '
                                            'the tools you used. Part 3 is the place for them.')


def _check_structure(parts: dict[str, str]) -> Check:
    title = 'Structure'
    done = [p.number for p in PARTS if word_count(parts[p.key]) >= WRITTEN_WORDS]
    started = [p.number for p in PARTS if 0 < word_count(parts[p.key]) < WRITTEN_WORDS]
    empty = [p.number for p in PARTS if word_count(parts[p.key]) == 0]
    if len(done) == len(PARTS):
        return Check('structure', 'ok', title, 'All five parts are written.')
    pieces = [_parts_phrase(done, 'done'), _parts_phrase(started, 'in progress'), _parts_phrase(empty, 'empty')]
    sentence = ', '.join(p for p in pieces if p)
    return Check('structure', 'info', title, sentence[:1].upper() + sentence[1:] + '.')


def _check_limit_words(total: int, limit: int, parts: dict[str, str]) -> Check:
    title = 'Word limit'
    if total > limit:
        return Check('limit', 'warn', title, f'{total - limit} words over the limit of {limit}. Cut repeated points '
                                             'and general sentences first.')
    if total == 0:
        return Check('limit', 'info', title, f'The limit is {limit} words. Write freely first, then trim.')
    all_written = all(word_count(parts[k]) >= WRITTEN_WORDS for k in PART_KEYS)
    if all_written and total < limit * 0.6:
        return Check('limit', 'info', title, f'{limit - total} words under the limit. You do not have to reach it, '
                                             'but a short statement often lacks detail.')
    return Check('limit', 'ok', title, f'{total} of {limit} words, {limit - total} left.')


def check(statement: _HasParts) -> list[Check]:
    """Feedback on the words of a statement. Pure: it reads only the statement and Rukh's scholarship list."""
    parts = _clean_parts(statement.parts)
    total = sum(word_count(v) for v in parts.values())
    return [
        _check_opening(parts),
        _check_country(statement, parts),
        _check_repeats(parts, statement),
        _check_evidence(parts),
        _check_structure(parts),
        _check_limit_words(total, statement.word_limit or DEFAULT_LIMITS.get(statement.kind, 800), parts),
    ]


# Export and demo


def _iso(value: datetime | None) -> str | None:
    return value.strftime('%Y-%m-%dT%H:%M:%SZ') if value else None


def export(user_id: int) -> dict[str, Any]:
    return {'statements': [{'kind': KINDS.get(d.kind, d.kind), 'title': d.title,
                            'scholarship': d.scholarship_key or None, 'word_limit': d.word_limit,
                            'words': d.words, 'parts': {PART_BY_KEY[k].title: d.parts[k] for k in PART_KEYS},
                            'created_at': _iso(d.created_at), 'updated_at': _iso(d.updated_at)}
                           for d in drafts(user_id)]}


DEMO_GOAL = ('I want to study for a master’s degree in Artificial Intelligence and then work as an AI engineer who '
             'builds reliable language and vision systems for real users. I am most interested in how models are '
             'tested and deployed responsibly, so that tools made in Pakistan for health, farming and education can '
             'be trusted by the people who use them every day.')
DEMO_WHY = ('From a young age I was curious about how computers make decisions. That curiosity became a real '
            'interest in my fifth semester, when I trained a small text classifier in Python to sort student '
            'complaints at my university into twelve categories. It reached 87 percent accuracy on 600 test '
            'messages, and I learned that a useful model depends far more on clean data than on clever code.')


def seed_demo(user_id: int) -> None:
    """One statement of purpose for Türkiye Scholarships with the first two parts written."""
    draft = create(user_id, 'sop', scholarship_key='turkiye-burslari', title='Türkiye Scholarships')
    save_part(user_id, draft.id, 'goal', DEMO_GOAL)
    save_part(user_id, draft.id, 'why', DEMO_WHY)
