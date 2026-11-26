"""Sign in, create an account or continue as a guest."""

from __future__ import annotations

from collections.abc import Callable

from fastapi.responses import RedirectResponse
from nicegui import run, ui

from rukh.services import auth
from rukh.ui import session, theme
from rukh.ui.components import Button, alert, box, button, field, icon, icon_button, text, text_button
from rukh.ui.shell import PATHS

POINTS = (
    ('matches', 'Careers that fit you, with reasons', 'See why each match fits and which skill to learn next.'),
    ('applications', 'Get hired', 'Resume, ATS check, cover letter and an AI recruiter to practise interviews with.'),
    ('scholarships', 'Study abroad', 'Major scholarships explained in plain text, your fit for each, and one checklist '
     'for your documents.'),
    ('audit', 'Your data stays yours', 'Identity documents are tracked, never uploaded. Personal details are removed '
     'before any AI request.'),
)


def safe_next(value: str | None) -> str:
    """Only allow a return address that is one of Rukh's own pages."""
    if not value or not value.startswith('/') or value.startswith('//'):
        return '/'
    path = value.split('?', 1)[0].rstrip('/') or '/'
    return value if path in PATHS else '/'


class Tick:
    """A square checkbox with a label and an optional note, as on the account form."""

    def __init__(self, label: str, note: str = '', *, on_change: Callable[[], None] | None = None,
                 marker: str = '') -> None:
        self.value = False
        self._on_change = on_change
        self.element = ui.element('button').classes('rz-tickbox').props('type=button role=checkbox')
        if marker:
            self.element.mark(marker)
        with self.element:
            with box('rz-tickbox__box', 'span'):
                icon('check', 12, 3.2)
            with box('rz-col rz-gap-2', 'span'):
                self.label = box('', 'span')
                with self.label:
                    text(label)
                if note:
                    text(note, 'rz-caption')
        self.element.on('click', self.toggle)
        self._paint()

    def _paint(self) -> None:
        self.element.props(f'aria-checked={"true" if self.value else "false"}')

    def toggle(self) -> None:
        self.value = not self.value
        self._paint()
        if self._on_change:
            self._on_change()


class SignInPage:
    def __init__(self, next_path: str, mode: str = 'signin') -> None:
        self.next_path = next_path
        self.mode = mode if mode in ('signin', 'create') else 'signin'
        self.show_password = False
        self.busy = False
        self.theme = session.visitor_theme()
        self.dark = theme.apply(self.theme)

    def build(self) -> None:
        from rukh.ui.pages.public import REVEAL_SCRIPT, SiteHeader, site_footer

        self._title()
        ui.add_head_html(REVEAL_SCRIPT)
        with box('rz-pub rz-site'):
            skip = text('Skip to content', 'rz-skip', 'button').props('type=button')
            skip.on('click', js_handler='() => { const m = document.getElementById("main"); '
                                        'if (m) { m.setAttribute("tabindex", "-1"); m.focus(); } }')
            SiteHeader('', None, self._theme_toggle)
            with box('rz-join', 'main').props('id=main'):
                with box('rz-join__info', 'section').props('aria-label="About Rukh"'), box('rz-join__pitch rz-in'):
                    with box('rz-col rz-gap-12'):
                        text('For university students and fresh graduates in Pakistan', 'rz-kicker')
                        text('Your next step after your degree, in one window', 'rz-join__title', 'h1')
                        text('Plan a job, study abroad, or both. Rukh explains every suggestion so you can '
                             'decide for yourself.', 'rz-note rz-join__lead', 'p')
                    with box('rz-col rz-gap-18', 'ul'):
                        for index, (name, title, note) in enumerate(POINTS):
                            with box(f'rz-row rz-join__point rz-in rz-d{index + 1}', 'li'):
                                with box('rz-item__box rz-box--blue', 'span'):
                                    icon(name, 17, 1.9)
                                with box('rz-col rz-gap-2', 'span'):
                                    text(title, 'rz-strong').style('font-size: 15px')
                                    text(note, 'rz-note')
                with box('rz-join__main'), box('rz-card rz-join__card rz-in rz-d1', 'form').props(
                        'onsubmit="return false"'):
                    self._form()
            site_footer()

    def _title(self) -> None:
        ui.page_title('Create your Rukh account' if self.mode == 'create' else 'Sign In to Rukh')

    @ui.refreshable_method
    def _theme_toggle(self) -> None:
        dark = self.theme == 'dark'
        icon_button('sun' if dark else 'moon', 'Switch to light appearance' if dark else 'Switch to dark appearance',
                    self._toggle_theme)

    async def _toggle_theme(self) -> None:
        current = self.theme
        if current == 'auto':
            is_dark = await ui.run_javascript('window.matchMedia("(prefers-color-scheme: dark)").matches', timeout=2)
            current = 'dark' if is_dark else 'light'
        self.theme = 'light' if current == 'dark' else 'dark'
        self.dark.value = theme.dark_value(self.theme)
        session.set_visitor_theme(self.theme)
        self._theme_toggle.refresh()

    def _set_mode(self, mode: str) -> None:
        # Keep the email (and name) already typed when switching between signing in and creating an account.
        email = self.email.value or ''
        name = self.name.value if self.name is not None else ''
        self.mode = mode
        self.show_password = False
        self._title()
        self._form.refresh()
        self.email.value = email
        if self.name is not None and name:
            self.name.value = name

    @ui.refreshable_method
    def _form(self) -> None:
        create = self.mode == 'create'
        with box('rz-col rz-gap-6'):
            text('Create Your Account' if create else 'Sign In to Rukh', 'rz-join__heading', 'h2')
            text('It takes about a minute.' if create else
                 'Welcome back. Sign in to continue where you left off.', 'rz-note', 'p')
        self.name = None
        if create:
            with box('rz-col rz-gap-6'):
                text('Full name', 'rz-fg__label', 'label').props('for=rz-name')
                self.name = field().props('for=rz-name autocomplete=name').mark('name')
        with box('rz-col rz-gap-6'):
            text('Email', 'rz-fg__label', 'label').props('for=rz-email')
            self.email = field().props('for=rz-email type=email autocomplete=email').mark('email')
        with box('rz-col rz-gap-6'):
            with box('rz-row rz-row--between'):
                text('Password', 'rz-fg__label', 'label').props('for=rz-password')
                self.reveal = text_button('Show', self._toggle_reveal).style('font-size: 13px; font-weight: 500')
                self.reveal.props('aria-pressed=false')
            self.password = field(password=True).mark('password')
            self.password.props(f'for=rz-password autocomplete={"new-password" if create else "current-password"}')
            if create:
                text(f'At least {auth.MIN_PASSWORD} characters. Stored only as an Argon2 hash.', 'rz-caption')
        for element in (self.name, self.email, self.password):
            if element is not None:
                element.on('keydown.enter', self._submit)

        self.age: Tick | None = None
        self.terms: Tick | None = None
        self.keep: Tick | None = None
        if create:
            with box('rz-col rz-gap-12').style('padding-top: 4px'):
                self.age = Tick('I am 18 or older', 'Rukh is only for adults.', on_change=self._paint_submit,
                                marker='adult')
                with box('rz-col rz-gap-4'):
                    self.terms = Tick('I agree to the Terms of Use and the Privacy Notice',
                                      on_change=self._paint_submit, marker='terms')
                    with box('rz-caption', 'p').style('padding-left: 30px'):
                        text('Read the ')
                        ui.link('Terms of Use', '/terms', new_tab=True).classes('rz-link')
                        text(' and the ')
                        ui.link('Privacy Notice', '/privacy', new_tab=True).classes('rz-link')
                        text(', each opens in a new tab.')
        else:
            with box('rz-row rz-row--between'):
                self.keep = Tick('Keep me signed in')
                self.keep.toggle()
                text_button('Forgot password?', self._forgot).style('font-size: 13px')
        self.messages = box('rz-col').props('aria-live=polite')
        self.submit: Button = button('Create Account' if create else 'Sign In', self._submit, size='lg',
                                     cls='rz-btn--block')
        self.submit.mark('submit')
        self.hint = text('Tick both boxes to continue.', 'rz-caption').style('text-align: center')
        self._paint_submit()
        box('rz-sep')
        with box('rz-note', 'p').style('text-align: center'):
            if create:
                text('Already have an account? ')
                text_button('Sign In', lambda: self._set_mode('signin'))
            else:
                text('New to Rukh? ')
                text_button('Create an Account', lambda: self._set_mode('create')).mark('to-create')
        if not create:
            with box('rz-col rz-gap-8'):
                button('Continue as Guest', self._guest, variant='secondary', size='lg', cls='rz-btn--block')
                with box('rz-caption', 'p').style('text-align: center; line-height: 1.5'):
                    text('Guest data is deleted after 24 hours. By continuing, you confirm you are 18 or older and '
                         'agree to the ')
                    ui.link('Terms of Use', '/terms', new_tab=True).classes('rz-link')
                    text(' and the ')
                    ui.link('Privacy Notice', '/privacy', new_tab=True).classes('rz-link')
                    text('.')

    def _paint_submit(self) -> None:
        if self.mode != 'create':
            self.hint.set_visibility(False)
            self.submit.set_disabled(False)
            return
        ready = bool(self.age and self.age.value and self.terms and self.terms.value)
        self.submit.set_disabled(not ready)
        self.hint.set_visibility(not ready)

    def _toggle_reveal(self) -> None:
        self.show_password = not self.show_password
        self.password.props(f'type={"text" if self.show_password else "password"}')
        self.reveal.text = 'Hide' if self.show_password else 'Show'
        self.reveal.props(f'aria-pressed={"true" if self.show_password else "false"}')

    def _message(self, message: str, kind: str = 'error') -> None:
        self.messages.clear()
        with self.messages:
            alert(message, kind)

    def _forgot(self) -> None:
        self._message('Rukh cannot send reset emails. Use the contact form on the About page and the team will reset '
                      'it.', 'info')

    async def _submit(self) -> None:
        if self.busy:
            return
        email = self.email.value or ''
        password = self.password.value or ''
        ip = session.client_ip()
        self.busy = True
        self.submit.set_disabled(True)
        try:
            if self.mode == 'create':
                # Password hashing is slow on purpose, so it runs off the event loop and other visitors never wait.
                user = await run.io_bound(auth.create_account, self.name.value if self.name else '', email, password,
                                          adult=bool(self.age and self.age.value),
                                          terms=bool(self.terms and self.terms.value), ip=ip)
                if user is None:
                    return
                session.sign_in(user, remember=False)
                self._carry_theme(user.id)
                ui.navigate.to('/welcome')
            else:
                user = await run.io_bound(auth.authenticate, email, password, ip)
                if user is None:
                    return
                session.sign_in(user, remember=bool(self.keep and self.keep.value))
                if user.is_admin:
                    ui.navigate.to(self.next_path if self.next_path != '/' else '/admin')
                else:
                    ui.navigate.to(self.next_path if user.onboarded else '/welcome')
        except auth.AuthError as error:
            self._message(str(error))
        finally:
            self.busy = False
            self._paint_submit()

    def _guest(self) -> None:
        if self.busy or session.current_user() is not None:
            return  # a double click, or already signed in by the first click
        self.busy = True
        try:
            user = auth.create_guest(session.client_ip())
        except auth.AuthError as error:
            self.busy = False
            self._message(str(error))
            return
        session.sign_in(user)
        self._carry_theme(user.id)
        ui.navigate.to('/welcome')

    def _carry_theme(self, user_id: int | None) -> None:
        if user_id is not None and self.theme != 'auto':
            from rukh.services import profiles

            profiles.update_preferences(user_id, theme=self.theme)


def signin_page(next: str = '', mode: str = '') -> RedirectResponse | None:
    if session.current_user() is not None:
        return RedirectResponse(safe_next(next))
    SignInPage(safe_next(next), mode or 'signin').build()
    return None
