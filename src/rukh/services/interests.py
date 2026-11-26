"""The interest test: saving answers as the person goes, scoring when complete."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache

from sqlmodel import select

from rukh.db.engine import session_scope
from rukh.db.models import InterestResult, utcnow
from rukh.db.seed import load_starter
from rukh.domain import riasec
from rukh.domain.riasec import InterestItem


@cache
def items() -> tuple[InterestItem, ...]:
    data = load_starter('interest_items.json')
    return tuple(InterestItem(int(i['number']), str(i['area']), str(i['text'])) for i in data['items'])


def instrument() -> str:
    return str(load_starter('interest_items.json')['instrument'])


def prompt() -> str:
    return str(load_starter('interest_items.json')['prompt'])


@dataclass(frozen=True, slots=True)
class InterestState:
    answers: list[int | None]
    scores: dict[str, int] | None
    code: str | None

    @property
    def answered(self) -> int:
        return sum(1 for a in self.answers if a is not None)

    @property
    def has_result(self) -> bool:
        """A finished result exists (possibly from an earlier attempt while a retake is under way)."""
        return self.code is not None

    @property
    def complete(self) -> bool:
        return self.code is not None and self.answered == len(self.answers)

    @property
    def next_index(self) -> int:
        """First unanswered question, or the last one when all are answered."""
        for index, answer in enumerate(self.answers):
            if answer is None:
                return index
        return len(self.answers) - 1


def _blank() -> list[int | None]:
    return [None] * len(items())


def get_state(user_id: int) -> InterestState:
    with session_scope() as session:
        row = session.exec(select(InterestResult).where(InterestResult.user_id == user_id)).first()
        if row is None:
            return InterestState(_blank(), None, None)
        answers = list(row.answers) + [None] * (len(items()) - len(row.answers))
        return InterestState(answers[:len(items())], dict(row.scores) if row.scores else None, row.code)


def save_answer(user_id: int, index: int, value: int) -> InterestState:
    """Store one answer. The result is scored as soon as every question has an answer."""
    if not 0 <= index < len(items()):
        raise ValueError('question out of range')
    if not 0 <= value <= riasec.MAX_ANSWER:
        raise ValueError('answer out of range')
    with session_scope() as session:
        row = session.exec(select(InterestResult).where(InterestResult.user_id == user_id)).first()
        if row is None:
            row = InterestResult(user_id=user_id, instrument=instrument(), answers=_blank())
        answers = list(row.answers) + [None] * (len(items()) - len(row.answers))
        answers[index] = value
        row.answers = answers
        row.updated_at = utcnow()
        if all(a is not None for a in answers):
            scores = riasec.score_answers(items(), answers)
            row.scores = scores
            row.code = riasec.holland_code(scores)
            row.completed_at = utcnow()
        session.add(row)
        return InterestState(answers, dict(row.scores) if row.scores else None, row.code)


def reset(user_id: int) -> None:
    """Start again. Earlier results stay in use for matching until the new test is finished."""
    with session_scope() as session:
        row = session.exec(select(InterestResult).where(InterestResult.user_id == user_id)).first()
        if row is None:
            return
        row.answers = _blank()
        row.updated_at = utcnow()
        session.add(row)
