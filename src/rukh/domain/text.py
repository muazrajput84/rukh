"""Text normalisation shared by the skill catalogue and user input.

The same function runs on catalogue names and on what people type, so matching behaves the same at both ends.
It handles English, Roman Urdu and Urdu script (Arabic-script letter variants, diacritics and joiners).
"""

from __future__ import annotations

import re
import unicodedata

# Arabic-script letters that look identical to their Urdu forms but have different code points.
_URDU_LETTERS = str.maketrans({
    'ي': 'ی',  # Arabic yeh -> Farsi/Urdu yeh
    'ى': 'ی',  # alef maksura -> Urdu yeh
    'ك': 'ک',  # Arabic kaf -> keheh
    'ه': 'ہ',  # Arabic heh -> heh goal
})
_DROP = re.compile('[ً-ٰٟـ​-‏⁠﻿]')  # harakat, superscript alef, tatweel, joiners
_UNWANTED = re.compile(r'[^\w\s+#./]', re.UNICODE)
_SPACES = re.compile(r'\s+')
_CONTROL = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')


def normalise(text: str) -> str:
    """Lower-case, strip decoration and collapse spacing. Keeps +, #, . and / so C++, C#, .NET and A/B survive."""
    value = unicodedata.normalize('NFKC', text or '')
    value = value.translate(_URDU_LETTERS)
    value = _DROP.sub('', value)
    value = value.casefold().replace('_', ' ').replace('-', ' ')
    value = _UNWANTED.sub(' ', value)
    value = _SPACES.sub(' ', value).strip()
    return value.strip('./ ')


def clean_label(text: str, max_length: int = 120) -> str:
    """Tidy free text for display: collapse spaces and cut to a safe length."""
    value = unicodedata.normalize('NFKC', text or '')
    value = _SPACES.sub(' ', _CONTROL.sub('', value)).strip()
    return value[:max_length].strip()


def preview(text: str, max_length: int = 90) -> str:
    """The start of a longer text on one line, cut at a word and ended with an ellipsis when it was cut."""
    value = ' '.join((text or '').split())
    if len(value) <= max_length:
        return value
    cut = value[:max_length].rsplit(' ', 1)[0] if ' ' in value[:max_length] else value[:max_length]
    return cut.rstrip(' .,;:') + '…'


def join_names(names: list[str], limit: int = 3) -> str:
    """Join names as 'A', 'A and B', 'A, B and C' or 'A, B, C and 2 more'."""
    if not names:
        return ''
    shown = names[:limit]
    rest = len(names) - len(shown)
    if rest > 0:
        return f'{", ".join(shown)} and {rest} more'
    if len(shown) == 1:
        return shown[0]
    return f'{", ".join(shown[:-1])} and {shown[-1]}'


_VOWEL_LETTERS = set('AEFHILMNORSX')


def with_article(phrase: str) -> str:
    """'data analyst' -> 'a data analyst', 'accountant' -> 'an accountant', 'HR officer' -> 'an HR officer'."""
    phrase = phrase.strip()
    if not phrase:
        return phrase
    first = phrase.split()[0]
    if len(first) > 1 and first.isupper():
        vowel = first[0] in _VOWEL_LETTERS
    else:
        lowered = first.lower()
        vowel = lowered[0] in 'aeiou' and not lowered.startswith(('uni', 'use', 'usu', 'eu', 'one'))
        vowel = vowel or lowered.startswith(('hour', 'honest', 'honour'))
    return f'{"an" if vowel else "a"} {phrase}'
