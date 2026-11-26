"""Ask Rukh: questions answered from Rukh's own data, with numbered sources, in a conversation styled like iOS
Messages. Rukh answers in English."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from nicegui import ui

from rukh.domain.text import clean_label, preview
from rukh.services import admin, knowledge, profiles, voice
from rukh.services import assistant as service
from rukh.services.assistant import Reply, Turn
from rukh.ui import chat, session
from rukh.ui import voice as talk
from rukh.ui.components import (
    Switch,
    area,
    box,
    button,
    direction,
    error_toast,
    icon_button,
    text,
    toast,
    when_label,
)
from rukh.ui.safety import attr

if TYPE_CHECKING:
    from rukh.ui.shell import AppShell

# What the voice bar in the message box says while the microphone is in use.
VOICE_STATUS = {'listening': 'Listening… pause to send', 'transcribing': 'Writing down what you said…',
                'speaking': 'Rukh is speaking'}


class AssistantPage:
    def __init__(self, shell: AppShell, q: str = '', thread: str = '') -> None:
        self.shell = shell
        self.user_id = shell.user_id
        self.busy = False
        self.thread_id: int | None = None
        self.history: list[tuple[str, Reply]] = []
        # A question from inside Rukh is sent straight away. A question in the address (?q=) only fills the box,
        # so a link from elsewhere cannot send a question in someone's name.
        self.pending_question = clean_label(session.take_pending_question(), service.MAX_QUESTION)
        self.prefill = clean_label(q, service.MAX_QUESTION)
        threads = service.list_threads(self.user_id)
        if thread.isdigit() and any(t.id == int(thread) for t in threads):
            self._load(int(thread))
        self.report_target: Reply | None = None
        # Voice: a microphone in the message box when a speech service is set up, and answers read aloud.
        self.mic_state = 'idle'

    def _load(self, thread_id: int) -> None:
        self.thread_id = thread_id
        self.history = service.messages(self.user_id, thread_id)

    def build(self) -> None:
        ui.page_title('Ask Rukh · Rukh')
        with box('rz-chat'):
            with box('rz-chat__side', 'aside').props('aria-label="Your chats"'):
                self._side()
            with box('rz-chat__main', 'section').props('aria-label=Conversation'):
                text('Ask Rukh', 'rz-sr', 'h1')  # the page heading, also on phones where the chat list is hidden
                with box('rz-chat__bar'):
                    self.bar()
                self.log = box('rz-chat__log').props('aria-live=polite')
                with self.log:
                    self.conversation()
                with box('rz-chat__compose'):
                    self.suggestions()
                    self.composer = chat.Composer(self.log.id, lambda: self.send(),
                                                  self._mic_click if voice.services() else None, mark='ask',
                                                  max_length=service.MAX_QUESTION)
                    self.input = self.composer.input
                    text('Rukh answers in English and can make mistakes. Check important details with the official '
                         'source.', 'rz-caption rz-chat__note', 'p')
        self._dialogs()
        # The Talk to Rukh panel passes this page the browser's voice events for its message box.
        self.element = self.log
        self.shell.voice_targets[self.log.id] = self
        if self.pending_question:
            question = self.pending_question
            self.pending_question = ''
            ui.timer(0.2, lambda: self.send(question), once=True)
        else:
            if self.prefill:
                self.input.value = self.prefill
            if self.history:
                self._scroll(smooth=False)

    # Threads

    def _side(self) -> None:
        with box('rz-chat__side-head'):
            text('Chats', 'rz-chat__side-title', 'h2')
            icon_button('compose', 'New chat', self.new_chat).mark('new-chat')
        with box('rz-chat__threads'):
            self.threads()
        with box('rz-chat__foot'):
            self.side_note()

    @ui.refreshable_method
    def threads(self) -> None:
        items = service.list_threads(self.user_id)
        if not items:
            text('Your chats appear here.', 'rz-note', 'p').style('padding: 8px 12px')
            return
        with box('rz-col rz-gap-2', 'ul'):
            for item in items:
                on = item.id == self.thread_id
                with box('', 'li'):
                    row = text('', 'rz-thread', 'button').props(
                        f'type=button aria-current={"true" if on else "false"}')
                    row.on('click', lambda _, t=item.id: self.open_thread(t))
                    with row:
                        chat.avatar('sm')
                        with box('rz-thread__text', 'span'):
                            with box('rz-thread__top', 'span'):
                                text(item.title, 'rz-thread__title')
                                text(when_label(item.updated_at), 'rz-thread__when')
                            text(_preview(item.preview), 'rz-thread__preview')

    @ui.refreshable_method
    def side_note(self) -> None:
        user = self.shell.user
        if user.chat_history:
            text('Chats are kept for 30 days. You can delete them in Settings.', 'rz-caption', 'p')
        else:
            text('Chat history is off, so new chats are not saved. Turn it on in Settings.', 'rz-caption', 'p')

    def open_thread(self, thread_id: int) -> None:
        if self.busy:
            return
        self._load(thread_id)
        ui.navigate.history.replace(f'/assistant?thread={thread_id}')
        self.history_dialog.close()
        self._refresh_all()
        self._scroll(smooth=False)

    def new_chat(self) -> None:
        if self.busy:
            return
        self.thread_id = None
        self.history = []
        ui.navigate.history.replace('/assistant')
        self._refresh_all()
        self.input.run_method('focus')

    def _refresh_all(self) -> None:
        self.threads.refresh()
        self.bar.refresh()
        self.conversation.refresh()
        self.suggestions.refresh()

    # Top bar

    @ui.refreshable_method
    def bar(self) -> None:
        user = self.shell.user
        status, tone = service.status_line(user)
        first = next((reply.text for role, reply in self.history if role == 'user'), '')
        chat.avatar('md')
        with box('rz-col rz-gap-2 rz-grow').style('min-width: 0'):
            text(first or 'Rukh', 'rz-chat__title', 'h2').props(f'dir={direction(first or "Rukh")}')
            with box('rz-row rz-gap-6 rz-caption rz-chat__status'):
                box(f'rz-status rz-status--{tone}', 'span')
                text(status)
        icon_button('feedback', 'Show your chats', lambda: self.history_dialog.open(), cls='rz-chat__history-btn')
        if self.thread_id is not None:
            icon_button('trash', 'Delete this chat', self._delete_thread)
        text('Local Only', 'rz-note').props('id=rz-local').style('white-space: nowrap')
        Switch(user.ai_local_only, self._set_local, labelledby='rz-local')

    def _set_local(self, value: bool) -> None:
        profiles.update_ai(self.user_id, local_only=value)
        toast('Only local answers from now on' if value else 'Cloud models allowed, with personal details removed')
        self.bar.refresh()

    def _delete_thread(self) -> None:
        if self.thread_id is None:
            return
        service.delete_thread(self.user_id, self.thread_id)
        toast('Chat deleted')
        self.new_chat()

    # Conversation

    @ui.refreshable_method
    def conversation(self) -> None:
        self.inner = box('rz-chat__inner')
        with self.inner:
            if not self.history:
                user = self.shell.user
                chat.welcome(chat.first_name(user.name, user.is_guest), self.send,
                             voice=bool(voice.services()) and not user.ai_local_only, mark='chat-welcome')
            for role, reply in self.history:
                self._message(role, reply)

    def _message(self, role: str, reply: Reply) -> None:
        if role == 'user':
            chat.user_message(reply.text)
            return
        meta = chat.bot_message(reply.text, reply.action, mark='bot-answer')
        self._meta(meta, reply)

    def _meta(self, container: ui.element, reply: Reply) -> None:
        container.clear()
        with container:
            for number, source in enumerate(reply.sources, start=1):
                label = source.label.removeprefix('Career: ')
                if source.link:
                    with ui.link(target=source.link).classes('rz-source rz-plain'):
                        text(str(number), 'rz-source__n')
                        text(label)
                else:
                    chip = text('', 'rz-source', 'button').props(
                        f'type=button aria-label="Source {attr(number)}: {attr(label)}"')
                    chip.on('click', lambda _, s=source: self._show_source(s.id))
                    with chip:
                        text(str(number), 'rz-source__n')
                        text(label)
            icon_button('copy', 'Copy answer', lambda _, r=reply: self._copy(r), cls='rz-icon-btn--sm')
            icon_button('speaker', 'Read aloud', lambda _, r=reply: self._read(r),
                        cls='rz-icon-btn--sm').mark('ask-read')
            if reply.id is not None:
                for value, label in (('up', 'Helpful'), ('down', 'Not helpful')):
                    pressed = reply.vote == value
                    btn = icon_button('thumb', label, lambda _, v=value, r=reply, c=container: self._vote(r, v, c),
                                      cls='rz-icon-btn--sm' + (' is-pressed' if pressed else ''))
                    btn.props(f'aria-pressed={"true" if pressed else "false"}')
                    if value == 'down':
                        btn.classes('rz-flip')
                icon_button('flag', 'Report a problem with this answer', lambda _, r=reply: self._open_report(r),
                            cls='rz-icon-btn--sm')
            if reply.provider and reply.provider != 'builtin':
                text(f'Written by {reply.provider.capitalize()}', 'rz-caption rz-msg__by')

    def _copy(self, reply: Reply) -> None:
        ui.clipboard.write(chat.CITATION.sub('', reply.text).replace('  ', ' '))
        toast('Answer copied')

    def _vote(self, reply: Reply, value: str, container: ui.element) -> None:
        if reply.id is None:
            return
        reply.vote = None if reply.vote == value else value
        service.vote(self.user_id, reply.id, reply.vote)
        if reply.vote:
            toast('Thanks for your feedback')
        self._meta(container, reply)

    def _show_source(self, doc_id: str) -> None:
        doc = knowledge.article(doc_id)
        if doc is None:
            return
        self.source_title.set_text(doc.label)
        self.source_body.set_text(doc.text)
        self.source_dialog.open()

    # Sending

    @ui.refreshable_method
    def suggestions(self) -> None:
        if not self.history:
            return
        with box('rz-prompts rz-prompts--row'):
            for question in service.SUGGESTIONS[:3]:
                chip = text(question, 'rz-prompt', 'button').props('type=button')
                chip.on('click', lambda _, q=question: self.send(q))

    async def send(self, question: str | None = None, *, english: bool | None = None, spoken: bool = False) -> None:
        """Ask a question. ``spoken`` questions came through the microphone: their answer is read aloud."""
        value = clean_label(question if question is not None else (self.input.value or ''), service.MAX_QUESTION)
        if not value or self.busy:
            return
        self.busy = True
        # The button that started this may be removed below (the welcome prompts), so all later calls run inside
        # the conversation area, which stays on the page.
        with self.log:
            try:
                await self._exchange(value, english, spoken)
            finally:
                self.busy = False
                self.composer.send.props(remove='disabled')

    async def _exchange(self, value: str, english: bool | None, spoken: bool) -> None:
        self.input.value = ''
        self.composer.send.props('disabled')
        if not self.history:
            self.inner.clear()
        user_reply = Reply(value, [], '')
        with self.inner:
            chat.user_message(value)
            typing = chat.typing_message()
        self._scroll()
        turns = [Turn(role, reply.text) for role, reply in self.history]
        reply = await chat.ask(self.user_id, value, turns, english=english)
        user = self.shell.user
        if user.chat_history:
            self.thread_id = service.save_exchange(self.user_id, self.thread_id, value, reply)
            ui.navigate.history.replace(f'/assistant?thread={self.thread_id}')
        self.history += [('user', user_reply), ('assistant', reply)]
        typing.delete()
        with self.inner:
            self._message('assistant', reply)
        self.threads.refresh()
        self.bar.refresh()
        self.suggestions.refresh()
        self._scroll()
        if spoken:
            self._speak(reply.text)

    # Voice

    def _run(self, code: str) -> None:
        self.log.client.run_javascript(code)

    def _set_voice(self, state: str) -> None:
        """Show the microphone's state in the message box: listening, writing down, reading aloud, or idle."""
        self.mic_state = state
        self.composer.set_state(state, VOICE_STATUS.get(state, ''))

    def _mic_click(self) -> None:
        if self.mic_state == 'listening':
            self._run('window.rukhVoice && rukhVoice.stop()')
            self._set_voice('transcribing')
            return
        if self.mic_state == 'speaking':
            self._run('window.rukhVoice && rukhVoice.stopSpeaking()')
            self._set_voice('idle')
            return
        if self.mic_state != 'idle' or self.busy:
            return
        available = voice.availability(self.shell.user)
        if available.needs_consent:
            self.voice_dialog.open()
            return
        if not available.ready:
            error_toast(available.reason)
            return
        self._listen()

    def _listen(self) -> None:
        self._set_voice('listening')
        self._run(f'window.rukhVoice && rukhVoice.start({self.log.id}, true)')

    def _agree_voice(self) -> None:
        profiles.update_ai(self.user_id, voice=True)
        admin.record('voice.enabled')
        self.voice_dialog.close()
        if hasattr(self.shell, 'voice'):
            self.shell.voice.refresh()
        self._listen()

    def _speak(self, value: str) -> None:
        words = voice.spoken(value)
        if not words:
            return
        self._set_voice('speaking')
        self._run(f'window.rukhVoice && rukhVoice.speak({talk._js(words)}, {self.log.id}, '
                  f'{talk._js(talk.gender(self.shell.user))})')

    def _read(self, reply: Reply) -> None:
        if self.mic_state == 'speaking':
            self._run('window.rukhVoice && rukhVoice.stopSpeaking()')
            self._set_voice('idle')
            return
        if self.mic_state != 'idle':
            return
        self._speak(reply.text)

    # Events passed on by the Talk to Rukh panel.

    def voice_state(self, state: str) -> None:
        if state == 'hearing' and self.mic_state == 'listening':
            self.composer.hearing()
        elif state == 'sending' and self.mic_state == 'listening':
            self._set_voice('transcribing')
        elif state == 'cancelled' and self.mic_state in ('listening', 'transcribing'):
            self._set_voice('idle')

    def voice_error(self, kind: str) -> None:
        self._set_voice('idle')
        message = talk.JS_ERRORS.get(kind, talk.JS_ERRORS['failed'])
        if kind in talk.CALM:
            toast(message)
        else:
            error_toast(message)

    async def voice_audio(self, payload: dict[str, Any]) -> None:
        if self.busy:
            payload.clear()
            return
        self._set_voice('transcribing')
        try:
            heard = await talk.hear(self.user_id, payload)
        except voice.VoiceError as error:
            self._set_voice('idle')
            error_toast(str(error))
            return
        self._set_voice('idle')
        admin.record('voice.question')
        await self.send(heard.text, english=heard.english, spoken=True)

    def voice_spoken(self, args: dict[str, Any]) -> None:
        if self.mic_state == 'speaking':
            self._set_voice('idle')
        if not args.get('ok') and args.get('reason') == 'no-voice':
            toast(talk.NO_VOICE)

    def _scroll(self, smooth: bool = True) -> None:
        behaviour = 'smooth' if smooth else 'auto'
        # Uses the page's client directly: the element that triggered this may already have been replaced.
        self.log.client.run_javascript(f'setTimeout(() => {{ const el = getHtmlElement({self.log.id}); '
                                       f'if (el) el.scrollTo({{top: el.scrollHeight, behavior: "{behaviour}"}}); '
                                       '}, 30)')

    # Dialogs

    def _dialogs(self) -> None:
        with ui.dialog() as self.voice_dialog, box('rz-sheet').mark('ask-voice-consent'):
            text('Ask with Your Voice', 'rz-sheet__title', 'h2')
            text(voice.consent_text(), 'rz-note', 'p')
            text('You can turn voice off at any time in Settings, Privacy and AI.', 'rz-caption', 'p')
            with box('rz-sheet__actions'):
                button('Not Now', self.voice_dialog.close, variant='secondary')
                button('Turn On Voice', self._agree_voice, icon_name='mic').mark('ask-voice-agree')
        with ui.dialog() as self.report_dialog, box('rz-sheet'):
            text('Report a Problem', 'rz-sheet__title', 'h2')
            text('Tell us what was wrong with this answer. The Rukh team reviews every report. Your name is not '
                 'shown with it.', 'rz-note', 'p')
            self.report_text = area(placeholder='Type what was wrong').props(
                'maxlength=500').mark('report-text')
            with box('rz-sheet__actions'):
                button('Cancel', self.report_dialog.close, variant='secondary')
                button('Send Report', self._send_report).mark('report-send')
        with ui.dialog() as self.source_dialog, box('rz-sheet'):
            self.source_title = text('', 'rz-sheet__title', 'h2')
            self.source_body = text('', 'rz-note', 'p').style('font-size: 14px; line-height: 1.55')
            text('From Rukh’s help articles, written by the Rukh team.', 'rz-caption', 'p')
            with box('rz-sheet__actions'):
                button('Done', self.source_dialog.close)
        with ui.dialog() as self.history_dialog, box('rz-sheet'):
            text('Your Chats', 'rz-sheet__title', 'h2')
            with box('rz-chat__threads').style('max-height: 60vh'):
                self.threads()
            with box('rz-sheet__actions'):
                button('New Chat', self._new_from_dialog, variant='secondary')
                button('Done', self.history_dialog.close)

    def _new_from_dialog(self) -> None:
        self.history_dialog.close()
        self.new_chat()

    def _open_report(self, reply: Reply) -> None:
        self.report_target = reply
        self.report_text.value = ''
        self.report_dialog.open()

    def _send_report(self) -> None:
        reply = self.report_target
        if reply is not None and reply.id is not None:
            service.report(self.user_id, reply.id, self.report_text.value or '')
        self.report_dialog.close()
        toast('Thanks. The Rukh team will review this answer.')


def _preview(value: str) -> str:
    """The start of a chat's last answer for the chat list, without source numbers."""
    return preview(chat.CITATION.sub('', value).replace(' .', '.'), 80) or 'No answer yet'


def page(shell: AppShell, q: str = '', thread: str = '') -> None:
    AssistantPage(shell, q, thread).build()
