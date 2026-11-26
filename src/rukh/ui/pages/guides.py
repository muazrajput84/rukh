"""Guides: English tests compared, the usual attestation order for Pakistani documents, and a scam checker.

General information only. Rukh does not book tests or attest documents, and the scam checker looks at the words only.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from nicegui import ui

from rukh.services import admin, guides
from rukh.ui.components import (
    Segmented,
    area,
    box,
    bullets,
    button,
    error_toast,
    icon,
    link_button,
    page_header,
    text,
    text_button,
    track,
)
from rukh.ui.safety import attr

if TYPE_CHECKING:
    from rukh.ui.shell import AppShell

TABS = (('english', 'English Tests'), ('attestation', 'Attestation'), ('scams', 'Avoid Scams'))
EXAMPLE = ('Congratulations! You have been selected for a fully funded master’s scholarship abroad with a guaranteed '
           'visa. Pay PKR 45,000 processing fee within 24 hours to confirm your seat. Send a copy of your passport '
           'and CNIC on WhatsApp to 0300 0000000. No interview needed.')
COLUMNS = ('Test', 'How you take it', 'Results', 'Usually valid', 'Good to know')


class GuidesPage:
    def __init__(self, shell: AppShell, tab: str = 'english') -> None:
        self.shell = shell
        self.user_id = shell.user_id
        self.tab = tab if tab in dict(TABS) else 'english'
        self.result: guides.ScamResult | None = None
        self.checked_text = ''

    def build(self) -> None:
        ui.page_title('Guides · Rukh')
        with box('rz-page'):
            with page_header('Guides', 'Plain answers to the questions every applicant asks. General information; '
                                       'always confirm with the official source.') as head:
                head.classes('rz-gd-head')
                Segmented(TABS, self.tab, self._set_tab, label='Guide', cls='rz-gd-tabs')
            self.body()

    def _set_tab(self, key: str) -> None:
        self.tab = key
        ui.navigate.history.replace(f'/guides?tab={key}')
        self.body.refresh()

    @ui.refreshable_method
    def body(self) -> None:
        {'english': self.english, 'attestation': self.attestation, 'scams': self.scams}[self.tab]()

    # English tests

    def english(self) -> None:
        with box('rz-col rz-gap-16 rz-in rz-d1'):
            with box('rz-gd-english'):
                with box('rz-card rz-gd-tests', 'section').props('aria-labelledby=rz-gd-tests'):
                    with box('rz-col rz-gap-2 rz-gd-tests__head'):
                        text('English tests compared', 'rz-h2', 'h2').props('id=rz-gd-tests')
                        text('Each programme sets its own minimum score. Check it before you book.', 'rz-caption')
                    self.tests_table()
                    text(f'Checked in {guides.CHECKED}. Fees change often, so check the current fee on each test’s '
                         'official website. Rukh does not book tests.', 'rz-caption rz-gd-tests__foot', 'p')
                with box('rz-card rz-card--pad rz-gd-which', 'section').props('aria-labelledby=rz-gd-which'):
                    self.which()
            with box('rz-card rz-card--pad rz-gd-prep', 'section').props('aria-labelledby=rz-gd-prep'):
                text('Before you book', 'rz-h2', 'h2').props('id=rz-gd-prep')
                with box('rz-grid-4 rz-gd-steps', 'ol'):
                    for number, (title, body) in enumerate(guides.BEFORE_YOU_BOOK, 1):
                        with box('rz-gd-step', 'li'):
                            text(str(number), 'rz-gd-num').props('aria-hidden=true')
                            text(title, 'rz-h3')
                            text(body, 'rz-note')

    def tests_table(self) -> None:
        with box('rz-gd-tablewrap'), ui.element('table').classes('rz-dtable rz-gd-table'):
            with ui.element('thead'), ui.element('tr'):
                for name in COLUMNS:
                    text(name, '', 'th').props('scope=col')
            with ui.element('tbody'):
                for test in guides.ENGLISH_TESTS:
                    with ui.element('tr').mark(f'test-{test.key}'):
                        text(test.name, 'rz-gd-table__name', 'th').props(f'scope=row data-label="{attr(COLUMNS[0])}"')
                        for label, value in zip(COLUMNS[1:], (test.how, test.results, test.valid, test.note),
                                                strict=True):
                            cls = 'rz-gd-table__note' if label == 'Good to know' else ''
                            text(value, cls, 'td').props(f'data-label="{attr(label)}"')

    def which(self) -> None:
        advice = guides.which_test(self.user_id)
        with box('rz-col rz-gap-2'):
            text('Which test for you?', 'rz-h2', 'h2').props('id=rz-gd-which')
            if advice.empty:
                text('Based on the scholarships you save.', 'rz-caption')
            else:
                plural = 's' if advice.total != 1 else ''
                text(f'Named by your {advice.total} saved scholarship{plural}, read from each one’s published English '
                     'rule.', 'rz-caption')
        if advice.empty:
            text('Save the scholarships you plan to apply for, and Rukh shows which English tests each one names, '
                 'so you can choose one test that works for all of them.', 'rz-note', 'p')
            link_button('Find Scholarships', '/scholarships', variant='tinted', size='sm').classes(
                'rz-gd-which__cta').mark('find-scholarships')
            return
        with box('rz-col rz-gap-12').props('role=list'):
            for item in advice.counts:
                share = 100 * item.count / advice.total
                fill = 'rz-fill--green' if item.count == advice.total else ('' if item.count else 'rz-fill--neutral')
                if 0 < item.count < advice.total and share < 50:
                    fill = 'rz-fill--orange'
                with box('rz-col rz-gap-6').props('role=listitem').mark(f'accept-{item.key}'):
                    with box('rz-row rz-row--between'):
                        text(item.name, 'rz-gd-which__name')
                        text(f'{item.count} of {advice.total}', 'rz-caption rz-num')
                    track(share, fill, label=f'{item.name}: named by {item.count} of {advice.total}')
        with ui.element('details').classes('rz-gd-rules'):
            text('What each scholarship says', 'rz-gd-rules__summary', 'summary')
            with box('rz-col rz-gap-10 rz-gd-rules__list', 'ul'):
                for rule in advice.rules:
                    with box('rz-col rz-gap-2', 'li'):
                        text(rule.programme.name, 'rz-gd-rules__name')
                        text(rule.summary, 'rz-caption')
                        text(f'“{rule.rule.text}”', 'rz-caption rz-gd-rules__quote')
        with box('rz-gd-suggest'):
            with box('rz-gd-suggest__icon', 'span'):
                icon('info', 14, 2.2)
            with box('rz-col rz-gap-4'):
                with box('rz-note', 'p').mark('test-suggestion'):
                    if advice.lead:
                        text(f'Suggestion: {advice.lead}. ', 'rz-gd-suggest__lead')
                    text(advice.suggestion)
                if advice.timing:
                    text(advice.timing, 'rz-note', 'p')

    # Attestation

    def attestation(self) -> None:
        with box('rz-col rz-gap-16 rz-in rz-d1'):
            with box('rz-card rz-card--lg rz-gd-order', 'section').props('aria-labelledby=rz-gd-order'):
                with box('rz-col rz-gap-2'):
                    text('The usual order', 'rz-h2', 'h2').props('id=rz-gd-order')
                    text('Many programmes only want scanned copies when you apply. Attestation is usually needed '
                         'later, for the visa or enrolment.', 'rz-caption')
                with box('rz-gd-chain', 'ol'):
                    for number, (title, scope, body) in enumerate(guides.ATTESTATION_STEPS, 1):
                        with box('rz-gd-link', 'li').mark(f'attest-{number}'):
                            with box('rz-gd-link__top'):
                                text(str(number), 'rz-gd-link__num').props('aria-hidden=true')
                                box('rz-gd-link__line', 'span')
                            text(title, 'rz-h3')
                            text(scope, 'rz-gd-link__for')
                            text(body, 'rz-note')
            with box('rz-grid-3'):
                for title, items in guides.ATTESTATION_CARDS:
                    with box('rz-card rz-card--pad rz-gd-acard', 'section'):
                        text(title, 'rz-h3', 'h3')
                        bullets(items).classes('rz-gd-bullets')
            with box('rz-infobox rz-gd-confirm'):
                icon('info', 16, 2)
                text(f'General information, checked in {guides.CHECKED}. Confirm the current process, documents and '
                     'fees with HEC, IBCC and MOFA on their official websites before you go. Rukh does not attest '
                     'documents and cannot check them.', 'rz-note', 'p')

    # Scams

    def scams(self) -> None:
        with box('rz-gd-scams rz-in rz-d1'):
            with box('rz-card rz-card--lg rz-gd-check', 'section').props('aria-labelledby=rz-gd-check'):
                with box('rz-col rz-gap-2'):
                    text('Check an offer', 'rz-h2', 'h2').props('id=rz-gd-check')
                    text('Paste a message, email or advert you received. Rukh looks for common warning signs.',
                         'rz-caption', 'label').props('for=rz-gd-text')
                self.scam_text = area(value=self.checked_text, placeholder='Paste the message here') \
                    .classes('rz-gd-text').props(f'for=rz-gd-text maxlength={guides.MAX_SCAM_TEXT}').mark('scam-text')
                with box('rz-gd-check__bar'):
                    with box('rz-row rz-gap-8 rz-row--wrap'):
                        text('Rukh checks the words only. Nothing you paste is saved.', 'rz-caption')
                        text_button('Try an Example', self._example, 'rz-link rz-gd-example').mark('scam-example')
                    with box('rz-row rz-gap-8'):
                        button('Clear', self._clear, variant='secondary', size='sm').mark('scam-clear')
                        button('Check', self._check, size='sm').mark('scam-check')
                self.findings()
            with box('rz-col rz-gap-16'):
                with box('rz-card rz-card--pad', 'section').props('aria-labelledby=rz-gd-safe'):
                    text('Stay safe', 'rz-h2', 'h2').props('id=rz-gd-safe')
                    bullets(guides.STAY_SAFE).classes('rz-gd-bullets')
                with box('rz-card rz-card--pad', 'section').props('aria-labelledby=rz-gd-report'):
                    text('If you were targeted', 'rz-h2', 'h2').props('id=rz-gd-report')
                    bullets(guides.IF_TARGETED).classes('rz-gd-bullets')
                with box('rz-gd-honest'):
                    with box('rz-gd-honest__icon', 'span'):
                        icon('shield', 14, 2)
                    text('Rukh checks the text you paste for warning signs. It never says that a named company or '
                         'person is a scam.', 'rz-caption', 'p')

    def _check(self) -> None:
        value = (self.scam_text.value or '').strip()
        if len(value) < 10:
            error_toast('Paste the message or offer first.')
            return
        self.checked_text = value
        self.result = guides.check_scam(value)
        admin.record('guides.scam_check')
        self.findings.refresh()

    def _example(self) -> None:
        self.scam_text.value = EXAMPLE
        self._check()

    def _clear(self) -> None:
        self.scam_text.value = ''
        self.checked_text = ''
        self.result = None
        self.findings.refresh()

    @ui.refreshable_method
    def findings(self) -> None:
        result = self.result
        if result is None:
            return
        box('rz-sep', 'span')
        tone = 'red' if result.high else ('orange' if result.signs else 'green')
        with box('rz-gd-verdict').props('role=status aria-live=polite').mark('scam-verdict'):
            with box(f'rz-gd-verdict__icon rz-gd-verdict__icon--{tone}', 'span'):
                icon('alert' if result.signs else 'check', 18, 2)
            with box('rz-col rz-gap-2'):
                text(result.headline, 'rz-h3')
                text(result.advice, 'rz-note')
        if not result.signs:
            return
        with box('rz-gd-signs', 'ul'):
            for sign in result.signs:
                with box('rz-gd-sign', 'li').mark(f'sign-{sign.key}'):
                    pill = 'rz-pill rz-pill--red' if sign.level == 'high' else 'rz-pill rz-pill--orange'
                    text(sign.level_label, f'{pill} rz-gd-sign__level')
                    with box('rz-col rz-gap-2'):
                        text(sign.title, 'rz-gd-sign__title')
                        text(sign.text, 'rz-note')
                        if sign.quotes:
                            text('Found: ' + ', '.join(f'“{q}”' for q in sign.quotes), 'rz-caption')
        with box('rz-col rz-gap-6'):
            text('Where Rukh found them', 'rz-overline')
            self.marked_text(result)

    def marked_text(self, result: guides.ScamResult) -> None:
        value = self.checked_text[:guides.MAX_SCAM_TEXT]
        with box('rz-gd-marked', 'p').props('aria-label="Your message with the warning signs marked"'):
            at = 0
            for start, end, level in result.marks():
                if start > at:
                    text(value[at:start])
                text(value[start:end], f'rz-gd-mark rz-gd-mark--{level}', 'mark')
                at = end
            if at < len(value):
                text(value[at:])


def page(shell: AppShell, tab: str = 'english') -> None:
    GuidesPage(shell, tab).build()
