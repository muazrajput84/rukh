"""Interest Test: 30 statements, one at a time, saved as the person answers."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from nicegui import ui

from rukh.domain import riasec
from rukh.services import interests
from rukh.ui.components import box, button, icon, link_button, text, text_button
from rukh.ui.pages.profile import riasec_rows

if TYPE_CHECKING:
    from rukh.ui.shell import AppShell

ADVANCE_DELAY = 0.32


class InterestPage:
    def __init__(self, shell: AppShell) -> None:
        self.shell = shell
        self.user_id = shell.user_id
        self.state = interests.get_state(self.user_id)
        self.items = interests.items()
        self.index = self.state.next_index
        self.busy = False
        self.showing_result = self.state.complete

    def build(self) -> None:
        ui.page_title('Interest Test · Rukh')
        with box('rz-page'):
            with box('rz-head rz-in', 'header'), box('rz-head__text'):
                text('Interest Test', 'rz-title', 'h1')
                text(f'{len(self.items)} short statements about work activities. '
                     'There are no right or wrong answers.', 'rz-subtitle', 'p')
            with box('rz-grid-main-aside'):
                with box('rz-card rz-in rz-d1', 'section').style('min-height: 560px; padding: 28px 32px'):
                    self.body()
                self.about()

    @ui.refreshable_method
    def body(self) -> None:
        if self.showing_result and self.state.scores and self.state.code:
            self._result()
        else:
            self._question()

    def _question(self) -> None:
        total = len(self.items)
        item = self.items[self.index]
        answered = self.state.answered
        left = total - answered
        chosen = self.state.answers[self.index]
        with box('rz-col rz-gap-10'):
            with box('rz-row rz-row--between rz-note'):
                text(f'Question {self.index + 1} of {total}')
                text('Last one' if left == 1 else ('All answered' if left == 0 else f'{left} left'))
            with box('rz-track').props(f'role=progressbar aria-label="Test progress" aria-valuemin=0 '
                                       f'aria-valuemax={total} aria-valuenow={answered}'):
                box('rz-fill').style(f'width: {answered / total * 100:.1f}%; animation: none')
        with box('rz-col rz-gap-22 rz-slide').style('margin-top: 44px'):
            with box('rz-col rz-gap-10'):
                text(interests.prompt(), 'rz-subtitle').props('id=rz-prompt')
                text(item.text, 'rz-statement', 'h2').props('id=rz-statement')
            # Choosing an answer moves on to the next statement, so arrow keys only move focus here.
            with box('rz-col rz-gap-6').props('role=radiogroup aria-labelledby=rz-statement data-arrows=focus').style(
                    'max-width: 520px'):
                for value, label in enumerate(riasec.ANSWER_LABELS):
                    option = text(label, 'rz-option', 'button').props(
                        f'type=button role=radio data-fk=answer-{value} '
                        f'aria-checked={"true" if chosen == value else "false"}')
                    option.on('click', lambda _, v=value: self.answer(v))
                    with option:
                        box('rz-option__dot', 'span')
        with box('rz-row rz-gap-12').style('margin-top: auto; padding-top: 24px'):
            back = text_button('Previous', self.previous).style('display: inline-flex; align-items: center; gap: 4px')
            with back:
                icon('back', 13, 2.4)
            back.style('flex-direction: row-reverse')
            if self.index == 0:
                back.props('disabled')
            note = 'Choose an answer to continue. Your progress is saved.'
            if self.state.has_result and not self.state.complete:
                note = 'Your earlier result stays in use until you finish this attempt.'
            text(note, 'rz-note rz-push')

    def _result(self) -> None:
        scores = self.state.scores or {}
        code = self.state.code or ''
        with box('rz-col rz-gap-22 rz-in'):
            with box('rz-row rz-gap-16'):
                with box('rz-done', 'span'):
                    icon('check', 24, 2.8)
                with box('rz-col rz-gap-2'):
                    text(f'Test complete · {len(self.items)} of {len(self.items)}', 'rz-note')
                    text(f'Your interest code is {code}', '', 'h2').style(
                        'font-size: 22px; font-weight: 700; letter-spacing: -0.015em')
            text(riasec.summary_sentence(code), '', 'p').style('font-size: 15px; line-height: 1.55; max-width: 600px')
            with box().style('max-width: 560px'):
                riasec_rows(scores)
            with box('rz-row rz-gap-10'):
                link_button('See Your Matches', '/matches')
                button('Retake Test', self.retake, variant='secondary')
            text('Your interest code counts for 30% of each Match Score by default. You can change the balance on '
                 'the Matches page.', 'rz-caption', 'p')

    @ui.refreshable_method
    def about(self) -> None:
        code = self.state.code or ''
        aside = box('rz-card rz-card--pad rz-in rz-d2', 'aside').props('aria-labelledby=rz-about')
        with aside.style('gap: 16px; padding: 22px'):
            text('About the Test', 'rz-h3', 'h2').props('id=rz-about')
            text('Your answers give a score for six interest areas. Your three strongest areas form your interest '
                 'code, which counts for 30% of each Match Score by default.', 'rz-note', 'p')
            with box('rz-col rz-gap-12', 'dl'):
                for area in riasec.AREAS:
                    with box('rz-row rz-gap-10').style('align-items: flex-start'):
                        text(area, f'rz-letter rz-num{" rz-letter--on" if area in code else ""}', 'dt')
                        with box('rz-col rz-gap-2', 'dd'):
                            text(riasec.NAMES[area]).style('font-size: 13px; font-weight: 600')
                            text(riasec.DESCRIPTIONS[area], 'rz-caption')
            text('The statements were written by the Rukh team for Pakistani students and graduates. They follow the '
                 'Holland (RIASEC) model, which the O*NET Interest Profiler also uses.', 'rz-caption', 'p').style(
                'padding-top: 12px; border-top: 1px solid var(--rz-sep)')

    async def answer(self, value: int) -> None:
        if self.busy:
            return
        self.busy = True
        try:
            self.state = interests.save_answer(self.user_id, self.index, value)
            self.body.refresh()
            await asyncio.sleep(ADVANCE_DELAY)
            if self.state.complete:
                self.showing_result = True
                self.about.refresh()
            else:
                self.index = self._next_unanswered(self.index)
            self.body.refresh()
        finally:
            self.busy = False

    def _next_unanswered(self, current: int) -> int:
        answers = self.state.answers
        for offset in range(1, len(answers) + 1):
            candidate = (current + offset) % len(answers)
            if answers[candidate] is None:
                return candidate
        return current

    def previous(self) -> None:
        if self.index > 0 and not self.busy:
            self.index -= 1
            self.body.refresh()

    def retake(self) -> None:
        interests.reset(self.user_id)
        self.state = interests.get_state(self.user_id)
        self.index = 0
        self.showing_result = False
        self.body.refresh()


def page(shell: AppShell) -> None:
    InterestPage(shell).build()
