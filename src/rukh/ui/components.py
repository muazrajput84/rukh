"""Small building blocks that give every page the same look and behaviour."""

from __future__ import annotations

import inspect
import re
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from nicegui import ui
from nicegui.elements.mixins.text_element import TextElement

from rukh.ui import icons
from rukh.ui.safety import attr

Handler = Callable[..., Any] | Callable[..., Awaitable[Any]]


class Text(TextElement):
    """Plain text in any HTML tag."""

    def __init__(self, text: str = '', tag: str = 'span') -> None:
        super().__init__(tag=tag, text=text)


_URDU_LETTER = re.compile(r'[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]')
_LATIN_LETTER = re.compile(r'[A-Za-z]')


def direction(value: str) -> str:
    """'rtl' when a piece of text is mostly Urdu letters, otherwise 'ltr'. An Urdu answer that starts with an English
    name such as "AI Engineer" still reads right to left, which the browser's own guess would get wrong."""
    return 'rtl' if len(_URDU_LETTER.findall(value)) > len(_LATIN_LETTER.findall(value)) else 'ltr'


def text(value: str, cls: str = '', tag: str = 'span') -> Text:
    element = Text(value, tag)
    if cls:
        element.classes(cls)
    return element


def box(cls: str = '', tag: str = 'div') -> ui.element:
    element = ui.element(tag)
    if cls:
        element.classes(cls)
    return element


def icon(name: str, size: int = 17, stroke: float = 1.8, cls: str = '') -> ui.html:
    element = ui.html(icons.svg(name, size, stroke), sanitize=False, tag='span').classes('rz-ico')
    if cls:
        element.classes(cls)
    return element


def logo(size: str = 'sm', animate: bool = True) -> ui.element:
    px = {'sm': 26, 'md': 56, 'lg': 64}[size]
    cls = {'sm': 'rz-logo', 'md': 'rz-logo rz-logo--md', 'lg': 'rz-logo rz-logo--lg'}[size]
    with box(cls) as element:
        ui.html(icons.logo_svg(px, animate), sanitize=False, tag='span').classes('rz-ico')
    return element


class Button(TextElement):
    """A native button styled as a capsule. Text comes first in the DOM; CSS puts the icon first."""

    def __init__(self, label: str, on_click: Handler | None = None, *, variant: str = 'primary', size: str = 'md',
                 icon_name: str | None = None, cls: str = '', aria_label: str | None = None, submit: bool = False,
                 disabled: bool = False) -> None:
        super().__init__(tag='button', text=label)
        self._props['type'] = 'submit' if submit else 'button'
        self.classes(f'rz-btn rz-btn--{variant}')
        if size != 'md':
            self.classes(f'rz-btn--{size}')
        if cls:
            self.classes(cls)
        if aria_label:
            self._props['aria-label'] = aria_label
        if icon_name:
            with self:
                icon(icon_name, 15, 2.2)
        if on_click is not None:
            self.on('click', on_click)
        self.set_disabled(disabled)

    def set_disabled(self, disabled: bool) -> None:
        if disabled:
            self._props['disabled'] = True
        else:
            self._props.pop('disabled', None)
        self.update()

    @property
    def disabled(self) -> bool:
        return bool(self._props.get('disabled'))


def button(label: str, on_click: Handler | None = None, **kwargs: Any) -> Button:
    return Button(label, on_click, **kwargs)


def text_button(label: str, on_click: Handler | None = None, cls: str = 'rz-link') -> Text:
    """A button that looks like a link, for actions inside sentences and forms."""
    element = Text(label, 'button').classes(cls).props('type=button')
    if on_click is not None:
        element.on('click', on_click)
    return element


def icon_button(name: str, label: str, on_click: Handler | None = None, cls: str = '') -> ui.element:
    element = ui.element('button').classes('rz-icon-btn').props(
        f'type=button aria-label="{attr(label)}" title="{attr(label)}"')
    if cls:
        element.classes(cls)
    with element:
        icon(name, 17, 1.8)
    if on_click is not None:
        element.on('click', on_click)
    return element


def link(label: str, target: str, cls: str = 'rz-link') -> ui.link:
    return ui.link(label, target).classes(cls)


def link_button(label: str, target: str, *, variant: str = 'primary', size: str = 'md', cls: str = '') -> ui.link:
    element = ui.link(label, target).classes(f'rz-btn rz-btn--{variant}')
    if size != 'md':
        element.classes(f'rz-btn--{size}')
    if cls:
        element.classes(cls)
    return element


def card(cls: str = 'rz-card--pad', tag: str = 'section', label: str | None = None) -> ui.element:
    element = box(f'rz-card {cls}', tag)
    if label:
        element.props(f'aria-label="{attr(label)}"')
    return element


def page_header(title: str, subtitle: str = '') -> ui.element:
    """Large title with a subtitle. Returns the header so callers can add actions on the right."""
    with box('rz-head rz-in', 'header') as head, box('rz-head__text'):
        text(title, 'rz-title', 'h1')
        if subtitle:
            text(subtitle, 'rz-subtitle', 'p')
    return head


# Match Score bands. One rule everywhere, so a colour always means the same thing.
STRONG_FIT = 75
GOOD_FIT = 50


def fit_band(score: float) -> str:
    """'strong' from 75, 'good' from 50, otherwise 'building'."""
    return 'strong' if score >= STRONG_FIT else ('good' if score >= GOOD_FIT else 'building')


def score_fill(score: float) -> str:
    return f'rz-fill--{fit_band(score)}'


def score_text(score: float) -> str:
    return f'rz-fit--{fit_band(score)}'


def fit_label(score: float) -> str:
    words = {'strong': 'strong fit', 'good': 'good fit', 'building': 'still building'}[fit_band(score)]
    return f'Match Score {round(score)} out of 100, {words}'


def fit_legend() -> ui.element:
    """A one-line key for the Match Score colours."""
    with box('rz-fit-legend', 'p') as legend:
        for band, words in (('strong', f'Strong fit, {STRONG_FIT} and above'),
                            ('good', f'Good fit, {GOOD_FIT} to {STRONG_FIT - 1}'),
                            ('building', f'Still building, below {GOOD_FIT}')):
            with box('', 'span'):
                box(f'rz-fill--{band}', 'i').props('aria-hidden=true')
                text(words)
    return legend


def track(value: float, fill: str = '', size: str = '', label: str | None = None) -> ui.element:
    """A horizontal bar from 0 to 100."""
    width = max(0.0, min(100.0, value))
    with box(f'rz-track {size}'.strip(), 'span') as outer:
        if label:
            outer.props(f'role=img aria-label="{attr(label)}"')
        box(f'rz-fill {fill}'.strip(), 'span').style(f'width: {width:.1f}%')
    return outer


def ring_svg(value: float, size: int, stroke: float, fill_cls: str = 'rz-ring-fill') -> str:
    radius = (size - stroke) / 2
    center = size / 2
    offset = 100 - max(0.0, min(100.0, value))
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 {size} {size}" aria-hidden="true" focusable="false">'
            f'<circle class="rz-ring-track" cx="{center}" cy="{center}" r="{radius}" fill="none" '
            f'stroke-width="{stroke}"></circle>'
            f'<circle class="{fill_cls}" cx="{center}" cy="{center}" r="{radius}" fill="none" stroke-width="{stroke}" '
            f'stroke-linecap="round" pathLength="100" stroke-dasharray="100" stroke-dashoffset="{offset:.1f}" '
            f'transform="rotate(-90 {center} {center})"></circle></svg>')


def ring(value: float, size: int = 84, stroke: float = 9, fill_cls: str = 'rz-ring-fill') -> ui.html:
    return ui.html(ring_svg(value, size, stroke, fill_cls), sanitize=False, tag='span').classes('rz-ico')


def count(value: int, cls: str = '') -> Text:
    """A number that counts up with CSS. The real value stays in the DOM for screen readers and tests."""
    element = text('', f'rz-num rz-count {cls}'.strip())
    element.style(f'--rz-n: {int(value)}')
    element.props('aria-hidden=true')
    return element


def toast(message: str) -> None:
    ui.notify(message, position='bottom', timeout=2200, classes='rz-toast', icon='check', group=False)


def error_toast(message: str) -> None:
    ui.notify(message, position='bottom', timeout=3200, classes='rz-toast', icon='error_outline', group=False)


def _slug(value: str) -> str:
    """A short key safe to use in an attribute, for the focus keeper in rukh.js."""
    return re.sub(r'[^a-z0-9]+', '-', value.lower()).strip('-')


class Segmented:
    """A segmented control built from native buttons."""

    def __init__(self, options: Sequence[tuple[str, str]], value: str, on_change: Callable[[str], Any], *,
                 label: str, role: str = 'tablist', cls: str = '') -> None:
        self.value = value
        self._on_change = on_change
        self._role = role
        self._buttons: dict[str, Text] = {}
        self._attr = 'aria-selected' if role == 'tablist' else 'aria-checked'
        with box(f'rz-seg {cls}'.strip()).props(f'role={"tablist" if role == "tablist" else "radiogroup"} '
                                               f'aria-label="{attr(label)}"') as self.element:
            for key, caption in options:
                btn = Text(caption, 'button').classes('rz-seg__opt')
                btn.props(f'type=button role={"tab" if role == "tablist" else "radio"} '
                          f'data-fk="seg-{_slug(label)}-{_slug(key)}"')
                btn.on('click', lambda _, k=key: self.select(k))
                self._buttons[key] = btn
        self._paint()

    def _paint(self) -> None:
        for key, btn in self._buttons.items():
            btn.props(f'{self._attr}={"true" if key == self.value else "false"}')

    def set_label(self, key: str, caption: str) -> None:
        if key in self._buttons:
            self._buttons[key].text = caption

    def select(self, key: str) -> None:
        if key == self.value:
            return
        self.value = key
        self._paint()
        self._on_change(key)


class Switch:
    """An on and off switch with the switch role."""

    def __init__(self, value: bool, on_change: Callable[[bool], Any], *, labelledby: str,
                 disabled: bool = False) -> None:
        self.value = value
        self._on_change = on_change
        self.element = ui.element('button').classes('rz-switch')
        self.element.props(f'type=button role=switch aria-labelledby={labelledby}')
        if disabled:
            self.element.props('disabled')
        with self.element:
            box('rz-switch__knob', 'span')
        self.element.on('click', self.toggle)
        self._paint()

    def _paint(self) -> None:
        self.element.props(f'aria-checked={"true" if self.value else "false"}')

    def set_value(self, value: bool) -> None:
        self.value = value
        self._paint()

    def toggle(self) -> None:
        self.value = not self.value
        self._paint()
        self._on_change(self.value)


class Checkbox:
    """A round checkbox with a label, as on the sign-in page."""

    def __init__(self, label: str, value: bool) -> None:
        self.value = value
        self.element = ui.element('button').classes('rz-check').props('type=button role=checkbox')
        with self.element:
            with box('rz-check__box', 'span'):
                icon('check', 11, 3.4)
            text(label)
        self.element.on('click', self.toggle)
        self._paint()

    def _paint(self) -> None:
        self.element.props(f'aria-checked={"true" if self.value else "false"}')

    def set_value(self, value: bool) -> None:
        self.value = value
        self._paint()

    def toggle(self) -> None:
        self.value = not self.value
        self._paint()


def bullets(items: Sequence[str]) -> ui.element:
    with box('rz-bullets', 'ul') as element:
        for item in items:
            text(item, '', 'li')
    return element


def alert(message: str, kind: str = 'error') -> ui.element:
    name = {'error': 'alert', 'info': 'info', 'ok': 'check'}[kind]
    with box(f'rz-alert rz-alert--{kind}', 'p').props('role=alert' if kind == 'error' else 'role=status') as element:
        icon(name, 15, 2.2)
        text(message)
    return element


def field(cls: str = '', **kwargs: Any) -> ui.input:
    """A text input restyled to match the design system."""
    element = ui.input(**kwargs).props('borderless dense hide-bottom-space').classes(f'rz-field {cls}'.strip())
    return element


def area(cls: str = '', **kwargs: Any) -> ui.textarea:
    """A multi-line text box restyled to match the design system. It grows with its content."""
    element = ui.textarea(**kwargs).props('borderless dense hide-bottom-space autogrow').classes(
        f'rz-field rz-area {cls}'.strip())
    return element


GAP_PATTERN = re.compile(r'(\[[^\]\n]{1,80}\])')


def gap_text(value: str, cls: str = '', tag: str = 'p') -> ui.element:
    """Text where bracketed gaps, such as [number], are highlighted for the person to fill in."""
    with box(cls, tag) as element:
        for part in GAP_PATTERN.split(value):
            if not part:
                continue
            if GAP_PATTERN.fullmatch(part):
                text(part, 'rz-gap')
            else:
                text(part)
    return element


def select(options: dict[Any, str] | list[str], value: Any, on_change: Handler | None = None, *, label: str,
           cls: str = '') -> ui.select:
    """A drop-down menu restyled to match the text fields."""
    element = ui.select(options, value=value, on_change=on_change).props(
        f'borderless dense hide-bottom-space options-dense aria-label="{attr(label)}"').classes(
        f'rz-field rz-field--select {cls}'.strip())
    return element


class FilePicker:
    """A button that opens the file chooser. The uploader itself stays hidden so the button matches the design."""

    MAX_BYTES = 5 * 1024 * 1024

    def __init__(self, label: str, on_file: Callable[[str, bytes], Any], *, accept: str = '.pdf,.docx',
                 variant: str = 'secondary', size: str = 'sm', icon_name: str | None = 'upload', cls: str = '') -> None:
        self._on_file = on_file
        self.upload = ui.upload(auto_upload=True, max_file_size=self.MAX_BYTES, on_upload=self._handle,
                                on_rejected=self._rejected).props(f'accept="{attr(accept)}" aria-hidden=true').classes(
                                    'rz-upload-hidden')
        self.button = Button(label, variant=variant, size=size, icon_name=icon_name, cls=cls)
        self.button.on('click', js_handler=f'() => runMethod({self.upload.id}, "pickFiles", [])')

    async def _handle(self, e: Any) -> None:
        # The browser checks the size too, but a request can skip the browser, so check again before reading.
        if e.file.size() > self.MAX_BYTES:
            self.upload.reset()
            self._rejected()
            return
        data = await e.file.read()
        self.upload.reset()
        result = self._on_file(e.file.name, data)
        if inspect.isawaitable(result):
            await result

    @staticmethod
    def _rejected() -> None:
        error_toast('Choose a PDF or Word (.docx) file of up to 5 MB.')


PKT = timezone(timedelta(hours=5), 'PKT')


def when_label(value: datetime | None) -> str:
    """'Today', 'Yesterday' or a short date, in Pakistan time."""
    if value is None:
        return ''
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    local = value.astimezone(PKT)
    today = datetime.now(PKT).date()
    if local.date() == today:
        return 'Today'
    if (today - local.date()).days == 1:
        return 'Yesterday'
    return f'{local.day} {local.strftime("%b")}' + ('' if local.year == today.year else f' {local.year}')


def time_label(value: datetime | None) -> str:
    """A full date and time in Pakistan time, for logs."""
    if value is None:
        return ''
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    local = value.astimezone(PKT)
    return f'{local.day} {local.strftime("%b %Y, %H:%M")}'
