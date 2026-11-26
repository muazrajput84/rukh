"""Rukh's chat, in the style of iOS Messages: the animated welcome, message bubbles and the message composer.

Shared by Ask Rukh and the Talk to Rukh panel, so both look and behave the same. Answers are plain text: paragraphs,
bullet lists and numbered source markers, never HTML from a model.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from typing import Any

from nicegui import ui

from rukh.services import assistant
from rukh.services.assistant import SUGGESTIONS, Reply, Turn
from rukh.ui import icons
from rukh.ui.components import Handler, box, direction, field, icon, text
from rukh.ui.safety import attr

log = logging.getLogger('rukh.chat')

CITATION = re.compile(r'\[(\d+)\]')
LIST_ITEM = re.compile(r'^\s*(?:[-*•]|\d+[.)])\s+')
# Each suggestion gets its own colour, so the welcome reads at a glance.
SUGGESTION_LOOKS = (('resources', 'blue'), ('target', 'indigo'), ('applications', 'sky'), ('interview', 'cyan'))
VOICE_STATES = ('listening', 'transcribing', 'thinking', 'speaking')
MIC_LABEL = {'idle': 'Talk to Rukh', 'listening': 'Stop and send', 'transcribing': 'Please wait',
             'thinking': 'Please wait', 'speaking': 'Stop reading aloud', 'off': 'Voice is off'}
PLACEHOLDER = 'Message Rukh'
SORRY = 'Sorry, something went wrong while answering. Please try again.'


async def ask(user_id: int, question: str, history: list[Turn], *, english: bool | None = None) -> Reply:
    """Ask Rukh a question. Whatever goes wrong, the chat gets a short apology instead of freezing, and the cause is
    written to the log."""
    try:
        return await assistant.answer(user_id, question, history, english=english)
    except Exception:
        log.exception('Ask Rukh could not answer a question')
        return Reply(SORRY, [], 'builtin')


def first_name(name: str, guest: bool = False) -> str:
    """The name Rukh greets someone by: their first name, or nothing for a guest."""
    if guest:
        return ''
    return next((part for part in (name or '').split() if part[:1].isalpha()), '')


def avatar(size: str = 'md') -> ui.element:
    """Rukh's round picture: the Rukh mark on the brand gradient."""
    px = {'sm': 18, 'md': 24, 'lg': 34}[size]
    with box(f'rz-chat-avatar rz-chat-avatar--{size}', 'span').props('aria-hidden=true') as element:
        ui.html(icons.logo_svg(px, animate=False), sanitize=False, tag='span').classes('rz-ico')
    return element


def welcome(name: str, on_pick: Callable[[str], Any], *, voice: bool, mark: str) -> None:
    """The greeting shown before the first question: a colourful card, Rukh's first messages as if typed, and
    suggested questions. The messages arrive one after another; with reduced motion everything is simply shown."""
    with box('rz-hello').mark(mark):
        with box('rz-hello__hero'):
            with box('rz-hello__badge', 'span').props('aria-hidden=true'):
                ui.html(icons.logo_svg(34), sanitize=False, tag='span').classes('rz-ico')
            text(f'Hi {name}, I’m Rukh' if name else 'Hi, I’m Rukh', 'rz-hello__title', 'h2')
            text('Your personal career guide', 'rz-hello__sub', 'p')
        lines = ('Welcome to Rukh. I can help you choose a career, plan the skills to learn, find scholarships and '
                 'get ready for interviews.',
                 'Ask me anything in English. Type below, or tap the microphone to talk.' if voice else
                 'Ask me anything in English, and I’ll answer with my sources.')
        with box('rz-hello__thread'):
            with box('rz-msg rz-msg--bot rz-hello__typing').props('aria-hidden=true'):
                typing_bubble()
            for index, line in enumerate(lines):
                with box('rz-msg rz-msg--bot rz-hello__line' + (' rz-hello__line--first' if index == 0 else '')
                         ).style(f'--i: {index}'):
                    text(line, 'rz-bubble rz-bubble--bot', 'p')
        with box('rz-hello__chips', 'ul').props('aria-label="Suggested questions"'):
            for index, (question, (look, tone)) in enumerate(zip(SUGGESTIONS, SUGGESTION_LOOKS, strict=True)):
                with box('', 'li').style(f'--i: {index}'):
                    chip = text('', 'rz-ask-chip', 'button').props('type=button')
                    chip.on('click', lambda _, q=question: on_pick(q))
                    with chip:
                        with box(f'rz-ask-chip__icon rz-box--{tone}', 'span'):
                            icon(look, 15, 2)
                        text(question)


def typing_bubble() -> None:
    with box('rz-bubble rz-bubble--bot rz-typing').props('aria-label="Rukh is writing"'):
        for _ in range(3):
            box('rz-typing__dot', 'span')


def _inline(value: str) -> None:
    """Text with citation numbers drawn as small markers. Markdown emphasis is dropped, never rendered as HTML."""
    value = value.replace('**', '').replace('__', '')
    for part in CITATION.split(value):
        if not part:
            continue
        if part.isdigit():
            text(part, 'rz-cite').props(f'aria-label="source {attr(part)}"')
        else:
            text(part)


def answer_body(value: str) -> None:
    """Paragraphs and bullet lists from a plain-text answer."""
    for block in re.split(r'\n\s*\n', value.strip()):
        lines = [line for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        if all(LIST_ITEM.match(line) for line in lines):
            with box('rz-bubble__list', 'ul'):
                for line in lines:
                    with box('', 'li'):
                        _inline(LIST_ITEM.sub('', line))
        else:
            with box('rz-bubble__para', 'p'):
                _inline(' '.join(line.strip() for line in lines))


def user_message(value: str) -> None:
    with box('rz-msg rz-msg--user'):
        text(value, 'rz-bubble rz-bubble--user', 'p').props(f'dir={direction(value)}')


def bot_message(value: str, action: tuple[str, str] | None = None, *, mark: str = '') -> ui.element:
    """Rukh's answer in a bubble. Returns the row under it, for sources and actions."""
    with box('rz-msg rz-msg--bot'), box('rz-msg__col'):
        bubble = box('rz-bubble rz-bubble--bot')
        if mark:
            bubble.mark(mark)
        with bubble:
            answer_body(value)
            if action:
                with ui.link(action[0], action[1]).classes('rz-action rz-plain'):
                    icon('chevron', 11, 2.6)
        return box('rz-msg__meta')


def typing_message() -> ui.element:
    with box('rz-msg rz-msg--bot').mark('typing') as row:
        typing_bubble()
    return row


class Composer:
    """The message box: a rounded field with the microphone and the send button inside, as in Messages. The
    microphone shows while the field is empty and the send button once something is typed. While Rukh listens,
    writes down or speaks, a voice bar with a live wave and a timer takes the field's place."""

    def __init__(self, target: int, on_send: Handler, on_mic: Handler | None, *, mark: str,
                 max_length: int = 1000) -> None:
        self.state = 'idle'
        with box('rz-composer rz-composer--chat').props(f'data-voice-target={target}') as self.root:
            with box('rz-voicebar').props('aria-hidden=true'):
                with box('rz-voice__wave', 'span'):
                    for _ in range(5):
                        box('', 'i')
                self.status = text('', 'rz-voicebar__text')
                text('0:00', 'rz-voicebar__clock').props(f'data-voice-clock={target}')
            self.input = field(placeholder=PLACEHOLDER).classes('rz-grow rz-composer__field').props(
                f'maxlength={max_length} autocomplete=off aria-label="Your question" dir=auto').mark(f'{mark}-input')
            self.input.on('keydown.enter', on_send)
            self.mic: ui.element | None = None
            if on_mic is not None:
                self.root.classes('has-mic')
                self.mic = ui.element('button').classes('rz-mic').props(
                    f'type=button aria-label="{MIC_LABEL["idle"]}" title="{MIC_LABEL["idle"]}"').mark(f'{mark}-mic')
                self.mic.on('click', on_mic)
                with self.mic:
                    icon('mic', 18, 2)
            self.send = ui.element('button').classes('rz-send').props('type=button aria-label="Send"').mark(
                f'{mark}-send')
            self.send.on('click', on_send)
            with self.send:
                icon('send', 16, 2.6)

    def set_state(self, state: str, status: str = '') -> None:
        """Show the microphone's state: idle, off, listening, transcribing, thinking or speaking."""
        self.state = state
        self.root.classes(remove=' '.join(f'is-{name}' for name in (*VOICE_STATES, 'hearing', 'off')))
        if state in VOICE_STATES or state == 'off':
            self.root.classes(add=f'is-{state}')
        self.status.text = status
        if self.mic is None:
            return
        label = MIC_LABEL.get(state, MIC_LABEL['idle'])
        self.mic.props(f'aria-label="{attr(label)}" title="{attr(label)}"')
        if state in ('transcribing', 'thinking', 'off'):
            self.mic.props('disabled')
        else:
            self.mic.props(remove='disabled')
        self.mic.clear()
        with self.mic:
            icon('stop' if state in ('listening', 'speaking') else 'mic', 18, 2)

    def hearing(self) -> None:
        """The person has started speaking: the pulse around the microphone stops and the wave follows the voice."""
        self.root.classes(add='is-hearing')
