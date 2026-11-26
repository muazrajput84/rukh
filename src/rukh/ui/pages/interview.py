"""Interview Room: a practice interview with Rukh Recruiter, follow-up questions and a report card."""

from __future__ import annotations

from typing import TYPE_CHECKING

from nicegui import events, ui

from rukh.services import interview as service
from rukh.ui.components import (
    Segmented,
    area,
    box,
    bullets,
    button,
    card,
    error_toast,
    field,
    icon,
    link,
    page_header,
    ring,
    text,
    text_button,
    toast,
    track,
)

if TYPE_CHECKING:
    from rukh.ui.shell import AppShell

SUBTITLE = 'Practise with Rukh Recruiter, who asks follow-up questions, then get a report card.'
TIPS = {
    'Behavioural': ('use a real example: situation, task, action, result.',
                    'say what you did yourself, then what changed because of it.',
                    'one clear story is better than several short ones.'),
    'Motivation': ('link your answer to the role and to something you have already done.',
                   'be specific: name a course, project or task that shaped your choice.'),
    'Technical': ('explain your method step by step, then say how you would check it works.',
                  'name the key terms, and give a small example from a project.',
                  'say why you would choose this approach over another.'),
    'Follow-up': ('a short, specific answer of two or three sentences is enough here.',),
}


def score_pill(value: float | None) -> str:
    if value is None:
        return 'rz-pill'
    if value >= 3.8:
        return 'rz-pill rz-pill--green'
    if value < 3.2:
        return 'rz-pill rz-pill--orange'
    return 'rz-pill'


def bar_fill(value: float) -> str:
    if value >= 3.8:
        return 'rz-fill--green'
    if value < 3.2:
        return 'rz-fill--orange'
    return ''


def _words(value: str) -> str:
    n = len(value.split())
    return f'{n} word{"" if n == 1 else "s"}'


class InterviewRoom:
    """Set-up card, fairness note and the interview chat."""

    def __init__(self, shell: AppShell) -> None:
        self.shell = shell
        self.user_id = shell.user_id
        self.room = service.open_room(self.user_id)
        self.busy = False
        self.preparing = False
        if self.room is not None:
            self.role, self.kind, self.count, self.level = (self.room.role, self.room.kind, self.room.count,
                                                            self.room.level)
        else:
            self.role, self.kind, self.count, self.level = service.default_role(shell.user), 'technical', 8, 'entry'
        if self.count not in service.COUNTS:
            self.count = 8

    def build(self) -> None:
        ui.page_title('Interview Room · Rukh')
        self._dialogs()
        with box('rz-page'):
            with page_header('Interview Room', SUBTITLE):
                self.past_link()
            self.grid = box('rz-iv-grid rz-in rz-d1')
            with self.grid:
                with box('rz-iv-side', 'aside').props('aria-label="Interview set-up"'):
                    self._setup()
                    self._fairness()
                self.chat()
        self._live()
        self._scroll(smooth=False)

    # Header and past reports

    @ui.refreshable_method
    def past_link(self) -> None:
        reports = service.past_reports(self.user_id)
        if reports:
            text_button(f'Past Reports ({len(reports)})', self._open_past, 'rz-link rz-iv-past').mark('past-reports')

    def _open_past(self) -> None:
        self.past_list.refresh()
        self.past_dialog.open()

    @ui.refreshable_method
    def past_list(self) -> None:
        reports = service.past_reports(self.user_id)
        if not reports:
            text('Your finished interviews appear here.', 'rz-note', 'p')
            return
        with box('rz-col rz-iv-past-list', 'ul'):
            for item in reports:
                with box('', 'li'), ui.link(target=f'/interview?report={item.id}').classes('rz-iv-past-row rz-plain'):
                    with box('rz-col rz-gap-2 rz-grow'):
                        text(f'{item.role} · {item.kind_label}', 'rz-strong').style('font-size: 14px')
                        text(f'{item.count} questions · {service.date_label(item.created_at)} · {item.label}',
                             'rz-caption')
                    value = f'{item.overall:.1f}' if item.overall is not None else 'In progress'
                    text(value, f'{score_pill(item.overall)} rz-num rz-iv-score')
                    icon('chevron', 13, 2.4).classes('rz-muted')

    # Set-up

    def _setup(self) -> None:
        with card('rz-card--pad rz-iv-setup').props('aria-labelledby=rz-iv-setup-title'):
            text('Set up', 'rz-h2', 'h2').props('id=rz-iv-setup-title')
            with box('rz-col rz-gap-6'):
                text('Role', 'rz-label')
                self.role_input = field(value=self.role, placeholder='Type the role').props(
                    f'maxlength={service.MAX_ROLE} aria-label="Role" autocomplete=off').mark('role')
            with box('rz-col rz-gap-6'):
                text('Interview type', 'rz-label')
                Segmented(tuple(service.KINDS.items()), self.kind, self._set_kind, label='Interview type',
                          role='radiogroup', cls='rz-iv-seg')
            with box('rz-col rz-gap-6'):
                text('Questions', 'rz-label')
                Segmented(tuple((str(n), str(n)) for n in service.COUNTS), str(self.count), self._set_count,
                          label='Number of questions', role='radiogroup')
                self.minutes = text(self._minutes(), 'rz-caption')
            with box('rz-col rz-gap-6'):
                text('Level', 'rz-label')
                Segmented((('entry', 'Entry'), ('experienced', 'Experienced')), self.level, self._set_level,
                          label='Level', role='radiogroup')
            self.start_btn = button('Start a New Interview', self.start, cls='rz-btn--block')
            self.start_btn.mark('start-interview')

    def _minutes(self) -> str:
        return f'About {service.COUNTS.get(self.count, 20)} minutes.'

    def _set_kind(self, value: str) -> None:
        self.kind = value

    def _set_count(self, value: str) -> None:
        self.count = int(value)
        self.minutes.set_text(self._minutes())

    def _set_level(self, value: str) -> None:
        self.level = value

    def _fairness(self) -> None:
        with card('rz-card--pad rz-iv-fair').props('aria-labelledby=rz-iv-fair-title'):
            with box('rz-row rz-gap-10'):
                with box('rz-iv-shield', 'span'):
                    icon('shield', 15, 2)
                text('Fair questions only', 'rz-h3', 'h2').props('id=rz-iv-fair-title')
            text('Rukh never asks about religion, sect, caste, marital status or family plans. If a question feels '
                 'wrong, report it and it is skipped.', 'rz-note', 'p')
            text('When an AI service is used, your answers go to it without your name or contact details.',
                 'rz-note', 'p')

    # Chat

    def _live(self) -> None:
        live = self.room is not None or self.preparing
        if live:
            self.grid.classes(add='is-live')
        else:
            self.grid.classes(remove='is-live')

    @ui.refreshable_method
    def chat(self) -> None:
        room = self.room
        with box('rz-card rz-iv-chat', 'section').props('aria-label=Interview'):
            with box('rz-iv-chat__head'):
                with box('rz-row rz-gap-12').style('min-width: 0'):
                    text('HR', 'rz-iv-avatar').props('aria-hidden=true')
                    with box('rz-col rz-gap-2').style('min-width: 0'):
                        text('Rukh Recruiter', 'rz-strong')
                        caption = (f'{room.role} · {room.kind_label} · {room.level_label}' if room else
                                   'Ready when you are')
                        text(caption, 'rz-caption rz-iv-ellipsis')
                if room is not None:
                    with box('rz-iv-progress'):
                        text(f'Question {room.number} of {room.count}', 'rz-caption rz-num').mark('progress')
                        track(room.progress, label=f'{room.done_mains} of {room.count} questions done')
            if self.preparing:
                self._preparing()
            elif room is None:
                self._empty()
            else:
                self.log = box('rz-iv-log rz-ilog').props('aria-live=polite')
                with self.log:
                    for turn in room.turns():
                        self._turn(turn)
                self._footer(room)

    def _empty(self) -> None:
        with box('rz-iv-empty'):
            text('HR', 'rz-iv-avatar rz-iv-avatar--lg').props('aria-hidden=true')
            text('Your practice interview appears here', 'rz-h2', 'h2')
            text('Choose a role, the type of interview, how many questions and your level, then select Start a new '
                 'interview. Rukh Recruiter asks one question at a time and may ask a follow-up.', 'rz-note',
                 'p').style('max-width: 420px')
            with box('rz-iv-steps', 'ol'):
                for number, label in ((1, 'Answer each question as you would say it'),
                                      (2, 'Skip or report any question'),
                                      (3, 'End and see your report card')):
                    with box('rz-row rz-gap-8', 'li'):
                        text(str(number), 'rz-iv-step')
                        text(label, 'rz-note')

    def _preparing(self) -> None:
        with box('rz-iv-log rz-ilog'):
            with box('rz-imsg'):
                text('HR', 'rz-iv-avatar rz-iv-avatar--sm').props('aria-hidden=true')
                with box('rz-imsg__body'), box('rz-imsg__bubble rz-typing').props(
                        'aria-label="Rukh Recruiter is preparing your questions"'):
                    for _ in range(3):
                        box('rz-typing__dot', 'span')
            text('Preparing your questions…', 'rz-caption').style('padding-left: 40px')

    def _turn(self, turn: service.Turn) -> None:
        if turn.who == 'me':
            with box('rz-imsg rz-imsg--me'), box('rz-imsg__body'):
                text(turn.text, 'rz-imsg__bubble', 'p')
            return
        if turn.who == 'note':
            text(turn.text, 'rz-iv-note', 'p')
            return
        with box('rz-imsg'):
            text('HR', 'rz-iv-avatar rz-iv-avatar--sm').props('aria-hidden=true')
            with box('rz-imsg__body'):
                if turn.tag:
                    pill = 'rz-pill rz-pill--blue' if turn.tag == 'Follow-up' else 'rz-pill'
                    text(turn.tag, f'{pill} rz-iv-tag')
                text(turn.text, 'rz-imsg__bubble rz-iv-bot', 'p')

    def _tip(self, room: service.Room) -> str:
        position = room.current
        if position is None:
            return ''
        question = room.questions[position]
        kind = 'Follow-up' if question.follow_up else question.kind
        options = TIPS.get(kind, TIPS['Behavioural'])
        return options[(question.number or position) % len(options)]

    def _footer(self, room: service.Room) -> None:
        with box('rz-iv-foot'):
            if room.current is None:
                with box('rz-iv-done'):
                    with box('rz-row rz-gap-10'):
                        with box('rz-mark rz-mark--ok', 'span'):
                            icon('check', 12, 3)
                        text('All questions done. Your report card is ready.', 'rz-strong')
                    button('End and See Report', self.end).mark('end-interview')
                return
            with box('rz-row rz-row--between rz-gap-8'):
                with box('rz-iv-tip'):
                    text('Tip:', 'rz-strong')
                    text(self._tip(room))
                self.words = text(_words(''), 'rz-caption rz-num rz-iv-words')
            with box('rz-composer rz-iv-composer'):
                self.answer = area(placeholder='Type your answer').classes('rz-grow rz-iv-answer').props(
                    f'maxlength={service.MAX_ANSWER} aria-label="Your answer" debounce=200').mark('answer')
                self.answer.on_value_change(self._typed)
                self.answer.on('keydown.ctrl.enter', self.send)
                self.answer.on('keydown.meta.enter', self.send)
                self.send_btn = ui.element('button').classes('rz-send').props(
                    'type=button aria-label="Send answer" title="Send answer"').mark('send-answer')
                self.send_btn.on('click', self.send)
                with self.send_btn:
                    icon('send', 16, 2.4)
            with box('rz-row rz-row--between rz-row--wrap rz-gap-8'):
                with box('rz-row rz-gap-16'):
                    text_button('Skip Question', self.skip, 'rz-link rz-iv-small').mark('skip-question')
                    text_button('Report This Question', self.report,
                                'rz-link rz-iv-small rz-iv-muted').mark('report-question')
                button('End and See Report', self.end, variant='secondary', size='sm').mark('end-interview')

    def _typed(self, e: events.ValueChangeEventArguments) -> None:
        self.words.set_text(_words(str(e.value or '')))

    def _scroll(self, smooth: bool = True) -> None:
        if self.room is None or not hasattr(self, 'log'):
            return
        behaviour = 'smooth' if smooth else 'auto'
        # The log is rebuilt on every refresh, so look it up by class and try again until the new message is drawn.
        self.log.client.run_javascript(
            '(() => { const go = () => { const el = document.querySelector(".rz-iv-log"); if (!el) return; '
            f'el.scrollTo({{top: el.scrollHeight, behavior: "{behaviour}"}}); }}; '
            '[60, 250, 600].forEach((ms) => setTimeout(go, ms)); })()')

    # Actions

    async def start(self) -> None:
        if self.busy:
            return
        room = self.room
        if room is not None and room.current is not None and room.answered:
            self.confirm_dialog.open()
            return
        await self._start()

    async def _confirmed_start(self) -> None:
        self.confirm_dialog.close()
        await self._start()

    async def _start(self) -> None:
        role = service.clean_role(self.role_input.value or '')
        if not role:
            error_toast('Enter the role you are practising for')
            return
        self.busy = True
        self.preparing = True
        self.start_btn.set_disabled(True)
        self._live()
        self.chat.refresh()
        try:
            self.room = await service.start(self.user_id, role, self.kind, self.count, self.level)
        except Exception:  # the page must recover whatever goes wrong while preparing questions
            error_toast('Sorry, the interview could not start. Please try again.')
        finally:
            self.busy = False
            self.preparing = False
            self.start_btn.set_disabled(False)
        self.start_btn.set_text('Start a New Interview')
        self._live()
        self.chat.refresh()
        self.past_link.refresh()
        self._scroll(smooth=False)

    async def send(self) -> None:
        room = self.room
        if room is None or self.busy:
            return
        value = (self.answer.value or '').strip()
        if not value:
            toast('Write your answer first')
            return
        self.busy = True
        self.answer.value = ''
        self.send_btn.props('disabled')
        with self.log:
            with box('rz-imsg rz-imsg--me'), box('rz-imsg__body'):
                text(value, 'rz-imsg__bubble', 'p')
            with box('rz-imsg'):
                text('HR', 'rz-iv-avatar rz-iv-avatar--sm').props('aria-hidden=true')
                with box('rz-imsg__body'), box('rz-imsg__bubble rz-typing').props(
                        'aria-label="Rukh Recruiter is writing"'):
                    for _ in range(3):
                        box('rz-typing__dot', 'span')
        self._scroll()
        try:
            self.room = await service.send_answer(self.user_id, room.id, value)
        except Exception:  # keep the answer so nothing typed is lost
            error_toast('Sorry, your answer could not be saved. Please try again.')
            self.room = service.get_room(self.user_id, room.id)
            self.busy = False
            self.chat.refresh()
            self.answer.value = value
            return
        self.busy = False
        self.chat.refresh()
        self._scroll()

    def skip(self) -> None:
        if self.room is None or self.busy:
            return
        self.room = service.skip(self.user_id, self.room.id)
        self.chat.refresh()
        self._scroll()

    def report(self) -> None:
        if self.room is None or self.busy:
            return
        self.room = service.skip(self.user_id, self.room.id, report=True)
        toast('Thank you. The question was reported and skipped.')
        self.chat.refresh()
        self._scroll()

    def end(self) -> None:
        room = self.room
        if room is None or self.busy:
            return
        if not room.answered:
            toast('Answer at least one question to see a report')
            return
        service.finish(self.user_id, room.id)
        ui.navigate.to(f'/interview?report={room.id}')

    # Dialogs

    def _dialogs(self) -> None:
        with ui.dialog() as self.past_dialog, box('rz-sheet'):
            text('Past Reports', 'rz-sheet__title', 'h2')
            with box('rz-iv-past-scroll'):
                self.past_list()
            with box('rz-sheet__actions'):
                button('Done', self.past_dialog.close)
        with ui.dialog() as self.confirm_dialog, box('rz-sheet rz-sheet--small'):
            text('Start a new interview?', 'rz-sheet__title', 'h2')
            text('Your current interview ends here, and its report is saved in Past Reports.', 'rz-note', 'p')
            with box('rz-sheet__actions').style('justify-content: center'):
                button('Cancel', self.confirm_dialog.close, variant='secondary')
                button('Start New', self._confirmed_start).mark('confirm-start')


class ReportPage:
    """The report card for one interview."""

    def __init__(self, shell: AppShell, report: service.Report) -> None:
        self.shell = shell
        self.user_id = shell.user_id
        self.report = report
        first = next((i for i in report.items if i.status == 'answered'), None)
        self.open = first.position if first else None

    def build(self) -> None:
        report = self.report
        ui.page_title('Interview report · Rukh')
        with box('rz-page'):
            with box('rz-head rz-in', 'header'):
                with box('rz-head__text'):
                    link('Interview Room', '/interview', 'rz-link rz-iv-crumb')
                    text('Interview Report', 'rz-title', 'h1')
                    text(report.subtitle, 'rz-subtitle', 'p')
                with box('rz-row rz-gap-8 rz-row--wrap'):
                    button('Download PDF', self.download, variant='secondary', icon_name='download').mark(
                        'download-report')
                    self.again_btn = button('Practise Again', self.again)
                    self.again_btn.mark('practise-again')
            if report.ended and report.answered < report.count:
                with box('rz-infobox rz-in'):
                    icon('info', 16, 2)
                    text(f'You answered {report.answered} of {report.count} questions. Scores use only the answered '
                         'ones.', 'rz-note', 'p')
            if not report.ended:
                with box('rz-infobox rz-in'):
                    icon('info', 16, 2)
                    with box('rz-col rz-gap-4'):
                        text('This interview is still open, so the report shows the answers so far.', 'rz-note', 'p')
                        link('Continue the interview', '/interview', 'rz-link rz-iv-small')
            self._overall()
            with box('rz-iv-report-grid rz-in rz-d2'):
                with card('rz-iv-questions', label=None).props('aria-labelledby=rz-iv-q-title'):
                    with box('rz-sec-head rz-iv-questions__head'):
                        text('Question by question', 'rz-h2', 'h2').props('id=rz-iv-q-title')
                        text('Select a question to see feedback', 'rz-caption')
                    self.questions()
                with box('rz-col rz-gap-16'):
                    self._side()

    def _overall(self) -> None:
        report = self.report
        with box('rz-card rz-iv-overall rz-in rz-d1', 'section').props('aria-label="Overall result"'):
            with box('rz-iv-overall__lead'):
                with box('rz-iv-ring'):
                    ring((report.overall or 0) * 20, 96, 10)
                    with box('rz-iv-ring__label'):
                        if report.overall is not None:
                            text(f'{report.overall:.1f}', 'rz-num rz-iv-ring__value')
                            text('of 5', 'rz-caption')
                        else:
                            text('Not scored', 'rz-caption')
                with box('rz-col rz-gap-4'):
                    text(report.label, 'rz-h3', 'h2').mark('report-label')
                    text(report.change_note, 'rz-note', 'p')
            with box('rz-iv-rubric', 'ul').props('aria-label="Scores by criterion"'):
                for key in service.CRITERIA:
                    value = report.rubric.get(key)
                    with box('rz-iv-rubric__row', 'li'):
                        text(service.LABELS[key], 'rz-iv-rubric__name')
                        track((value or 0) * 20, bar_fill(value or 0), 'rz-track--thick',
                              label=f'{service.LABELS[key]}: {value:.1f} out of 5' if value is not None else
                              f'{service.LABELS[key]}: not scored')
                        text(f'{value:.1f}' if value is not None else 'Not scored',
                             'rz-num rz-strong rz-iv-rubric__value')
            with box('rz-iv-ready'):
                text('Readiness Index', 'rz-note')
                if report.readiness is None:
                    text('Not ready yet', 'rz-h3')
                    with box('rz-note', 'p'):
                        text('Add your skills on ')
                        link('your profile', '/profile', 'rz-link rz-iv-inline')
                        text(' to see your Readiness Index.')
                    return
                with box('rz-row rz-row--baseline rz-gap-8'):
                    text(str(report.readiness), 'rz-big rz-num').mark('readiness')
                    change = report.readiness_change
                    if change:
                        cls = 'rz-pill rz-pill--green' if change > 0 else 'rz-pill rz-pill--orange'
                        text(f'{change:+d}', f'{cls} rz-num').props(
                            f'aria-label="{abs(change)} points {"up" if change > 0 else "down"} from this practice"')
                text('This practice counts towards your Readiness Index on Home.', 'rz-note', 'p')

    @ui.refreshable_method
    def questions(self) -> None:
        with box('rz-col rz-gap-2', 'ul'):
            for item in self.report.items:
                is_open = self.open == item.position
                with box('rz-iv-qwrap' + (' is-open' if is_open else ''), 'li'):
                    row = text('', 'rz-iv-q', 'button').props(
                        f'type=button aria-expanded={"true" if is_open else "false"}').mark(f'report-q-{item.position}')
                    row.on('click', lambda _, p=item.position: self._toggle(p))
                    with row:
                        text('' if item.follow_up else str(item.number), 'rz-iv-q__num rz-num')
                        text(item.text, 'rz-iv-q__text')
                        if item.follow_up:
                            text('Follow-up', 'rz-pill rz-pill--blue rz-iv-q__tag')
                        if item.overall is not None:
                            text(f'{item.overall:.1f}', f'{score_pill(item.overall)} rz-num rz-iv-score')
                        else:
                            label = {'reported': 'Reported', 'skipped': 'Skipped'}.get(item.status, 'Not answered')
                            text(label, 'rz-pill rz-iv-score rz-iv-score--word')
                    if is_open:
                        self._detail(item)

    def _detail(self, item: service.ReportItem) -> None:
        with box('rz-iv-detail rz-swap'):
            if item.answer:
                with box('rz-col rz-gap-4 rz-iv-detail__wide'):
                    text('Your answer', 'rz-caption rz-strong')
                    text(f'“{item.answer}”', 'rz-note rz-iv-answer-text', 'p')
            if item.worked:
                with box('rz-col rz-gap-4'):
                    text('What worked', 'rz-caption rz-strong rz-iv-good')
                    text(item.worked, 'rz-note', 'p')
            with box('rz-col rz-gap-4' + ('' if item.worked else ' rz-iv-detail__wide')):
                text('Try next time', 'rz-caption rz-strong rz-iv-better')
                text(item.next_time, 'rz-note', 'p')
            if item.scores:
                with box('rz-iv-mini-scores rz-iv-detail__wide', 'ul').props('aria-label="Scores for this answer"'):
                    for key in service.CRITERIA:
                        with box('rz-iv-mini', 'li'):
                            text(service.LABELS[key], 'rz-caption')
                            text(str(item.scores.get(key, 1)), 'rz-num rz-strong')

    def _toggle(self, position: int) -> None:
        self.open = None if self.open == position else position
        self.questions.refresh()

    def _side(self) -> None:
        report = self.report
        with card('rz-card--pad').props('aria-labelledby=rz-iv-strong'):
            text('Strengths', 'rz-h2', 'h2').props('id=rz-iv-strong')
            if report.strengths:
                bullets(report.strengths)
            else:
                text('Answer a few questions to see your strengths.', 'rz-note', 'p')
        with card('rz-card--pad').props('aria-labelledby=rz-iv-improve'):
            text('To improve', 'rz-h2', 'h2').props('id=rz-iv-improve')
            if report.improve:
                bullets(report.improve)
            count = len(report.practise_positions)
            if count:
                label = 'Practise this question again' if count == 1 else f'Practise these {count} questions again'
                button(label, self.again_weakest, variant='tinted', size='sm',
                       cls='rz-iv-again').mark('practise-weakest')
        with box('rz-iv-soft'):
            with box('rz-iv-soft__icon', 'span'):
                icon('info', 14, 2)
            with box('rz-col rz-gap-6'):
                text(report.scoring_note, 'rz-caption', 'p')
                text(report.source_note, 'rz-caption', 'p')

    def download(self) -> None:
        pdf = service.report_pdf(self.report)
        ui.download.content(pdf, 'Rukh_Interview_Report.pdf', 'application/pdf')
        toast('Your report is downloading as Rukh_Interview_Report.pdf')

    async def again(self) -> None:
        report = self.report
        self.again_btn.set_disabled(True)
        toast('Preparing a new interview')
        try:
            await service.start(self.user_id, report.role, report.kind, report.count, report.level)
        except Exception:  # never leave the button stuck
            self.again_btn.set_disabled(False)
            error_toast('Sorry, the interview could not start. Please try again.')
            return
        ui.navigate.to('/interview')

    def again_weakest(self) -> None:
        try:
            service.start_again(self.user_id, self.report.id, weakest=True)
        except ValueError:
            error_toast('This report is no longer available.')
            return
        ui.navigate.to('/interview')


def page(shell: AppShell, report: str = '') -> None:
    if report.isdigit():
        found = service.build_report(shell.user_id, int(report))
        if found is not None:
            ReportPage(shell, found).build()
            return
    InterviewRoom(shell).build()
