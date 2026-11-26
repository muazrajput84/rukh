"""Talk to Rukh: a floating button on every student page that opens a chat with Rukh, by voice or by typing.

The panel is built like a conversation in iOS Messages: Rukh's picture and name at the top, an animated welcome, grey
and blue bubbles, and one rounded message box with the microphone inside. Rukh chats in English: a question in another
language gets one fixed reply asking for English. Answers are read aloud with the device's own voice, always the voice
the person chose. The microphone stops by itself when the person pauses, and in hands-free mode it opens again after
each answer, so a conversation needs no tapping. Recordings are written down by Groq's Whisper model or Google Gemini
and never saved; the written text is treated exactly like a typed Ask Rukh question.

The panel also passes the browser's voice events to other parts of the page that use the microphone (Ask Rukh's
message box), which register themselves in ``AppShell.voice_targets``.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

from nicegui import ui

from rukh.db.models import User
from rukh.services import admin, auth, profiles, voice
from rukh.services import assistant as ask
from rukh.services.assistant import Reply, Turn
from rukh.ui import chat
from rukh.ui.components import Switch, alert, box, button, icon, icon_button, text

if TYPE_CHECKING:
    from rukh.ui.shell import AppShell

STATUS = {
    'listening': 'Listening… pause to send',
    'transcribing': 'Writing down what you said…',
    'speaking': 'Rukh is speaking',
}
JS_ERRORS = {
    'denied': 'Rukh needs your permission to use the microphone. Allow it in your browser’s address bar, then '
              'try again.',
    'nomic': 'No microphone was found. Connect one, or type your question below.',
    'insecure': 'Voice works only on a secure address (https) or on this computer (localhost). You can type below.',
    'unsupported': 'This browser cannot record audio. Try Chrome, Edge or Safari, or type your question below.',
    'short': 'That was too short to hear. Please try again and speak for a little longer.',
    'silent': 'Rukh did not hear anything, so the microphone is off. Tap it when you are ready to talk.',
    'failed': 'The microphone could not start. Please try again, or type your question below.',
}
NO_VOICE = 'This browser cannot read replies aloud, so they are shown as text.'
# Microphone outcomes that are not faults: shown as a calm note rather than an error.
CALM = ('short', 'silent')
# Spoken events that end speech without Rukh having finished: no new listening turn follows them.
INTERRUPTED = ('stopped', 'replaced')


def gender(user: User) -> str:
    return user.voice_gender if user.voice_gender in profiles.VOICE_GENDERS else 'female'


async def hear(user_id: int, payload: dict[str, Any]) -> voice.Transcript:
    """Check a recording sent by the browser and have it written down. The recording is dropped either way. It only
    leaves Rukh with the person's consent, and never once they chose Local only, whichever page it came from."""
    try:
        user = auth.get_user(user_id)
        gate = voice.availability(user) if user is not None else voice.Availability(False, 'Sign in to use voice.')
        if not gate.ready:
            raise voice.VoiceError(gate.reason or 'Turn on voice first, then try again.')
        mime = str(payload.get('mime', ''))
        audio = voice.decode_audio(str(payload.get('data', '')), mime)
        return await voice.transcribe(user_id, audio, mime)
    finally:
        payload.clear()


class VoicePanel:
    """The button and the panel. Built once per browser tab by the app shell, so it stays open across pages."""

    def __init__(self, shell: AppShell) -> None:
        self.shell = shell
        self.user_id = shell.user_id
        self.state = 'idle'
        self.busy = False
        self.waiting = False  # Rukh is working on an answer: a typing bubble shows in the conversation
        self.speak_replies = True
        self.hands_free = True
        self.by_voice = False  # the last question was spoken, so hands-free mode listens again after the answer
        self.consent_asked = False  # the microphone was tapped before voice was turned on: the consent card shows
        self.told: set[str] = set()  # notes about the device's voice, shown once
        self.thread_id: int | None = None
        self.turns: list[tuple[str, Reply]] = []

    # Building

    def build(self) -> None:
        with ui.element('button').classes('rz-voice-fab').props(
                'type=button aria-haspopup=dialog aria-expanded=false aria-controls=rz-voice '
                'aria-label="Talk to Rukh"') as self.fab:
            with box('rz-voice-fab__icon', 'span'):
                icon('assistant', 22, 2)
            text('Talk to Rukh', 'rz-voice-fab__label')
        self.fab.on('click', self.toggle)
        self.fab.mark('voice-open')
        with box('rz-voice', 'section').props('id=rz-voice role=dialog aria-labelledby=rz-voice-title') as self.panel:
            with box('rz-voice__head'):
                chat.avatar('md')
                with box('rz-voice__who'):
                    text('Rukh', 'rz-voice__title', 'h2').props('id=rz-voice-title')
                    with box('rz-voice__subtitle'):
                        box('rz-live-dot', 'span')
                        text('Career guide')
                self.options = icon_button('more', 'Voice options', self._toggle_menu, cls='rz-voice__hbtn')
                self.options.props('aria-haspopup=true aria-expanded=false aria-controls=rz-voice-menu')
                self.options.mark('voice-options')
                icon_button('compose', 'New conversation', self._new, cls='rz-voice__hbtn').mark('voice-new')
                icon_button('close', 'Close', self.close, cls='rz-voice__hbtn rz-voice__close').mark('voice-close')
            with box('rz-voice__menu').props('id=rz-voice-menu role=group aria-label="Voice options"') as self.menu:
                with box('rz-voice__option'):
                    with box('rz-col rz-gap-2 rz-grow'):
                        text('Read replies aloud', 'rz-voice__option-label').props('id=rz-voice-speak')
                        text('In the voice you chose in Settings', 'rz-caption')
                    self.speaker = Switch(self.speak_replies, self._set_speak, labelledby='rz-voice-speak')
                    self.speaker.element.classes('rz-switch--sm').mark('voice-speak')
                with box('rz-voice__option').props('title="Rukh listens again after each answer"'):
                    with box('rz-col rz-gap-2 rz-grow'):
                        text('Hands-free', 'rz-voice__option-label').props('id=rz-voice-hands')
                        text('Rukh listens again after each answer', 'rz-caption').props('id=rz-voice-hands-tip')
                    self.hands = Switch(self.hands_free, self._set_hands_free, labelledby='rz-voice-hands')
                    self.hands.element.classes('rz-switch--sm').props('aria-describedby=rz-voice-hands-tip')
                    self.hands.element.mark('voice-hands')
            self.menu.set_visibility(False)
            with box('rz-voice__body').props('aria-live=polite') as self.body:
                self.thread = box('rz-voice__thread')
                self.consent = box('rz-voice__extra')  # the voice consent card, once the microphone is tapped
            with box('rz-voice__foot'):
                self.tips = box('rz-col rz-gap-6')  # notes about this device's voice, kept while the tab is open
                self.notice = box('rz-col rz-gap-6')
                self.composer = chat.Composer(self.panel.id, self._send_typed, self._mic if voice.services() else None,
                                              mark='voice')
                self.input = self.composer.input
        # The recorder and the device voice report back through page-wide events, once per tab. Each event names the
        # part of the page it belongs to: this panel, or a page that registered in shell.voice_targets.
        ui.on('rukh_audio', self._on_audio)
        ui.on('rukh_voice_error', self._on_js_error)
        ui.on('rukh_voice_state', self._on_js_state)
        ui.on('rukh_voice_spoken', self._on_spoken)
        self.panel.set_visibility(False)
        self._refresh_availability()
        self._redraw()

    def _run(self, code: str) -> None:
        """Run a snippet in this tab's browser, also from inside a long-running event handler."""
        self.panel.client.run_javascript(code)

    def set_visible(self, visible: bool) -> None:
        """The button shows on student pages. Administrators' pages have no voice chat, and Ask Rukh has its own
        microphone."""
        self.fab.set_visibility(visible)
        if not visible:
            self.close()

    # Routing

    def _target(self, payload: dict[str, Any]) -> Any:
        """Who an event from the browser is for: this panel (None), another registered part of the page, or nobody
        (False) when that part has since been removed."""
        target = payload.get('target')
        if target in (None, self.panel.id):
            return None
        found = self.shell.voice_targets.get(target)
        if found is None or found.element.is_deleted:
            self.shell.voice_targets.pop(target, None)
            return False
        return found

    # Opening and closing

    def toggle(self) -> None:
        if self.panel.visible:
            self.close()
        else:
            self.open()

    def open(self) -> None:
        self._refresh_availability()
        self.panel.set_visibility(True)
        self.fab.classes(add='is-open').props('aria-expanded=true')
        self._run('setTimeout(() => document.querySelector("#rz-voice .rz-composer__field input")?.focus(), 80)')
        if self.turns:
            self._scroll()

    def close(self) -> None:
        if not self.panel.visible:
            return
        self.by_voice = False
        self._show_menu(False)
        self._run('window.rukhVoice && (rukhVoice.cancel(), rukhVoice.stopSpeaking())')
        if self.state in ('listening', 'speaking'):
            self._set_state('idle')
        self.panel.set_visibility(False)
        self.fab.classes(remove='is-open').props('aria-expanded=false')

    def _new(self) -> None:
        self._run('window.rukhVoice && (rukhVoice.cancel(), rukhVoice.stopSpeaking())')
        self.turns = []
        self.thread_id = None
        self.by_voice = False
        self.notice.clear()
        self._show_menu(False)
        if self.state in ('listening', 'speaking'):
            self._set_state('idle')
        self._redraw()

    # Options

    def _toggle_menu(self) -> None:
        self._show_menu(not self.menu.visible)

    def _show_menu(self, value: bool) -> None:
        self.menu.set_visibility(value)
        self.options.props(f'aria-expanded={"true" if value else "false"}')
        if value:
            self.options.classes(add='is-pressed')
        else:
            self.options.classes(remove='is-pressed')

    def _set_speak(self, value: bool) -> None:
        self.speak_replies = value
        if not value:
            self._run('window.rukhVoice && rukhVoice.stopSpeaking()')
            if self.state == 'speaking':
                self._set_state('idle')

    def _set_hands_free(self, value: bool) -> None:
        self.hands_free = value

    # Availability and consent

    def refresh(self) -> None:
        """Settings changed (voice, Rukh's voice or Local only): show the right controls next time."""
        self.consent_asked = False
        self._refresh_availability()

    def _availability(self) -> voice.Availability:
        return voice.availability(self.shell.user)

    def _refresh_availability(self) -> None:
        available = self._availability()
        self.notice.clear()
        with self.notice:
            if available.reason and self.composer.mic is not None:
                with box('rz-voice__note'):
                    icon('info', 14, 2.2)
                    text(available.reason)
        if not available.ready and not available.needs_consent and self.state in ('idle', 'off'):
            self._set_state('off')
        elif (available.ready or available.needs_consent) and self.state == 'off':
            self._set_state('idle')
        self._show_consent(self.consent_asked and available.needs_consent)

    def _show_consent(self, value: bool) -> None:
        """The card that asks before any recording leaves Rukh, at the end of the conversation."""
        self.consent.clear()
        if not value:
            return
        with self.consent, box('rz-voice__consent').mark('voice-consent'):
            with box('rz-row rz-gap-10'):
                with box('rz-voice__consent-icon', 'span'):
                    icon('mic', 16, 2.2)
                text('Before you talk to Rukh', 'rz-strong', 'h3')
            text(voice.consent_text(), 'rz-note', 'p')
            text('You can turn voice off at any time in Settings, Privacy and AI.', 'rz-caption', 'p')
            with box('rz-row rz-row--wrap rz-gap-8'):
                button('Turn On Voice', self._agree, icon_name='mic', size='sm').mark('voice-agree')
                button('Type Instead', self._decline, variant='secondary', size='sm')

    def _agree(self) -> None:
        profiles.update_ai(self.user_id, voice=True)
        admin.record('voice.enabled')
        self.consent_asked = False
        self._set_state('idle')
        self._refresh_availability()
        self._listen()

    def _decline(self) -> None:
        self.consent_asked = False
        self.notice.clear()
        self._show_consent(False)

    # Conversation

    def _redraw(self) -> None:
        self.thread.clear()
        with self.thread:
            self._conversation()

    def _conversation(self) -> None:
        """The welcome before the first question, then the conversation."""
        available = self._availability()
        if not self.turns:
            user = self.shell.user
            chat.welcome(chat.first_name(user.name, user.is_guest), self._ask_typed,
                         voice=self.composer.mic is not None and (available.ready or available.needs_consent),
                         mark='voice-welcome')
        for role, reply in self.turns:
            self._bubble(role, reply)
        if self.waiting:
            chat.typing_message()
        if self.turns:
            self._scroll()

    def _bubble(self, role: str, reply: Reply) -> None:
        if role == 'user':
            chat.user_message(reply.text)
            return
        meta = chat.bot_message(reply.text, reply.action, mark='voice-answer')
        with meta:
            for number, source in enumerate(reply.sources, start=1):
                label = source.label.removeprefix('Career: ')
                if source.link:
                    with ui.link(target=source.link).classes('rz-source rz-plain'):
                        text(str(number), 'rz-source__n')
                        text(label)
                else:
                    with box('rz-source', 'span'):
                        text(str(number), 'rz-source__n')
                        text(label)
            icon_button('speaker', 'Read this answer aloud', lambda _, r=reply: self._speak(r.text),
                        cls='rz-icon-btn--sm')

    def _scroll(self) -> None:
        self._run('setTimeout(() => { const b = document.querySelector("#rz-voice .rz-voice__body"); '
                  'if (b) b.scrollTo({top: b.scrollHeight, behavior: "smooth"}); }, 40)')

    # States

    def _set_state(self, state: str) -> None:
        self.state = state
        for name in ('idle', 'off', *chat.VOICE_STATES):
            self.panel.classes(remove=f'is-{name}')
        self.panel.classes(add=f'is-{state}')
        self.composer.set_state(state, STATUS.get(state, ''))

    def _say(self, message: str, kind: str = 'error') -> None:
        """A short message in the panel, such as a microphone problem."""
        self.notice.clear()
        with self.notice:
            alert(message, kind)

    def _note(self, key: str, message: str) -> None:
        """A note about this device's voice, shown once and kept in view."""
        if key in self.told:
            return
        self.told.add(key)
        with self.tips, box('rz-voice__note').mark('voice-tip'):
            icon('info', 14, 2.2)
            text(message)

    # Microphone

    def _mic(self) -> None:
        if self.state == 'listening':
            self._run('window.rukhVoice && rukhVoice.stop()')
            self._set_state('transcribing')
            return
        if self.state == 'speaking':
            self.by_voice = False  # stopping Rukh mid-answer also pauses hands-free listening
            self._run('window.rukhVoice && rukhVoice.stopSpeaking()')
            self._set_state('idle')
            return
        if self.state != 'idle' or self.busy:
            return
        self._listen()

    def _listen(self) -> None:
        available = self._availability()
        if not available.ready:
            if available.needs_consent:
                self.consent_asked = True
                self._show_consent(True)
                self._scroll()
                self._run('setTimeout(() => document.querySelector("#rz-voice .rz-voice__consent button")?.focus(), '
                          '120)')
            else:
                self._refresh_availability()
            return
        self._refresh_availability()
        self._set_state('listening')
        self._run(f'window.rukhVoice && rukhVoice.start({self.panel.id}, true)')

    async def _on_js_state(self, e: Any) -> None:
        payload = _payload(e)
        target = self._target(payload)
        if target is False:
            return
        if target is not None:
            target.voice_state(str(payload.get('state', '')))
            return
        state = payload.get('state')
        if state == 'listening' and self.state != 'listening':
            self._set_state('listening')
        elif state == 'hearing' and self.state == 'listening':
            self.panel.classes(add='is-hearing')
            self.composer.hearing()
        elif state == 'sending' and self.state == 'listening':
            self._set_state('transcribing')
        elif state == 'cancelled' and self.state in ('listening', 'transcribing') and not self.busy:
            self._set_state('idle')

    async def _on_js_error(self, e: Any) -> None:
        payload = _payload(e)
        target = self._target(payload)
        if target is False:
            return
        kind = str(payload.get('kind', 'failed'))
        if target is not None:
            target.voice_error(kind)
            return
        self.by_voice = False
        self._set_state('idle')
        self._say(JS_ERRORS.get(kind, JS_ERRORS['failed']), 'info' if kind in CALM else 'error')

    async def _on_audio(self, e: Any) -> None:
        payload = _payload(e)
        target = self._target(payload)
        if target is False:
            payload.clear()
            return
        if target is not None:
            await target.voice_audio(payload)
            return
        if self.busy:
            payload.clear()
            return
        self.busy = True
        self._set_state('transcribing')
        try:
            if not self._availability().ready:
                payload.clear()
                self._set_state('idle')
                self._refresh_availability()
                return
            try:
                heard = await hear(self.user_id, payload)
            except voice.VoiceError as error:
                self.by_voice = False
                self._set_state('idle')
                self._say(str(error))
                return
            admin.record('voice.question')
            self.by_voice = True
            await self._ask(heard.text, speak=self.speak_replies, english=heard.english)
        finally:
            self.busy = False

    # Asking

    async def _send_typed(self) -> None:
        value = (self.input.value or '').strip()
        if value:
            self.input.value = ''
            await self._ask_typed(value)

    async def _ask_typed(self, value: str) -> None:
        if self.busy:
            return
        self.busy = True
        self.by_voice = False
        if self.state == 'listening':
            self._run('window.rukhVoice && rukhVoice.cancel()')
        try:
            await self._ask(value, speak=False)
        finally:
            self.busy = False

    async def _ask(self, question: str, *, speak: bool, english: bool | None = None) -> None:
        if self.state == 'speaking':
            self._run('window.rukhVoice && rukhVoice.stopSpeaking()')
        self.notice.clear()
        self._show_menu(False)
        self.turns.append(('user', Reply(question, [], '')))
        self.waiting = True
        self._set_state('thinking')
        self._redraw()
        history = [Turn(role, reply.text) for role, reply in self.turns[:-1]]
        reply = await chat.ask(self.user_id, question, history, english=english)
        if self.shell.user.chat_history:
            self.thread_id = ask.save_exchange(self.user_id, self.thread_id, question, reply)
        self.turns.append(('assistant', reply))
        self.waiting = False
        self._redraw()
        if speak and self.speak_replies and self.panel.visible:
            self._speak(reply.text)
            return
        self._set_state(self._rest_state())
        self._continue()

    def _rest_state(self) -> str:
        available = self._availability()
        return 'idle' if available.ready or available.needs_consent else 'off'

    def _continue(self) -> None:
        """In hands-free mode, after an answer to a spoken question, listen for the next one."""
        if self.hands_free and self.by_voice and self.panel.visible and self.state == 'idle' and not self.busy:
            ui.timer(0.5, self._listen_again, once=True)

    def _listen_again(self) -> None:
        if self.hands_free and self.by_voice and self.panel.visible and self.state == 'idle' and not self.busy:
            self._listen()

    # Speaking

    def _speak(self, value: str) -> None:
        words = voice.spoken(value)
        if not words:
            return
        self._set_state('speaking')
        self._run(f'window.rukhVoice && rukhVoice.speak({_js(words)}, {self.panel.id}, '
                  f'{_js(gender(self.shell.user))})')

    async def _on_spoken(self, e: Any) -> None:
        args = _payload(e)
        target = self._target(args)
        if target is False:
            return
        if target is not None:
            target.voice_spoken(args)
            return
        reason = str(args.get('reason', ''))
        was_speaking = self.state == 'speaking'
        if was_speaking:
            self._set_state(self._rest_state())
        if not args.get('ok') and reason == 'no-voice':
            self._note(reason, NO_VOICE)
        if was_speaking and reason not in INTERRUPTED:
            self._continue()


def _payload(e: Any) -> dict[str, Any]:
    """The object the browser sent with an event."""
    args = getattr(e, 'args', None)
    if isinstance(args, list) and args:
        args = args[0]
    return args if isinstance(args, dict) else {}


def _js(value: str) -> str:
    """A JavaScript string literal that is safe inside a script, whatever the text holds."""
    return json.dumps(value).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
