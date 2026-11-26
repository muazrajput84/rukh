"""Removes personal details from text before it is sent to a cloud AI provider."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

EMAIL = re.compile(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+')
DASHES = '\u2010-\u2015\u2212'  # hyphen, en dash, em dash and minus, as phones and word processors type them
CNIC = re.compile(rf'\b\d{{5}}[\s\-{DASHES}]?\d{{7}}[\s\-{DASHES}]?\d\b')
PASSPORT = re.compile(r'\b[A-Z]{2}\d{7}\b', re.IGNORECASE)
# Any run of digits with spaces, dots, dashes or brackets between them, such as 0300-1234567, (0300) 1234567,
# +92 (300) 123 4567 or 0300.1234567. Only runs of 10 to 15 digits count as phone numbers, so years and dates stay.
PHONE_LIKE = re.compile(rf'(?<![\w/])\+?\(?\d[\d\s().\-{DASHES}]{{7,24}}\d\)?(?![\w/])')
# Kept for the LinkedIn check, which looks for phone numbers in the About section.
PK_MOBILE = re.compile(r'(?:\+92|0092|\b0)[\s-]?3\d{2}[\s-]?\d{7}\b')
PHONE = re.compile(r'(?<![\w/])\+?\d(?:[\s-]?\d){9,13}(?![\w/])')
PROFILE_LINK = re.compile(
    r'(?:https?://)?(?:www\.|m\.)?(?:linkedin\.com/in|github\.com|gitlab\.com|facebook\.com|fb\.com|instagram\.com|'
    r'twitter\.com|x\.com|tiktok\.com/@|youtube\.com/@|medium\.com/@|behance\.net|dribbble\.com|wa\.me|'
    r't\.me|api\.whatsapp\.com/send)[/?=\w.\-%+@&]*', re.IGNORECASE)
# Phrases that can only be followed by a name, whatever the capitals.
NAMED = re.compile(r"\b((?i:my name is|my name's|i am called|i'm called|people call me))\s+"
                   r"([A-Za-z][A-Za-z'\-]+(?:\s+[A-Za-z][A-Za-z'\-]+){0,3})")
# Phrases that are followed by a name only when it is written with a capital letter.
INTRODUCTION = re.compile(r"\b((?i:i am|i'm))\s+([A-Z][A-Za-z'\-]+(?:\s+[A-Z][A-Za-z'\-]+){0,3})")
# "This is" starts many ordinary sentences, so it only counts when a first and a last name follow.
THIS_IS = re.compile(r"\b((?i:this is))\s+([A-Z][A-Za-z'\-]+(?:\s+[A-Z][A-Za-z'\-]+){1,3})")
# Roman Urdu: "mera naam Ali Khan hai".
ROMAN_NAMED = re.compile(r"\b((?i:mera\s+(?:pura\s+|poora\s+)?naa?m))\s+"
                         r"([A-Za-z][A-Za-z'\-]+(?:\s+[A-Za-z][A-Za-z'\-]+){0,3})")
# Urdu script: "میرا نام علی خان ہے". The name runs until a verb, a joining word or punctuation.
URDU_NAMED = re.compile(r'(میرا(?:\s+پورا)?\s+نام)\s+([^\s،۔.,!?؟]+(?:\s+[^\s،۔.,!?؟]+){0,3})')
URDU_STOPS = {'ہے', 'ہیں', 'اور', 'ہوں', 'تھا', 'میں', 'سے', 'کا', 'کی', 'کے', 'لیکن'}
# Urdu and Arabic digits, as phones type them in Urdu, are read as ordinary digits so numbers are still caught.
DIGITS = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789')
CONNECTORS = {'and', 'or', 'but', 'from', 'i', 'im', 'my', 'in', 'at', 'the', 'a', 'an', 'is', 'am', 'to', 'for',
              'with', 'so', 'of', 'here', 'there', 'please', 'want', 'need', 'would', 'will', 'can',
              'hai', 'he', 'hay', 'hy', 'hain', 'hoon', 'hun', 'aur', 'se', 'ka', 'ki', 'ke'}
NOT_NAMES = {
    'a', 'an', 'the', 'not', 'also', 'very', 'from', 'in', 'at', 'currently', 'now', 'still', 'just', 'really',
    'interested', 'looking', 'studying', 'working', 'doing', 'applying', 'learning', 'confused', 'planning',
    'trying', 'thinking', 'new', 'good', 'bad', 'fresh', 'final', 'graduate', 'student', 'engineer', 'developer',
    'pakistani', 'muslim', 'unemployed', 'employed', 'free', 'ready', 'sure', 'unsure', 'here', 'there', 'able',
    'python', 'java', 'ai', 'it', 'bs', 'ms', 'mba', 'ok', 'okay', 'sorry', 'happy', 'worried',
}


@dataclass(frozen=True, slots=True)
class Redacted:
    text: str
    count: int


def redact(text: str, names: Iterable[str] = ()) -> Redacted:
    """Replace emails, phone numbers, CNIC and passport numbers, profile and chat links, introduced names and known
    names with placeholders."""
    count = 0

    def sub(pattern: re.Pattern[str], label: str, value: str) -> str:
        nonlocal count
        value, n = pattern.subn(label, value)
        count += n
        return value

    # Curly apostrophes, as phones type them, become straight ones so "I’m" and "name’s" are recognised.
    value = (text or '').replace('\u2019', "'").translate(DIGITS)
    value = sub(EMAIL, '[EMAIL]', value)
    value = sub(PROFILE_LINK, '[PROFILE LINK]', value)
    value = sub(CNIC, '[ID NUMBER]', value)
    value = sub(PASSPORT, '[ID NUMBER]', value)

    def phone(match: re.Match[str]) -> str:
        nonlocal count
        digits = sum(ch.isdigit() for ch in match.group(0))
        if 10 <= digits <= 15:
            count += 1
            return '[PHONE]'
        return match.group(0)

    value = PHONE_LIKE.sub(phone, value)

    def named(match: re.Match[str]) -> str:
        nonlocal count
        words = match.group(2).split()
        kept = 1
        while kept < len(words) and words[kept].lower() not in CONNECTORS:
            kept += 1
        count += 1
        rest = ' '.join(words[kept:])
        return f'{match.group(1)} [NAME]' + (f' {rest}' if rest else '')

    def introduced(match: re.Match[str]) -> str:
        nonlocal count
        if match.group(2).split()[0].lower() in NOT_NAMES:
            return match.group(0)
        count += 1
        return f'{match.group(1)} [NAME]'

    def urdu_named(match: re.Match[str]) -> str:
        nonlocal count
        words = match.group(2).split()
        kept = 0
        while kept < len(words) and words[kept] not in URDU_STOPS:
            kept += 1
        kept = max(kept, 1)
        count += 1
        rest = ' '.join(words[kept:])
        return f'{match.group(1)} [NAME]' + (f' {rest}' if rest else '')

    value = NAMED.sub(named, value)
    value = ROMAN_NAMED.sub(named, value)
    value = URDU_NAMED.sub(urdu_named, value)
    value = INTRODUCTION.sub(introduced, value)
    value = THIS_IS.sub(introduced, value)
    parts = sorted({p for name in names for p in (name or '').split() if len(p) >= 3}, key=len, reverse=True)
    for part in parts:
        value, n = re.subn(rf'\b{re.escape(part)}\b', '[NAME]', value, flags=re.IGNORECASE)
        count += n
    return Redacted(value, count)


def known_names(user_id: int, account_name: str = '') -> list[str]:
    """Every name Rukh knows for a person: the account name, the name on their resume, the names on their passport
    and documents, and their referees."""
    from rukh.services import referees, resume, scholarships

    names = [account_name] if account_name and account_name != 'Guest' else []
    try:
        data, _, _ = resume.get(user_id)
        names.append(str(data.get('contact', {}).get('name', '')))
    except Exception:  # a damaged resume record must never stop redaction
        pass
    try:
        study = scholarships.details(user_id)
        names += [study.name_passport, study.name_documents]
    except Exception:  # nor a damaged study profile
        pass
    names += [r.name for r in referees.list_referees(user_id)]
    return [n for n in names if n and n.strip()]
