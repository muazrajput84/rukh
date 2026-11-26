"""Guides: English tests compared, the usual attestation order for Pakistani documents, and a scam checker.

General information, checked in October 2026. Fees change often, so Rukh never quotes them. Rukh does not book tests
or attest documents, and the scam checker looks at the words only: it never says that a named company or person is
a scam.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from rukh.services import scholarships

CHECKED = 'October 2026'


@dataclass(frozen=True, slots=True)
class EnglishTest:
    key: str
    name: str
    how: str
    results: str
    valid: str
    note: str


ENGLISH_TESTS = (
    EnglishTest('ielts', 'IELTS Academic', 'At a test centre, on computer; Speaking is with an examiner',
                'Usually within one to five days', 'Usually two years',
                'The most widely accepted test for the UK, Europe and Australia. Paper tests ended in most countries '
                'in 2026.'),
    EnglishTest('toefl', 'TOEFL iBT', 'On computer, at a test centre or at home', 'About three days', 'Two years',
                'Widely accepted, especially in the United States. Since January 2026 scores use a 1 to 6 scale.'),
    EnglishTest('pte', 'PTE Academic', 'On computer at a test centre', 'Usually within two days', 'Usually two years',
                'Accepted by many universities; check each scholarship first.'),
    EnglishTest('duolingo', 'Duolingo English Test', 'Online, at home, in about an hour', 'Usually within two days',
                'Two years', 'Accepted by many universities, but fewer scholarships name it.'),
    EnglishTest('moi', 'Medium of instruction letter', 'A letter from your university', 'As fast as your registrar',
                'No fixed limit', 'Says your degree was taught in English. Some universities accept it; ask before '
                                  'you rely on it.'),
)
TEST_NAMES = {t.key: t.name for t in ENGLISH_TESTS}

BEFORE_YOU_BOOK = (
    ('Check the score you need', 'Look at the minimum for each programme you will apply to and aim a little higher.'),
    ('Match your name to your passport', 'Book with the exact spelling on your passport, or the result may be '
                                         'refused.'),
    ('Plan the timing', 'Results usually last two years. Take the test within a year of your first deadline.'),
    ('Practise with official material', 'Each test publishes free sample questions. Check the current fee on the '
                                        'official website before you book.'),
)

ATTESTATION_STEPS = (
    ('Your university', 'Degree and transcripts', 'The registrar or Controller of Examinations verifies your degree '
                                                  'and transcripts first.'),
    ('HEC', 'Degree and transcripts', 'Degree attestation by the Higher Education Commission, applied for online, '
                                      'then by courier or at a regional centre.'),
    ('IBCC', 'Matric and Intermediate', 'The Inter Board Coordination Commission attests school certificates after '
                                        'your board verifies them.'),
    ('MOFA', 'When the country asks', 'The Ministry of Foreign Affairs adds an apostille or an attestation stamp to '
                                      'documents already attested by HEC or IBCC.'),
    ('Embassy', 'Only if still asked', 'Countries outside the Apostille Convention may also want the embassy to '
                                       'attest the documents.'),
)
ATTESTATION_CARDS = (
    ('Apostille or attestation?', (
        'Pakistan joined the Apostille Convention, which came into force for Pakistan on 9 March 2023.',
        'For other member countries, a MOFA apostille usually replaces embassy attestation.',
        'Ask the university or embassy which one it accepts before you start.',
    )),
    ('What to bring', (
        'Original documents and clear copies of each one.',
        'Your original CNIC, for appointments in person.',
        'Anything else the office lists on its own website, since requirements change.',
    )),
    ('How long it takes', (
        'It varies with each office and the season, from a few days to several weeks.',
        'Courier applications usually take longer than an appointment in person.',
        'Start at least two months before you need the documents, and allow extra time in summer.',
    )),
)


# Which English test


_TEST_PATTERNS = {
    'ielts': re.compile(r'\bIELTS\b', re.IGNORECASE),
    'toefl': re.compile(r'\bTOEFL\b', re.IGNORECASE),
    'pte': re.compile(r'\bPTE\b'),
    'duolingo': re.compile(r'\bDuolingo\b', re.IGNORECASE),
    'moi': re.compile(r'medium of instruction|english[- ]medium|taught (?:mainly |mostly )?in english|'
                      r'studied at least two years in english|university english letter', re.IGNORECASE),
}
_NEGATIVE = re.compile(r'\b(?:does not ask|do not ask|not required|not needed|no (?:toefl|ielts|english)|'
                       r'not enough|not the main|no english requirement|only after selection)\b', re.IGNORECASE)
_OWN_RULE = re.compile(r'\b(?:set by|sets? its own|own rule|own requirement|requirement|depends on|as asked by|'
                       r'as needed|some [\w ]*universit|your university|the university|each (?:course|programme|'
                       r'institution|host)|unless the programme asks|check|approved english certificate|'
                       r'valid english certificate|proof of english|may ask|not specified)', re.IGNORECASE)
_NOT_TO_APPLY = re.compile(r'\b(?:not needed to apply|not required by|does not ask for|no english rule|'
                           r'no toefl or ielts|no ielts needed|only after selection|optional)\b', re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class EnglishRule:
    """What one programme's published English rule says, read honestly from its text."""

    tests: frozenset[str]
    own_rule: bool
    not_to_apply: bool
    text: str


def read_rule(text: str) -> EnglishRule:
    """Which tests a programme's English text names as accepted, and whether it leaves the rule to the course."""
    named: set[str] = set()
    for sentence in re.split(r'(?<=[.;])\s+', text or ''):
        clauses = re.split(r',\s+(?:and|but)\s+', sentence)
        for clause in clauses:
            if _NEGATIVE.search(clause):
                continue
            for key, pattern in _TEST_PATTERNS.items():
                if pattern.search(clause):
                    named.add(key)
    own = bool(_OWN_RULE.search(text or '')) or not named
    return EnglishRule(frozenset(named), own, bool(_NOT_TO_APPLY.search(text or '')), (text or '').strip())


@dataclass(frozen=True, slots=True)
class TestCount:
    key: str
    name: str
    count: int


@dataclass(frozen=True, slots=True)
class ProgrammeRule:
    programme: scholarships.Programme
    rule: EnglishRule

    @property
    def summary(self) -> str:
        names = [TEST_NAMES[k] for k in TEST_NAMES if k in self.rule.tests]
        if names and self.rule.own_rule:
            return 'Names ' + _join(names) + '; the course sets the final rule.'
        if names:
            return 'Names ' + _join(names) + '.'
        if self.rule.not_to_apply:
            return 'No test needed to apply; a course may still ask for one.'
        return 'Sets its own rule; no test is named.'


@dataclass(frozen=True, slots=True)
class TestAdvice:
    total: int
    counts: tuple[TestCount, ...]
    rules: tuple[ProgrammeRule, ...]
    own_rule: int
    suggestion: str
    timing: str
    lead: str = ''

    @property
    def empty(self) -> bool:
        return self.total == 0


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return ''.join(items)
    return ', '.join(items[:-1]) + ' and ' + items[-1]


def which_test(user_id: int, today: date | None = None) -> TestAdvice:
    """For the person's saved scholarships: how many name each test, worked out from each programme's English text."""
    programmes = [p for p in (scholarships.get(k) for k in scholarships.saved(user_id)) if p is not None]
    return advise(programmes, today)


def advise(programmes: list[scholarships.Programme], today: date | None = None) -> TestAdvice:
    rules = tuple(ProgrammeRule(p, read_rule(p.english)) for p in programmes)
    counts = tuple(TestCount(t.key, t.name, sum(1 for r in rules if t.key in r.rule.tests)) for t in ENGLISH_TESTS)
    own = sum(1 for r in rules if r.rule.own_rule)
    total = len(rules)
    if not total:
        return TestAdvice(0, counts, rules, 0, '', '')
    exams = [c for c in counts if c.key != 'moi']
    best = max(exams, key=lambda c: c.count)
    lead = ''
    if best.count == 0:
        suggestion = ('None of your saved scholarships names a test, so the courses you choose decide. IELTS Academic '
                      'and TOEFL iBT are the most widely accepted.')
    else:
        tied = [c for c in exams if c.count == best.count][:2]
        lead = ' or '.join(c.name for c in tied)
        naming = [r.programme.name for r in rules if all(c.key in r.rule.tests for c in tied)]
        if best.count == total:
            who = 'Named by all your saved scholarships.' if total > 1 else f'Named by {naming[0]}.'
        elif naming and best.count <= 2:
            who = f'Named by {_join(naming)}.'
        else:
            who = f'Named by {best.count} of your {total} saved scholarships.'
        suggestion = who
    if own == total:
        suggestion += (' Each of them leaves the final rule to the course, so check the courses you choose.'
                       if total > 1 else ' It leaves the final rule to the course, so check the course you choose.')
    elif own:
        suggestion += f' {own} of them leave the final rule to the course, so check those courses too.'
    timing = ''
    now = today or date.today()
    upcoming: list[tuple[int, scholarships.Programme]] = []
    for programme in programmes:
        wait_months = scholarships.opens_soon(programme, now)
        if wait_months is not None:
            upcoming.append((wait_months, programme))
    if upcoming:
        wait, first = min(upcoming, key=lambda x: x[0])
        if wait == 0:
            timing = f'The {first.name} round is usually open now. If a course asks for a result, book soon.'
        else:
            month = scholarships.MONTHS[(now.month - 1 + wait) % 12]
            timing = f'Take it before {month} so the result is ready when the {first.name} round usually opens.'
    return TestAdvice(total, counts, rules, own, suggestion, timing, lead)


# Scam checker

MAX_SCAM_TEXT = 8000


@dataclass(frozen=True, slots=True)
class SignRule:
    key: str
    level: str  # high, medium
    title: str
    text: str
    patterns: tuple[re.Pattern[str], ...]


def _p(*patterns: str, flags: int = re.IGNORECASE) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(p, flags) for p in patterns)


SIGN_RULES = (
    SignRule('fee', 'high', 'Asks for a fee to confirm an award',
             'Real scholarships do not charge you to confirm, process or receive an award.',
             _p(r'\b(?:processing|registration|confirmation|security|service|seat|booking|clearance|documentation|'
                r'verification|visa processing|admission confirmation|refundable)\s+'
                r'(?:fees?|charges?|deposit|amount)\b',
                r'\bpay\b[^.!?\n]{0,60}?\b(?:to (?:confirm|secure|reserve|receive|release|process|book|claim|activate)'
                r'|fee|charges?|deposit)\b',
                r'\b(?:fee|charges?|deposit)\b[^.!?\n]{0,30}?\b(?:PKR|Rs\.?|rupees|USD|US\$|\$|€|£)\s?\d[\d,]*',
                r'\b(?:PKR|Rs\.?|USD|US\$)\s?\d[\d,]*[^.!?\n]{0,40}?\b(?:fee|charges?|deposit|to confirm)\b')),
    SignRule('guarantee', 'high', 'Promises a guaranteed visa, admission or result',
             'No one can guarantee a visa or admission. Only the embassy decides on a visa, and only the university '
             'or scholarship body decides on admission.',
             _p(r'\bguarantee(?:d|s)?\b[^.!?\n]{0,30}?\b(?:visa|admission|scholarship|seat|success|selection|job|'
                r'approval|result)\b',
                r'\b(?:visa|admission|selection|approval)\s+(?:is\s+|are\s+)?guaranteed\b',
                r'\b100\s?%\s*(?:success|guarantee[d]?|visa|admission|approval|sure|chance|result)',
                r'\bsure[- ]?shot\b', r'\bno (?:refusal|rejection) (?:chance|risk)\b')),
    SignRule('documents', 'high', 'Asks for identity documents or bank details early',
             'Do not send CNIC or passport copies or bank details to someone you have not checked. Real programmes '
             'ask for documents through their own portal, after you apply.',
             _p(r'\b(?:send|share|submit|email|whatsapp|upload|provide|forward)\b[^.!?\n]{0,50}?\b(?:cnic|passport|'
                r'national identity card|id card|b[- ]?form|bank (?:account|details|statement)|account number|iban|'
                r'atm card|debit card|credit card|card number|pin|otp|cvv)\b(?:\s*(?:and|or|&|,)\s*(?:your\s+)?'
                r'(?:cnic|passport|id card|b[- ]?form|bank details))?',
                r'\b(?:cnic|passport|id card)\b[^.!?\n]{0,20}?\b(?:copy|copies|scan|scans|picture|photo|number)\b',
                r'\b(?:bank account (?:number|details)|account number|iban|card number|otp|cvv)\b')),
    SignRule('payment', 'high', 'Asks for payment by mobile wallet, gift card or a personal account',
             'Official bodies take payments through their own systems, not Easypaisa, JazzCash, gift cards or a '
             'person’s own account. Money sent this way is very hard to get back.',
             _p(r'\beasy\s?paisa\b', r'\bjazz\s?cash\b', r'\bgift\s?cards?\b', r'\b(?:google play|itunes|steam|amazon) '
                r'(?:card|voucher|code)s?\b', r'\b(?:bitcoin|crypto(?:currency)?|usdt)\b', r'\bwestern union\b',
                r'\b(?:personal|private|my) (?:bank )?account\b', r'\bsend (?:the )?(?:money|amount|payment) to\b')),
    SignRule('urgency', 'medium', 'Pressure to act fast',
             'Scammers rush you so you do not stop to check. Real deadlines are published on the programme’s own '
             'website.',
             _p(r'\bwithin\s+(?:\d+|one|two|three|twenty[- ]four|forty[- ]eight|seventy[- ]two)\s*(?:hours?|hrs?|days?)'
                r'\b', r'\b(?:urgent(?:ly)?|immediately|right away|act now|last chance|limited seats|only \d+ seats|'
                r'today only|expires? (?:today|tonight)|before midnight|hurry|asap|offer ends)\b')),
    SignRule('contact', 'medium', 'Contact only through WhatsApp or a phone number',
             'Real programmes use an official portal and email address. Be careful when the only contact is a mobile '
             'number or a messaging app.',
             _p(r'\bwhats\s?app\b', r'\b(?:telegram|viber|imo)\b',
                r'(?:\+92|0092|\b0)\s?3\d{2}[\s-]?\d{7}\b', r'(?:\+92|0092|\b0)\s?3\d{2}[\s-]?\d{3}[\s-]?\d{4}\b')),
    SignRule('email', 'medium', 'An “official” offer from a free email address',
             'Universities and governments write from their own address, not Gmail, Yahoo, Hotmail or Outlook.',
             _p(r'[\w.+-]+@(?:gmail|googlemail|yahoo|hotmail|outlook|live|aol|proton|protonmail|icloud|ymail|mail|'
                r'gmx|yandex)\.(?:com|net|me|pk|co\.uk)\b')),
    SignRule('spelling', 'medium', 'Spelling and grammar problems in an “official” letter',
             'Official letters are checked carefully. Many spelling mistakes, capital letters or exclamation marks '
             'are a common sign of a fake.',
             _p(r'\b(?:scholorship|scholership|scolarship|scholarshp|univercity|universty|unversity|recieve[ds]?|'
                r'garantee[d]?|guarentee[d]?|gaurantee[d]?|goverment|governmant|adress|acount|beneficiery|'
                r'succesful(?:ly)?|sucessful(?:ly)?|congratulation you|oppurtunity|oppertunity|apllication|'
                r'aplication|selcted|admision|commitee|definately|seperate)\b',
                r'\bkindly do the needful\b', r'!{2,}')),
)


@dataclass(frozen=True, slots=True)
class Sign:
    key: str
    level: str
    title: str
    text: str
    quotes: tuple[str, ...]
    spans: tuple[tuple[int, int], ...]

    @property
    def level_label(self) -> str:
        return 'High' if self.level == 'high' else 'Medium'


@dataclass(frozen=True, slots=True)
class ScamResult:
    signs: tuple[Sign, ...]
    checked: bool = True

    @property
    def high(self) -> int:
        return sum(1 for s in self.signs if s.level == 'high')

    @property
    def headline(self) -> str:
        n = len(self.signs)
        if not n:
            return 'No common warning signs found'
        return f'{n} warning sign{"s" if n != 1 else ""} found'

    @property
    def advice(self) -> str:
        if not self.signs:
            return ('This does not prove it is genuine. Find the programme’s official website yourself and check the '
                    'offer there before you reply, pay or send any document.')
        if self.high:
            return ('Do not pay or send any documents. Real scholarships do not ask for a fee to confirm an award. '
                    'Check the offer on the programme’s official website.')
        return 'Be careful. Check the offer on the programme’s official website before you reply.'

    def marks(self) -> list[tuple[int, int, str]]:
        """Non-overlapping spans to highlight, with the level of the sign found there."""
        spans = sorted(((a, b, s.level) for s in self.signs for a, b in s.spans), key=lambda x: (x[0], -x[1]))
        out: list[tuple[int, int, str]] = []
        for start, end, level in spans:
            if out and start < out[-1][1]:
                if level == 'high' and out[-1][2] != 'high' and start == out[-1][0]:
                    out[-1] = (start, max(end, out[-1][1]), 'high')
                continue
            out.append((start, end, level))
        return out


def _shouty(text: str) -> list[tuple[int, int]]:
    """Runs of capital-letter words in an 'official' letter, apart from short acronyms such as HEC or IELTS."""
    words = [m for m in re.finditer(r'\b[A-Z]{5,}\b', text)
             if m.group(0) not in {'IELTS', 'TOEFL', 'CNIC', 'NUMBER', 'DEAR'}]
    return [(m.start(), m.end()) for m in words] if len(words) >= 4 else []


def _merge(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for start, end in sorted(spans):
        if out and start <= out[-1][1]:
            out[-1] = (out[-1][0], max(end, out[-1][1]))
        else:
            out.append((start, end))
    return out


def check_scam(text: str) -> ScamResult:
    """Common warning signs in a message, email or advert. Looks at the words only, never at who sent it."""
    value = (text or '')[:MAX_SCAM_TEXT]
    signs: list[Sign] = []
    for rule in SIGN_RULES:
        spans: list[tuple[int, int]] = []
        for pattern in rule.patterns:
            for match in pattern.finditer(value):
                if match.end() > match.start() and not any(a <= match.start() < b for a, b in spans):
                    spans.append((match.start(), match.end()))
        if rule.key == 'spelling':
            spans += _shouty(value)
        if not spans:
            continue
        spans = _merge(spans)
        quotes: list[str] = []
        for start, end in spans:
            quote = ' '.join(value[start:end].split())
            if quote and quote.lower() not in (q.lower() for q in quotes):
                quotes.append(quote)
        signs.append(Sign(rule.key, rule.level, rule.title, rule.text, tuple(quotes[:3]), tuple(spans)))
    signs.sort(key=lambda s: 0 if s.level == 'high' else 1)
    return ScamResult(tuple(signs))


STAY_SAFE = (
    'Apply only on the programme’s official website. Search its exact name yourself instead of using links in '
    'messages.',
    'Fully funded scholarships do not charge you to receive the award.',
    'Anyone who arranges jobs abroad for a fee must hold a licence from the Bureau of Emigration and Overseas '
    'Employment. Ask for it before you pay.',
    'Never share your CNIC, passport or bank details with someone you have not checked.',
)
IF_TARGETED = (
    'Stop replying and stop paying, even if they promise a refund.',
    'Keep the evidence: screenshots, phone numbers, email addresses and payment receipts.',
    'Report it to the National Cyber Crime Investigation Agency (NCCIA), which replaced the FIA Cyber Crime Wing in '
    '2025, through its online complaint service or its helpline, 1799. Check the current details on its official '
    'website.',
    'Report the account or advert to the platform where you saw it, such as WhatsApp, Facebook or the job site.',
    'If you paid from a bank account or mobile wallet, call your bank or wallet provider straight away.',
)


def export(user_id: int) -> dict[str, Any]:
    """Guides store nothing about the person. Pasted messages are checked in memory and never saved."""
    return {}


def seed_demo(user_id: int) -> None:
    """Guides need no sample records."""
