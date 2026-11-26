"""The owner's administrator account, profile photos, the Home profile banner, the Documents sections and the team on
the About page."""

from __future__ import annotations

import io

import pytest
from nicegui import ui
from nicegui.elements.upload_files import SmallFileUpload
from nicegui.testing import User

from rukh.config import get_settings, reset_settings
from rukh.services import account, auth, photos, vault
from rukh.services.demo import demo_photo, sample_pdf
from test_ui import sign_in_demo

pytestmark = pytest.mark.usefixtures('db')


def _png(width: int, height: int) -> bytes:
    from PIL import Image

    out = io.BytesIO()
    Image.new('RGB', (width, height), (200, 210, 220)).save(out, 'PNG')
    return out.getvalue()


async def _upload(user: User, marker: str, name: str, data: bytes, media: str = 'image/png') -> None:
    button = next(iter(user.find(marker=marker).elements))
    picker = next(e for e in button.parent_slot.children if isinstance(e, ui.upload))  # type: ignore[union-attr]
    await picker.handle_uploads([SmallFileUpload(name, media, data)])


async def _sign_in_admin(user: User) -> None:
    account.prepare_database()
    account.create_demo_account('demo-password-1')
    account.setup_owner('owner password 1')
    await user.open('/signin')
    user.find(marker='email').type('muazrajput84@gmail.com')
    user.find(marker='password').type('owner password 1').trigger('keydown.enter')
    await user.should_see('Needs attention')


# Administrators


async def test_administrators_skip_the_student_questions_and_cannot_delete_themselves(user: User) -> None:
    await _sign_in_admin(user)
    await user.open('/welcome')
    await user.should_see('Needs attention')
    await user.open('/settings?section=account')
    await user.should_see('Administrator')
    await user.should_not_see('Your Plan')
    await user.should_not_see(marker='semester')
    await user.open('/settings?section=data')
    await user.should_see('Export my data')
    await user.should_not_see('Delete Account…')


async def test_an_administrator_without_a_fixed_password_can_change_it(user: User) -> None:
    account.prepare_database()
    account.setup_owner('first-admin-pass-1')
    await user.open('/signin')
    user.find(marker='email').type('muazrajput84@gmail.com')
    user.find(marker='password').type('first-admin-pass-1').trigger('keydown.enter')
    await user.should_see('Needs attention')
    await user.open('/settings?section=account')
    user.find('Change Password…').click()
    await user.should_see('Change Password')
    user.find(marker='pw-old').type('first-admin-pass-1')
    user.find(marker='pw-new').type('my own admin pass 7')
    user.find(marker='pw-save').click()
    await user.should_see('Password changed')
    assert auth.authenticate('muazrajput84@gmail.com', 'my own admin pass 7').is_admin


async def test_a_password_fixed_in_env_is_shown_as_fixed(user: User, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('RUKH_ADMIN_PASSWORD', 'fixed-admin-pass-1')
    reset_settings()
    account.prepare_database()
    account.apply_fixed_accounts()
    await user.open('/signin')
    user.find(marker='email').type('muazrajput84@gmail.com')
    user.find(marker='password').type('fixed-admin-pass-1').trigger('keydown.enter')
    await user.should_see('Needs attention')
    await user.open('/settings?section=account')
    await user.should_see(marker='fixed-password')
    await user.should_not_see('Change Password…')


async def test_students_keep_their_plan_and_delete_account(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/settings?section=account')
    await user.should_see('Your Plan')
    await user.open('/settings?section=data')
    await user.should_see('Delete Account…')


# Photos


def test_photos_are_checked_and_shown_as_small_copies() -> None:
    user = auth.create_account('Sara Ahmed', 'sara.ahmed@example.com', 'a long password 1', adult=True, terms=True)
    assert user.id is not None
    assert photos.photo_url(user.id) is None
    with pytest.raises(vault.VaultError, match='could not read this photo'):
        vault.add_file(user.id, 'photo', 'photo.png', b'\x89PNG\r\n\x1a\nnot really a picture')
    with pytest.raises(vault.VaultError, match='JPG or PNG photo'):
        vault.add_file(user.id, 'photo', 'photo.pdf', sample_pdf('Photo'))
    vault.add_file(user.id, 'photo', 'me.png', _png(800, 600))
    url = photos.photo_url(user.id, 96)
    assert url is not None and url.startswith('data:image/jpeg;base64,')
    assert photos.photo_url(user.id, 256) != url  # each size is its own square copy
    vault.delete_item_files(user.id, 'photo')
    assert photos.photo_url(user.id) is None


def test_a_photo_claiming_a_huge_size_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    user = auth.create_guest()
    assert user.id is not None
    monkeypatch.setattr(photos, 'MAX_PIXELS', 1000)
    with pytest.raises(vault.VaultError, match='too large'):
        vault.add_file(user.id, 'photo', 'big.png', _png(100, 100))


async def test_profile_photo_and_headline(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/profile')
    await user.should_see(marker='profile-photo')
    await user.should_see(marker='side-photo')
    user.find(marker='photo-remove').click()
    await user.should_see('Photo removed')
    await user.should_not_see(marker='profile-photo')
    await _upload(user, 'photo-pick', 'new-photo.png', _png(300, 300))
    await user.should_see('Photo saved')
    await user.should_see(marker='profile-photo')
    user.find(marker='edit-details').click()
    await user.should_see('Aspiring AI Engineer')
    user.find(marker='detail-headline').clear().type('Machine learning graduate')
    user.find('Save').click()
    await user.should_see('Details saved')
    await user.open('/')
    await user.should_see('Machine learning graduate')


# Home


async def test_home_shows_whose_profile_is_open(user: User) -> None:
    await sign_in_demo(user)
    await user.should_see(marker='home-photo')
    await user.should_see('Muaz Rajput')
    await user.should_see('Aspiring AI Engineer')
    await user.should_see('BS Computer Science · University of Southern Punjab, Multan')
    await user.should_see('Target career')
    await user.should_see('A job and study abroad')
    await user.should_see(marker='home-edit-profile')


async def test_a_guest_home_has_no_name_or_photo(user: User) -> None:
    account.prepare_database()
    await user.open('/signin')
    user.find('Continue as Guest').click()
    await user.should_see('Welcome to Rukh')
    await user.open('/')
    await user.should_see(marker='home-profile')
    await user.should_see('Guest session')
    await user.should_not_see(marker='home-photo')


# Documents


def test_domicile_is_tracked_by_status_only() -> None:
    user = auth.create_guest()
    assert user.id is not None
    with pytest.raises(vault.VaultError, match='tracked by date only'):
        vault.add_file(user.id, 'domicile', 'domicile.pdf', sample_pdf('Domicile'))
    vault.set_identity(user.id, 'domicile', True, vault.month_end(2030, 1))
    row = vault.overview(user.id).row('domicile')
    assert row is not None and row.status == 'ready' and row.expires_on is None and row.detail == 'You have it'


async def test_awards_and_other_extras_take_several_files(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/documents')
    await user.should_see('Certificates, awards and research')
    await _upload(user, 'extra-add-awards', 'Hackathon-winner.pdf', sample_pdf('Award'), 'application/pdf')
    await user.should_see('Hackathon-winner.pdf added to Awards')
    await _upload(user, 'extra-add-awards', 'Merit-award.pdf', sample_pdf('Award'), 'application/pdf')
    await user.should_see('Merit-award.pdf')
    await user.should_see('Hackathon-winner.pdf')
    user.find(marker='doc-jump-extras').click()


async def test_the_documents_photo_is_the_profile_photo(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/documents')
    await user.should_see('Photo.jpg')
    row = next(iter(user.find(marker='doc-row-photo').elements))
    assert any(isinstance(e, ui.image) for e in row.descendants())


# About


async def test_the_team_has_photos_and_links(user: User) -> None:
    account.prepare_database()
    await user.open('/about')
    await user.should_see('Three founders, one direction.')
    images = {str(e.props.get('src')): str(e.props.get('alt')) for e in user.client.layout.descendants()
              if e.tag == 'img' and 'src' in e.props}
    assert images.get('/rukh-static/team/muaz.jpg') == 'Muhammad Muaz'
    assert images.get('/rukh-static/team/rafay.jpg') == 'Muhammad Rafay'
    await user.should_not_see('rafayrafay626@gmail.com')
    await user.should_not_see('huzaifamajid999@gmail.com')
    links = {str(getattr(e, 'props', {}).get('href')) for e in user.client.layout.descendants()}
    assert 'https://www.linkedin.com/in/muazrajput84/' in links
    assert 'https://github.com/muazrajput84' in links


def test_an_empty_value_in_env_keeps_the_shipped_link(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('RUKH_LINKEDIN_MUAZ', '')
    reset_settings()
    try:
        assert get_settings().linkedin_muaz == 'https://www.linkedin.com/in/muazrajput84/'
    finally:
        monkeypatch.delenv('RUKH_LINKEDIN_MUAZ')
        reset_settings()


def test_the_demo_student_has_a_real_photo() -> None:
    account.prepare_database()
    student = account.create_demo_account('demo-password-1')
    assert student.id is not None
    assert photos.photo_url(student.id) is not None
    assert len(demo_photo()) > 10_000
