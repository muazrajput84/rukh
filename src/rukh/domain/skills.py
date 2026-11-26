"""Skill lookup: exact names and aliases first, then fuzzy matching with RapidFuzz."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from rapidfuzz import fuzz, process

from rukh.domain.text import normalise

AUTO_ACCEPT = 88.0
SUGGEST_FROM = 80.0
PREFIX_SCORE = 96.0
SHORT_QUERY = 3


@dataclass(frozen=True, slots=True)
class SkillEntry:
    key: str
    label: str
    kind: str = 'technical'
    aliases: tuple[str, ...] = ()
    related: dict[str, float] = field(default_factory=dict)

    def names(self) -> list[str]:
        return [self.label, *self.aliases]


@dataclass(frozen=True, slots=True)
class SkillMatch:
    key: str
    label: str
    kind: str
    score: float
    matched: str

    @property
    def exact(self) -> bool:
        return self.score >= 100.0


class DuplicateAliasError(ValueError):
    """Raised when one name points at two different skills."""


class SkillIndex:
    """Resolves free text such as 'powerbi', 'ڈیٹا تجزیہ' or 'excell' to catalogue skills."""

    def __init__(self, entries: Iterable[SkillEntry]) -> None:
        self._entries: dict[str, SkillEntry] = {}
        self._names: dict[str, str] = {}
        for entry in entries:
            self._entries[entry.key] = entry
            for name in entry.names():
                norm = normalise(name)
                if not norm:
                    continue
                owner = self._names.get(norm)
                if owner is not None and owner != entry.key:
                    raise DuplicateAliasError(f'"{name}" is used by both {owner} and {entry.key}')
                self._names[norm] = entry.key
        # Very short names (R, JS, ML) are only matched exactly or by prefix, never fuzzily.
        self._choices = [name for name in self._names if len(name) > SHORT_QUERY]

    def __len__(self) -> int:
        return len(self._entries)

    def __contains__(self, key: object) -> bool:
        return key in self._entries

    def get(self, key: str) -> SkillEntry | None:
        return self._entries.get(key)

    def entries(self) -> list[SkillEntry]:
        return list(self._entries.values())

    def names(self) -> dict[str, str]:
        """Every normalised name and alias, mapped to its skill key."""
        return dict(self._names)

    def search(self, text: str, limit: int = 5, exclude: Iterable[str] = ()) -> list[SkillMatch]:
        """Best matching skills for the text, strongest first, one result per skill."""
        query = normalise(text)
        if not query:
            return []
        skip = set(exclude)
        found: dict[str, SkillMatch] = {}

        exact_key = self._names.get(query)
        if exact_key and exact_key not in skip:
            entry = self._entries[exact_key]
            found[exact_key] = SkillMatch(entry.key, entry.label, entry.kind, 100.0, query)

        if len(query) <= SHORT_QUERY:
            # Very short input only matches names that start with it, to avoid noise.
            for name, key in self._names.items():
                if key in skip or key in found or not name.startswith(query):
                    continue
                entry = self._entries[key]
                found[key] = SkillMatch(key, entry.label, entry.kind, SUGGEST_FROM, name)
        else:
            candidates = [(name, float(score)) for name, score, _ in process.extract(
                query, self._choices, scorer=fuzz.WRatio, limit=limit * 6, score_cutoff=SUGGEST_FROM)]
            # A name whose words start with the typed words, as "linear algebra" does for "linear alg", is what the
            # person is typing, so it ranks above names that only look alike ("inorganic chemistry" for "organic
            # chem").
            typed = query.split()
            for name in self._names:
                words = name.split()
                if len(words) >= len(typed) and all(w.startswith(t) for w, t in zip(words, typed, strict=False)):
                    candidates.append((name, PREFIX_SCORE))
            for name, score in candidates:
                key = self._names[name]
                if key in skip:
                    continue
                current = found.get(key)
                if current is None or score > current.score:
                    entry = self._entries[key]
                    found[key] = SkillMatch(key, entry.label, entry.kind, float(min(score, 99.0)), name)

        ranked = sorted(found.values(), key=lambda m: (-m.score, len(m.label), m.label))
        return ranked[:limit]

    def resolve(self, text: str, exclude: Iterable[str] = ()) -> SkillMatch | None:
        """A single confident match, or None when the text is unknown or ambiguous."""
        matches = self.search(text, limit=2, exclude=exclude)
        if not matches:
            return None
        best = matches[0]
        if best.exact:
            return best
        if best.score < AUTO_ACCEPT:
            return None
        if len(matches) > 1 and matches[1].score >= best.score - 3:
            return None
        typed, matched = set(normalise(text).split()), set(best.matched.split())
        if len(typed) > 1 and typed < matched:
            # Every typed word sits inside a longer, narrower name, as "web development" does in "python web
            # development". That is too general to count as this skill without the person choosing it.
            return None
        return best
