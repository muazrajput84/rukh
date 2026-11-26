"""Documents Ask Rukh can cite: careers from the catalogue, help articles and, when allowed, the person's own
results. Retrieval uses BM25, so answers are grounded in Rukh's own data."""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from functools import cache
from typing import Any

from rukh.db.seed import load_starter
from rukh.domain import riasec
from rukh.domain.education import requirement_text
from rukh.domain.text import join_names, normalise
from rukh.services.catalog import Catalog, get_catalog

K1 = 1.5
B = 0.75
STOP_WORDS = (
    'a an and are as at be by can do does for from how i in is it me my of on or should so that the this '
    'to what when where which who why will with would you your about am was were have has had if into '
    'than then them they there these those our we he she his her its not no yes do did get got want'
)
STOP = frozenset(STOP_WORDS.split())


@dataclass(frozen=True, slots=True)
class Document:
    id: str
    label: str
    text: str
    link: str | None = None
    kind: str = 'help'


def tokens(text: str) -> list[str]:
    return [t for t in re.findall(r'[\w+#]+', normalise(text)) if t not in STOP and len(t) > 1]


def career_document(key: str, catalog: Catalog | None = None) -> Document:
    catalog = catalog or get_catalog()
    occ = catalog.occupations[key]
    core = [s.label for s in occ.skills if s.essential]
    extra = [s.label for s in occ.skills if not s.essential]
    code = riasec.holland_code(occ.riasec)
    text = (f'{occ.title} ({occ.field}, ISCO-08 {occ.isco08}). {occ.summary} Typical tasks: '
            f'{"; ".join(t.rstrip(".") for t in occ.tasks)}. Core skills: {join_names(core, len(core))}. '
            f'Useful extras: {join_names(extra, len(extra))}. Usual entry education: '
            f'{requirement_text(occ.education)}. Interest profile: {", ".join(riasec.NAMES[c] for c in code)}.')
    return Document(f'career:{key}', f'Career: {occ.title}', text, f'/explore?career={key}', 'career')


def scholarship_document(programme: Any) -> Document:
    """A programme from the scholarship list, in Rukh's own words. No links: the page explains where to apply."""
    text = (f'{programme.name}, offered by {programme.provider} ({programme.country}; {programme.level}; '
            f'{programme.funding}). Covers: {programme.covers} Who can apply: {programme.who} English: '
            f'{programme.english} Usually opens: {programme.months}. How to apply: {programme.route} '
            f'Tips: {programme.tips}')
    return Document(f'scholarship:{programme.key}', f'Scholarship: {programme.name}', text,
                    f'/scholarships?key={programme.key}', 'scholarship')


def _fold(text: str) -> str:
    """Lower case without accents, so 'Turkiye' finds 'Türkiye'."""
    return ''.join(c for c in unicodedata.normalize('NFKD', normalise(text)) if not unicodedata.combining(c))


GENERIC_NAME_WORDS = frozenset((
    'scholarship', 'scholarships', 'programme', 'program', 'programmes', 'fellowship', 'fellowships', 'government',
    'international', 'joint', 'masters', 'master', 'phd', 'doctoral', 'graduate', 'global', 'excellence', 'the',
    'of', 'for', 'and', 'in', 'award', 'awards', 'grant', 'grants', 'university', 'scheme', 'research',
    'foundation', 'students', 'student',
))


@cache
def _scholarship_names() -> tuple[tuple[str, str], ...]:
    """(phrase, key) pairs: each programme's full name and its first two distinctive words."""
    from rukh.services import scholarships

    pairs: list[tuple[str, str]] = []
    for p in scholarships.programmes():
        full = _fold(p.name.split('(')[0])
        pairs.append((full, p.key))
        words = [w for w in re.findall(r'[\w]+', full) if w not in GENERIC_NAME_WORDS and len(w) > 2]
        if words:
            short = ' '.join(words[:2])
            if short != full:
                pairs.append((short, p.key))
            if len(words) >= 2 and len(words[0]) >= 5:
                pairs.append((words[0], p.key))
    return tuple(sorted(pairs, key=lambda pair: -len(pair[0])))


def mentioned_scholarships(text: str) -> list[str]:
    """Programmes named in the text, in the order they appear, for example 'Erasmus Mundus' or 'Chevening'."""
    original = f' {_fold(text)} '
    norm = original
    found: list[tuple[int, str]] = []
    for phrase, key in _scholarship_names():
        target = f' {phrase} '
        if target in norm and key not in {k for _, k in found}:
            found.append((original.find(target), key))
            norm = norm.replace(target, ' ' * len(target))
    return [key for _, key in sorted(found)]


@cache
def _articles() -> tuple[Document, ...]:
    return tuple(Document(f'help:{a["key"]}', a['title'], a['text'], None, 'help')
                 for a in load_starter('knowledge.json')['articles'])


def article(doc_id: str) -> Document | None:
    return next((d for d in _articles() if d.id == doc_id), None)


@dataclass
class Index:
    docs: list[Document]
    tfs: list[Counter[str]]
    lengths: list[int]
    df: Counter[str]
    average: float

    @classmethod
    def build(cls, docs: list[Document]) -> Index:
        tfs = [Counter(tokens(d.label + ' ' + d.label + ' ' + d.text)) for d in docs]
        lengths = [sum(tf.values()) for tf in tfs]
        df: Counter[str] = Counter()
        for tf in tfs:
            df.update(tf.keys())
        return cls(docs, tfs, lengths, df, (sum(lengths) / len(lengths)) if lengths else 1.0)

    def search(self, query: str, limit: int = 4) -> list[tuple[float, Document]]:
        terms = tokens(query)
        n = len(self.docs)
        results = []
        for doc, tf, length in zip(self.docs, self.tfs, self.lengths, strict=True):
            score = 0.0
            for term in terms:
                f = tf.get(term, 0)
                if not f:
                    continue
                idf = math.log(1 + (n - self.df[term] + 0.5) / (self.df[term] + 0.5))
                score += idf * f * (K1 + 1) / (f + K1 * (1 - B + B * length / self.average))
            if score > 0:
                results.append((score, doc))
        results.sort(key=lambda pair: -pair[0])
        return results[:limit]


_index: Index | None = None
_index_catalog: object | None = None  # the catalogue object itself, so a reused id can never match


def base_index() -> Index:
    """Careers and help articles. Rebuilt when the catalogue changes."""
    global _index, _index_catalog
    catalog = get_catalog()
    if _index is None or _index_catalog is not catalog:
        from rukh.services import scholarships

        docs = [career_document(k, catalog) for k in catalog.occupations] + list(_articles())
        docs += [scholarship_document(p) for p in scholarships.programmes()]
        _index = Index.build(docs)
        _index_catalog = catalog
    return _index


def mentioned_careers(text: str) -> list[str]:
    """Careers named in the text, longest names first so 'data scientist' wins over 'data'."""
    norm = f' {normalise(text)} '
    found = []
    for key, occ in sorted(get_catalog().occupations.items(), key=lambda kv: -len(kv[1].title)):
        title = normalise(occ.title.split('(')[0])
        if f' {title} ' in norm or f' {title}s ' in norm:
            found.append(key)
            norm = norm.replace(f' {title}', ' ')
    return found


def retrieve(query: str, personal: list[Document], limit: int = 4) -> list[Document]:
    """Personal documents first when relevant, then named careers, then the best BM25 matches."""
    chosen: list[Document] = []
    personal_index = Index.build(personal) if personal else None
    if personal_index:
        for _, doc in personal_index.search(query, limit=2):
            chosen.append(doc)
    for key in mentioned_careers(query)[:2]:
        doc = career_document(key)
        if doc.id not in {d.id for d in chosen}:
            chosen.append(doc)
    for _, doc in base_index().search(query, limit=limit + 2):
        if len(chosen) >= limit:
            break
        if doc.id not in {d.id for d in chosen}:
            chosen.append(doc)
    return chosen[:limit]
