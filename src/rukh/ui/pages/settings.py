"""Settings: account, appearance, privacy, data export and deletion.

Information about Rukh itself (version, scores, data sources, contact) lives on Help and About.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from nicegui import run, ui

from rukh.services import account, auth, profiles, voice
from rukh.services import assistant as assistant_service
from rukh.ui import session, theme
from rukh.ui.components import (
    Segmented,
    Switch,
    alert,
    box,
    bullets,
    button,
    error_toast,
    field,
    icon,
    logo,
    select,
    text,
    toast,
)
from rukh.ui.shell import initials

if TYPE_CHECKING:
    from rukh.ui.shell import AppShell

SECTIONS = (
    ('account', 'Account', '#8E8E93', 'profile'),
    ('appearance', 'Appearance', '#48484A', 'appearance'),
    ('privacy', 'Privacy and AI', '#0A84FF', 'shield'),
    ('data', 'Your Data', '#30B350', 'download'),
)

PRIVACY_NOTICE = (
    'Rukh stores your profile, skills, education, interest answers, target career and plan, roadmap progress, resume, '
    'ATS and LinkedIn checks, cover letters, interview answers, job applications, study details, saved scholarships, '
    'statements, referee details, files you upload to Documents and chats, in its own database and data folder on '
    'the computer that runs it.',
    'CNIC, passport and medical certificate are tracked by status and expiry date only. Rukh never stores copies or '
    'numbers of them.',
    'Passwords are stored as Argon2 hashes. Nobody, including the administrator, can read them.',
    'Only Ask Rukh and the Interview Room can use an outside AI service, and only when one is set up and you have not '
    'chosen Local Only. Your name, email address, phone number, CNIC number and profile links are removed first.',
    'Scores, checks and scholarship fit are worked out inside Rukh and send nothing anywhere.',
    'Chats are deleted after 30 days. Guest sessions and everything in them are deleted after 24 hours.',
    'Rukh uses no advertising or tracking. You can download or delete your data at any time here in Settings.',
    'Rukh is only for people aged 18 or older.',
)


class SettingsPage:
    def __init__(self, shell: AppShell, section: str = 'account') -> None:
        self.shell = shell
        self.user_id = shell.user_id
        self.section = section if section in {s[0] for s in SECTIONS} else 'account'

    def build(self) -> None:
        ui.page_title('Settings · Rukh')
        with box('rz-page'):
            with box('rz-head rz-in', 'header'), box('rz-head__text'):
                text('Settings', 'rz-title', 'h1')
                text('Your account, appearance, privacy and data.', 'rz-subtitle', 'p')
            with box('rz-grid-settings rz-in rz-d1'):
                with box('rz-card rz-set-nav', 'nav').props('aria-label="Settings sections"'):
                    self.nav()
                with box('rz-col rz-gap-16').style('max-width: 760px; min-width: 0'):
                    self.content()
        self._dialogs()

    @ui.refreshable_method
    def nav(self) -> None:
        with box('rz-col rz-gap-2', 'ul'):
            for key, label, colour, icon_name in SECTIONS:
                on = key == self.section
                with box('', 'li'), ui.element('button').classes('rz-set-nav__item').props(
                        f'type=button aria-current={"true" if on else "false"}').on(
                        'click', lambda _, k=key: self.show(k)):
                    with box('rz-set-nav__icon', 'span').style(f'background: {colour}'):
                        icon(icon_name, 14, 2.2)
                    text(label)
        box('rz-set-nav__sep', 'span')
        with ui.link(target='/help').classes('rz-set-nav__item rz-plain'):
            with box('rz-set-nav__icon', 'span').style('background: #8E8E93'):
                icon('info', 14, 2.4)
            text('Help and About', 'rz-grow')
            icon('chevron', 13, 2.2, 'rz-muted')

    def show(self, key: str) -> None:
        self.section = key
        ui.navigate.history.replace(f'/settings?section={key}')
        self.nav.refresh()
        self.content.refresh()

    @ui.refreshable_method
    def content(self) -> None:
        with box('rz-col rz-gap-16 rz-swap'):
            {'account': self._account, 'appearance': self._appearance, 'privacy': self._privacy,
             'data': self._data}[self.section]()

    # Account

    def _account(self) -> None:
        user = self.shell.user
        from rukh.services import photos

        photo = photos.photo_url(user.id, 192) if user.id is not None and not user.is_admin else None
        with box('rz-row rz-gap-16').style('padding: 4px 4px 2px 4px'):
            if photo:
                ui.image(photo).classes('rz-avatar rz-avatar--xl rz-avatar--photo').props('alt=""').mark(
                    'settings-photo')
            else:
                text(initials(user.name), 'rz-avatar rz-avatar--xl')
            with box('rz-col rz-gap-2'):
                text(user.name, '', 'h2').style('font-size: 20px; font-weight: 700; letter-spacing: -0.015em')
                kind = 'Guest session' if user.is_guest else ('Administrator' if user.is_admin else 'Student account')
                text(f'{user.email} · {kind}' if user.email else kind, 'rz-note').style('font-size: 14px')
        if user.is_guest:
            left = auth.guest_expires_in(user)
            hours = max(1, round(left.total_seconds() / 3600))
            with box('rz-group'), box('rz-group__row'), box('rz-col rz-gap-2 rz-grow'):
                text('This guest session is deleted in about '
                     f'{hours} hour{"s" if hours != 1 else ""}.')
                text('Create an account to keep your skills, education, interest results and matches.',
                     'rz-caption')
            self._upgrade_form()
            self._plan_rows(user)
            with box('rz-row').style('justify-content: flex-end'):
                button('Leave Guest Session', self._sign_out, variant='secondary')
            return
        with box('rz-group'):
            for label, value in (('Name', user.name), ('Email', user.email or ''),
                                 ('Member since', user.created_at.strftime('%B %Y'))):
                with box('rz-group__row'):
                    text(label, 'rz-grow')
                    text(value, 'rz-muted')
            with box('rz-group__row'):
                if account.fixed_password(user.email):
                    # This account's password is fixed in .env, and Rukh sets it again at every start.
                    with box('rz-col rz-gap-2 rz-grow'):
                        text('Password')
                        text('Fixed in the .env file on this computer, and kept the same each time Rukh starts. '
                             'Change it there.', 'rz-caption').mark('fixed-password')
                else:
                    text('Password', 'rz-grow')
                    button('Change Password…', self._open_password, variant='secondary', size='sm')
        if not user.is_admin:  # the plan and semester shape a student's Home; an administrator has neither
            self._plan_rows(user)
        with box('rz-row').style('justify-content: flex-end'):
            button('Sign Out', self._sign_out, variant='secondary')

    def _plan_rows(self, user: Any) -> None:
        text('Your Plan', 'rz-h2', 'h2').style('padding: 0 4px')
        with box('rz-group'):
            with box('rz-group__row rz-row--wrap'):
                with box('rz-col rz-gap-2 rz-grow'):
                    text('After your degree')
                    text('Home puts the matching path first.', 'rz-caption')
                select(dict(profiles.PLANS), user.plan or None, lambda e: self._save_plan(plan=e.value),
                       label='Plan after your degree').style('width: 200px').mark('plan')
            with box('rz-group__row rz-row--wrap'):
                text('Semester', 'rz-grow')
                select(list(profiles.SEMESTERS), user.semester or None, lambda e: self._save_plan(semester=e.value),
                       label='Semester').style('width: 200px').mark('semester')

    def _save_plan(self, plan: str | None = None, semester: str | None = None) -> None:
        user = self.shell.user
        profiles.set_plan(self.user_id, plan if plan is not None else user.plan,
                          semester if semester is not None else user.semester)
        toast('Plan saved')

    def _upgrade_form(self) -> None:
        text('Create Account', 'rz-h2', 'h2').style('padding: 0 4px')
        with box('rz-fg'):
            fields = {}
            for key, label, kind in (('name', 'Full name', 'text'), ('email', 'Email', 'email'),
                                     ('password', 'Password', 'password')):
                with box('rz-fg__row'), box('rz-col rz-grow rz-gap-2'):
                    text(label, 'rz-fg__label', 'label').props(f'for=rz-u-{key}')
                    fields[key] = field(password=kind == 'password').props(f'for=rz-u-{key}').mark(f'upgrade-{key}')
                    if kind == 'email':
                        fields[key].props('type=email autocomplete=email')
                    if kind == 'password':
                        fields[key].props('autocomplete=new-password')
        self.u_fields = fields
        self.u_msg = box('rz-col')
        with box('rz-row rz-row--between rz-row--wrap rz-gap-10'):
            text(f'Use at least {auth.MIN_PASSWORD} characters. Everything from this session is kept.', 'rz-caption')
            button('Create Account', self._upgrade).mark('upgrade-submit')

    async def _upgrade(self) -> None:
        f = self.u_fields
        try:
            user = await run.io_bound(auth.upgrade_guest, self.user_id, f['name'].value or '',
                                      f['email'].value or '', f['password'].value or '', ip=session.client_ip())
        except auth.AuthError as error:
            self.u_msg.clear()
            with self.u_msg:
                alert(str(error))
            return
        if user is None:
            return
        session.sign_in(user, remember=False, count=False)
        toast('Account created. Your profile is saved.')
        self.shell.refresh_account()
        self.content.refresh()

    def _sign_out(self) -> None:
        session.sign_out()
        ui.navigate.to('/signin')

    # Appearance

    def _appearance(self) -> None:
        user = self.shell.user
        text('Appearance', 'rz-h2', 'h2').style('padding: 0 4px')
        with box('rz-group').style('padding: 18px 16px'):
            options = box('rz-row rz-row--wrap').style('gap: 22px').props('role=radiogroup aria-label=Appearance')
        with options:
            for key, label in (('light', 'Light'), ('dark', 'Dark'), ('auto', 'Automatic')):
                on = self.shell.theme == key
                with ui.element('button').classes('rz-theme-opt').props(
                        f'type=button role=radio data-fk=theme-{key} aria-checked={"true" if on else "false"}').on(
                        'click', lambda _, k=key: self._set_theme(k)):
                    self._theme_preview(key)
                    text(label)
        text('Automatic follows your device setting. Your choice is saved to your account.', 'rz-caption').style(
            'padding: 0 4px')
        with box('rz-group'):
            with box('rz-group__row rz-row--wrap'):
                with box('rz-col rz-gap-2 rz-grow'):
                    text('Text size').props('id=rz-ts')
                    text('Makes the text and content of each page larger.', 'rz-caption')
                Segmented((('default', 'Default'), ('large', 'Large'), ('larger', 'Larger')), user.text_size,
                          self._set_text_size, label='Text size', role='radiogroup').element.style('width: 240px')
            with box('rz-group__row'):
                with box('rz-col rz-gap-2 rz-grow'):
                    text('Reduce motion').props('id=rz-rm')
                    text('Turns off animations such as count-up numbers and sliding panels.', 'rz-caption')
                Switch(user.reduce_motion, self._set_reduce, labelledby='rz-rm')

    @staticmethod
    def _theme_preview(key: str) -> None:
        background = {'light': '#F5F5F7', 'dark': '#1C1C1E',
                      'auto': 'linear-gradient(90deg, #F5F5F7 50%, #1C1C1E 50%)'}[key]
        side = '#2C2C2E' if key == 'dark' else '#E5E5EA'
        bar = '#48484A' if key == 'dark' else '#D1D1D6'
        with box('rz-theme-opt__frame', 'span').style(f'background: {background}'):
            box('', 'span').style(f'width: 30px; background: {side}')
            with box('', 'span').style('flex-grow: 1; display: flex; flex-direction: column; gap: 6px; '
                                       'padding: 12px 10px'):
                box('', 'span').style(f'height: 8px; width: 60%; border-radius: 4px; background: {bar}')
                box('', 'span').style('height: 16px; border-radius: 5px; background: #0071E3')

    def _set_theme(self, key: str) -> None:
        self.shell.set_theme(key)
        self.content.refresh()

    def _set_text_size(self, value: str) -> None:
        profiles.update_preferences(self.user_id, text_size=value)
        for size in ('large', 'larger'):
            theme.set_body_class(f'rz-text-{size}', size == value)

    def _set_reduce(self, value: bool) -> None:
        profiles.update_preferences(self.user_id, reduce_motion=value)
        theme.set_body_class('rz-reduce', value)
        toast('Animations turned off' if value else 'Animations turned on')

    # Privacy

    def _privacy(self) -> None:
        user = self.shell.user
        text('Privacy', 'rz-h2', 'h2').style('padding: 0 4px')
        with box('rz-group'):
            for title, note in (
                    ('Where your data is kept', 'In Rukh’s own database and data folder on the computer that runs it. '
                     'Identity documents are tracked by date only, never uploaded.'),
                    ('Outside services', 'Only Ask Rukh and the Interview Room, only when a cloud model is set up and '
                     'Local Only is off, and only after personal details are removed. If you turn on voice, your '
                     'recordings are written down by Groq or Google Gemini and never saved.'),
                    ('Guest sessions', 'Deleted automatically after 24 hours.'),
                    ('Your control', 'Export or delete everything in Your Data.')):
                with box('rz-group__row'), box('rz-col rz-gap-2'):
                    text(title)
                    text(note, 'rz-caption')
        with box('rz-group'), ui.element('button').classes('rz-item').props('type=button').style(
                'border: none; background: transparent; width: 100%; font-size: 14px; min-height: 48px; '
                'padding: 0 16px').on('click', lambda: self.notice.open()):
            text('Privacy Notice', 'rz-grow').style('text-align: left')
            icon('chevron', 13, 2.4, 'rz-muted')
        text('Ask Rukh and the Interview Room', 'rz-h2', 'h2').style('padding: 8px 4px 0 4px')
        with box('rz-group'):
            for key, title, note, value, disabled in (
                    ('local', 'Local Only', 'Ask Rukh answers and Interview Room questions come only from Rukh’s own '
                     'information and any model on this computer. Nothing is sent to cloud services.',
                     user.ai_local_only, False),
                    ('redact', 'Remove personal details', 'Names, email addresses, phone and CNIC numbers and '
                     'profile links are removed before a question or an answer reaches a cloud model. Always on.',
                     True, True),
                    ('profile', 'Use my results in answers', 'Lets Ask Rukh use your matches, skills, roadmap and '
                     'ATS results as sources.', user.ai_use_profile, False),
                    ('history', 'Save chat history', 'Keeps your chats for 30 days so you can come back to them.',
                     user.chat_history, False),
                    ('voice', 'Talk to Rukh with your voice', f'Speak in English. Your recording is sent to '
                     f'{voice.service_name()} to be written down, then treated like a typed question. Rukh never '
                     'saves recordings. Off while Local Only is on.', user.ai_voice, False)):
                with box('rz-group__row'):
                    with box('rz-col rz-gap-2 rz-grow'):
                        text(title).props(f'id=rz-ai-{key}')
                        text(note, 'rz-caption')
                    Switch(value, self._ai_handler(key), labelledby=f'rz-ai-{key}', disabled=disabled)
            with box('rz-group__row rz-row--wrap'):
                with box('rz-col rz-gap-2 rz-grow').style('flex: 1 1 260px'):
                    text('Rukh’s voice').props('id=rz-ai-gender')
                    text('Rukh reads its English answers aloud in this voice. Voices come from your device, so they '
                         'sound different on each browser.', 'rz-caption')
                Segmented((('female', 'Female'), ('male', 'Male')), user.voice_gender
                          if user.voice_gender in profiles.VOICE_GENDERS else 'female', self._set_voice_gender,
                          label='Rukh’s voice', role='radiogroup').element.style('width: 180px').mark('voice-gender')
            with box('rz-group__row'):
                with box('rz-col rz-gap-2 rz-grow'):
                    text('Delete chat history')
                    count = len(assistant_service.list_threads(self.user_id))
                    text(f'{count} saved chat{"s" if count != 1 else ""}.', 'rz-caption')
                delete = button('Delete Chats…', lambda: self.chat_confirm.open(), variant='danger-text', size='sm')
                delete.set_disabled(count == 0)

    def _ai_handler(self, key: str) -> Callable[[bool], None]:
        return lambda value: self._set_ai(key, value)

    def _set_ai(self, key: str, value: bool) -> None:
        if key == 'local':
            profiles.update_ai(self.user_id, local_only=value)
            toast('Only local AI from now on' if value else 'Cloud models allowed, with personal details removed')
        elif key == 'profile':
            profiles.update_ai(self.user_id, use_profile=value)
            toast('Ask Rukh can use your results' if value else 'Ask Rukh will not use your results')
        elif key == 'history':
            profiles.update_ai(self.user_id, chat_history=value)
            toast('New chats will be saved for 30 days' if value else 'New chats will not be saved')
        elif key == 'voice':
            profiles.update_ai(self.user_id, voice=value)
            toast('Voice is on. Use Talk to Rukh on any page' if value else 'Voice is off. You can still type')
        if hasattr(self.shell, 'voice'):
            self.shell.voice.refresh()

    def _set_voice_gender(self, value: str) -> None:
        profiles.update_ai(self.user_id, voice_gender=value)
        toast(f'Rukh will speak with a {value} voice')
        if hasattr(self.shell, 'voice'):
            self.shell.voice.refresh()

    def _delete_chats(self) -> None:
        removed = assistant_service.delete_all(self.user_id)
        self.chat_confirm.close()
        toast(f'Deleted {removed} chat{"s" if removed != 1 else ""}')
        self.content.refresh()

    # Data

    def _data(self) -> None:
        text('Your Data', 'rz-h2', 'h2').style('padding: 0 4px')
        with box('rz-group'):
            with box('rz-group__row'):
                with box('rz-col rz-gap-2 rz-grow'):
                    text('Export my data')
                    text('Download everything Rukh keeps about you, including your resume, checks, letters, '
                         'interview answers and chats, as a JSON file.', 'rz-caption')
                button('Export', self._export, variant='secondary', size='sm')
            if self.shell.user.is_admin:
                # An administrator account is removed by another administrator, never from its own Settings.
                return
            with box('rz-group__row'):
                with box('rz-col rz-gap-2 rz-grow'):
                    text('Delete account')
                    text('Permanently removes your account and everything in it.', 'rz-caption')
                button('Delete Account…', lambda: self.confirm.open(), variant='danger-text', size='sm')

    def _export(self) -> None:
        data = account.export_data(self.user_id)
        payload = json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8')
        ui.download.content(payload, 'rukh-data.json', 'application/json')
        toast('Your data is downloading as rukh-data.json')

    def _delete(self) -> None:
        if self.shell.signed_out():
            return
        if self.shell.user.is_admin:
            self.confirm.close()
            error_toast('An administrator account cannot be deleted from Settings.')
            return
        auth.delete_user(self.user_id)
        session.sign_out()
        self.confirm.close()
        ui.navigate.to('/signin')

    # Dialogs

    def _dialogs(self) -> None:
        with ui.dialog() as self.notice, box('rz-sheet'):
            text('Privacy Notice', 'rz-sheet__title', 'h2')
            bullets(PRIVACY_NOTICE)
            with box('rz-sheet__actions'):
                button('Done', self.notice.close)

        with ui.dialog() as self.confirm, box('rz-sheet rz-sheet--small').props('role=alertdialog'):
            logo('md', animate=False)
            text('Delete your account?', '', 'h2').style('font-size: 15px; font-weight: 700; margin-top: 6px')
            text('This removes your profile, results, resume, letters, interviews, applications, scholarships, '
                 'documents and uploaded files, and chats. You can’t undo this.', 'rz-note', 'p')
            with box().style('display: grid; grid-template-columns: 1fr 1fr; gap: 8px; width: 100%; margin-top: 12px'):
                button('Cancel', self.confirm.close, variant='secondary', size='sm')
                button('Delete', self._delete, variant='danger', size='sm').mark('confirm-delete')

        with ui.dialog() as self.chat_confirm, box('rz-sheet rz-sheet--small').props('role=alertdialog'):
            logo('md', animate=False)
            text('Delete all chats?', '', 'h2').style('font-size: 15px; font-weight: 700; margin-top: 6px')
            text('Every saved conversation with Ask Rukh is removed. You can’t undo this.', 'rz-note', 'p')
            with box().style('display: grid; grid-template-columns: 1fr 1fr; gap: 8px; width: 100%; margin-top: 12px'):
                button('Cancel', self.chat_confirm.close, variant='secondary', size='sm')
                button('Delete', self._delete_chats, variant='danger', size='sm').mark('confirm-delete-chats')

        with ui.dialog() as self.password_dialog, box('rz-sheet'):
            text('Change Password', 'rz-sheet__title', 'h2')
            with box('rz-col rz-gap-6'):
                text('Current password', 'rz-label', 'label').props('for=rz-p-old')
                self.p_old = field(password=True).props('for=rz-p-old autocomplete=current-password').mark('pw-old')
            with box('rz-col rz-gap-6'):
                text('New password', 'rz-label', 'label').props('for=rz-p-new')
                self.p_new = field(password=True).props('for=rz-p-new autocomplete=new-password').mark('pw-new')
            text(f'Use at least {auth.MIN_PASSWORD} characters.', 'rz-caption')
            self.p_msg = box('rz-col')
            with box('rz-sheet__actions'):
                button('Cancel', self.password_dialog.close, variant='secondary')
                button('Change Password', self._change_password).mark('pw-save')

    def _open_password(self) -> None:
        self.p_old.value = ''
        self.p_new.value = ''
        self.p_msg.clear()
        self.password_dialog.open()

    async def _change_password(self) -> None:
        try:
            key = await run.io_bound(auth.change_password, self.user_id, self.p_old.value or '',
                                     self.p_new.value or '')
        except auth.AuthError as error:
            self.p_msg.clear()
            with self.p_msg:
                alert(str(error))
            return
        if key is None:
            return
        session.renew_key(key)
        if self.shell.user.email == account.owner_email():
            account.forget_admin_details()  # the saved starting password no longer works
        self.password_dialog.close()
        toast('Password changed. Rukh signed you out on every other device.')


def page(shell: AppShell, section: str = 'account') -> None:
    if section == 'about':
        # About used to be a Settings section; send old links to Help and About.
        ui.navigate.to('/help')
        return
    SettingsPage(shell, section).build()
