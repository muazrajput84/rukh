"""Study Abroad: scholarship fit, saving and tracking, the document checklist, file checks, and both pages."""

from __future__ import annotations

import dataclasses
from datetime import date
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.elements.upload_files import SmallFileUpload
from nicegui.testing import User
from sqlmodel import col, select

from rukh.db.engine import session_scope
from rukh.db.models import UsageEvent
from rukh.db.models import User as Account
from rukh.services import account, auth, scholarships, vault
from rukh.services.demo import demo_photo, sample_pdf, sample_png
from test_ui import sign_in_demo

TODAY = date.today()
PDF = b'%PDF-1.4\n1 0 obj << >> endobj\ntrailer << >>\n%%EOF\n'


def details(**changes: object) -> scholarships.Details:
    """A final-year computing student with no English test yet, finishing next year."""
    base = scholarships.Details(
        degree='BS Computer Science', stage='studying', graduation_year=TODAY.year + 1, cgpa=3.4, cgpa_scale=4.0,
        field='computing', target_level='master', english_test='none', english_score='', english_date=None,
        has_gre=False, birth_year=TODAY.year - 22, experience_years=0.0, show_women_only=False, regions=(),
        name_passport='', name_documents='', saved=True)
    return dataclasses.replace(base, **changes)  # type: ignore[arg-type]


def fit(key: str, d: scholarships.Details) -> scholarships.Fit:
    programme = scholarships.get(key)
    assert programme is not None, key
    return scholarships.evaluate(programme, d)


def check(f: scholarships.Fit, key: str) -> scholarships.Check:
    return next(c for c in f.checks if c.key == key)


def new_user(email: str = 'sana.ali@example.com') -> int:
    account.prepare_database()
    user = auth.create_account('Sana Ali', email, 'a-good-password-1', adult=True, terms=True)
    assert user.id is not None
    return user.id


def usage(kind: str) -> int:
    with session_scope() as session:
        return len(session.exec(select(UsageEvent).where(col(UsageEvent.kind) == kind)).all())


# Fit against the published rules


def test_every_programme_has_six_checks_and_a_known_status() -> None:
    d = details()
    for programme in scholarships.programmes():
        result = scholarships.evaluate(programme, d)
        assert result.status in ('yes', 'nearly', 'not', 'women')
        assert [c.key for c in result.checks if c.key not in ('subject', 'cgpa')] == [
            'nationality', 'stage', 'english', 'tests', 'age', 'experience']
        assert all(c.status in ('ok', 'todo', 'no', 'unknown') and c.text for c in result.checks)
        assert result.reason


def test_english_test_turns_nearly_into_yes() -> None:
    without = fit('erasmus-mundus', details())
    assert without.status == 'nearly' and without.label == 'Nearly'
    assert check(without, 'english').status == 'todo'
    assert 'English test' in without.reason
    with_ielts = fit('erasmus-mundus', details(english_test='ielts', english_score='7.0',
                                               english_date=date(TODAY.year, 1, 15)))
    assert with_ielts.status == 'yes' and with_ielts.label == 'You can apply'
    assert check(with_ielts, 'english').text == 'Your IELTS Academic result counts.'


def test_english_result_older_than_two_years_at_the_start_needs_a_new_test() -> None:
    old = details(english_test='toefl', english_score='95', english_date=date(TODAY.year - 2, 1, 10))
    result = fit('erasmus-mundus', old)
    assert result.status == 'nearly'
    assert 'over two years old' in check(result, 'english').text


def test_age_limits_by_level_and_by_year_of_birth() -> None:
    graduate = {'stage': 'graduated', 'graduation_year': TODAY.year - 1}
    young = fit('turkiye-burslari', details(birth_year=TODAY.year - 24, **graduate))
    assert check(young, 'age').status == 'ok' and young.status == 'yes'
    old = fit('turkiye-burslari', details(birth_year=TODAY.year - 36, **graduate))
    assert check(old, 'age').status == 'no' and old.status == 'not'
    assert old.reason == 'Up to age 29 for this level.'
    phd = fit('turkiye-burslari', details(birth_year=TODAY.year - 33, target_level='phd', **graduate))
    assert check(phd, 'age').status == 'ok'
    born_early = fit('mext', details(birth_year=1990))
    assert check(born_early, 'age').status == 'no' and 'born in 1992 or later' in born_early.reason
    unknown = fit('turkiye-burslari', details(birth_year=None))
    assert check(unknown, 'age').status == 'unknown'
    assert unknown.status == 'yes' and 'year of birth' in unknown.reason


def test_work_experience_and_final_year_rules() -> None:
    student = fit('chevening', details())
    assert student.status == 'not'
    assert check(student, 'stage').status == 'todo' and check(student, 'experience').status == 'no'
    fresh = fit('chevening', details(stage='graduated', graduation_year=TODAY.year - 1))
    assert fresh.status == 'not' and fresh.reason == 'Needs 2 years of work experience.'
    worked = fit('chevening', details(stage='graduated', graduation_year=TODAY.year - 3, experience_years=3))
    assert worked.status == 'yes'
    final_year_only = fit('study-in-saudi', details())
    assert final_year_only.status == 'nearly' and final_year_only.label == 'After you graduate'
    open_to_final_year = fit('erasmus-mundus', details(english_test='ielts', english_date=TODAY))
    assert check(open_to_final_year, 'stage').status == 'ok'


def test_degree_stage_rules_for_bachelor_and_research_programmes() -> None:
    bachelor = fit('uoft-lester-b-pearson', details())
    assert bachelor.status == 'not' and bachelor.label == 'Bachelor’s only'
    research = fit('swiss-excellence', details())
    assert research.status == 'not' and check(research, 'stage').status == 'no'
    after_master = fit('swiss-excellence', details(stage='master', graduation_year=TODAY.year - 1,
                                                   birth_year=1996))
    assert check(after_master, 'stage').status == 'ok'


def test_other_tests_gre_and_entry_tests() -> None:
    no_gre = fit('fulbright', details())
    assert no_gre.status == 'nearly' and check(no_gre, 'tests').status == 'todo'
    with_gre = fit('fulbright', details(has_gre=True))
    assert check(with_gre, 'tests').status == 'ok'
    hat = fit('stipendium-hungaricum', details())
    assert hat.status == 'yes'
    assert check(hat, 'tests').status == 'unknown'
    assert 'Also asks for HAT or USAT' in hat.reason
    subject = fit('ictp-postgraduate-diploma', details())
    assert subject.status == 'not' and check(subject, 'subject').status == 'no'


def test_women_only_programmes_count_as_not_yet_unless_chosen() -> None:
    hidden = fit('aauw-international-fellowships', details())
    assert hidden.status == 'women' and hidden.label == 'For women'
    assert scholarships.fit_group(hidden) == 'not'
    assert scholarships.counts({'a': hidden}) == {'yes': 0, 'nearly': 0, 'not': 1}
    shown = fit('aauw-international-fellowships', details(show_women_only=True))
    assert shown.status != 'women'


def test_browse_filters_and_counts() -> None:
    d = details()
    fit_map = {p.key: scholarships.evaluate(p, d) for p in scholarships.programmes()}
    shown, tally = scholarships.browse(fit_map)
    assert tally['all'] == len(scholarships.programmes()) == len(shown)
    assert tally['yes'] + tally['nearly'] + tally['not'] == tally['all']
    order = [scholarships.FIT_ORDER[scholarships.fit_group(fit_map[p.key])] for p in shown]
    assert order == sorted(order)
    found, _ = scholarships.browse(fit_map, query='hungary')
    assert [p.key for p in found] == ['stipendium-hungaricum']
    by_provider, _ = scholarships.browse(fit_map, query='usefp')
    assert 'fulbright' in {p.key for p in by_provider}
    short, _ = scholarships.browse(fit_map, level='short')
    assert 'erasmus-icm' in {p.key for p in short}
    assert all(set(p.levels) & {'short', 'fellowship', 'exchange'} for p in short)
    asia, _ = scholarships.browse(fit_map, region='Asia')
    assert asia and all(p.region == 'Asia' for p in asia)
    yes, tally = scholarships.browse(fit_map, fit='yes')
    assert len(yes) == tally['yes'] and all(fit_map[p.key].status == 'yes' for p in yes)
    saved, _ = scholarships.browse(fit_map, saved_keys={'chevening'})
    assert [p.key for p in saved] == ['chevening']
    assert [k for k, _ in scholarships.level_filters()] == ['master', 'phd', 'short', 'bachelor']


def test_opening_months_are_usual_months_only() -> None:
    erasmus = scholarships.get('erasmus-mundus')
    assert erasmus is not None
    assert scholarships.opens_label(erasmus, date(2026, 10, 2)) == 'Usually open now'
    assert scholarships.opens_label(erasmus, date(2026, 4, 2)) == 'Usually opens in October'
    rolling = scholarships.get('erasmus-icm')
    assert rolling is not None and scholarships.opens_label(rolling) == 'Set by each university'


# Saving, status and details


def test_saving_and_tracking_a_programme(db: None) -> None:
    user_id = new_user()
    assert scholarships.saved(user_id) == {}
    scholarships.set_status(user_id, 'erasmus-mundus', 'saved')
    scholarships.set_status(user_id, 'chevening', 'preparing')
    scholarships.set_status(user_id, 'chevening', 'applied')
    saved = scholarships.saved(user_id)
    assert {k: s.status for k, s in saved.items()} == {'erasmus-mundus': 'saved', 'chevening': 'applied'}
    assert scholarships.in_progress(saved) == 1
    window = scholarships.next_window(user_id, date(2026, 4, 1))
    assert window is not None and window[0].key == 'erasmus-mundus'  # applied ones are left out
    scholarships.set_status(user_id, 'erasmus-mundus', None)
    assert list(scholarships.saved(user_id)) == ['chevening']
    with pytest.raises(ValueError):
        scholarships.set_status(user_id, 'not-a-programme', 'saved')
    with pytest.raises(ValueError):
        scholarships.set_status(user_id, 'chevening', 'won')
    exported = scholarships.export(user_id)
    assert exported['saved_scholarships'][0]['status'] == 'Applied'
    assert exported['study_details'] is None  # nothing saved yet, so nothing inferred is exported


def test_study_details_are_checked(db: None) -> None:
    user_id = new_user()
    with pytest.raises(ValueError, match=r'between 0 and 4\.00'):
        scholarships.save_details(user_id, cgpa=4.5)
    with pytest.raises(ValueError, match='18 or older'):
        scholarships.save_details(user_id, birth_year=TODAY.year - 15)
    with pytest.raises(ValueError, match='test date'):
        scholarships.save_details(user_id, english_test='ielts', english_date='not a date')
    with pytest.raises(ValueError):
        scholarships.save_details(user_id, password='x')
    d = scholarships.save_details(user_id, cgpa=4.5, cgpa_scale=5.0, english_test='ielts', english_score='7.5',
                                  english_date=TODAY.isoformat(), birth_year=2003, experience_years=1.5)
    assert d.cgpa == 4.5 and d.english_date == TODAY and d.saved
    cleared = scholarships.save_details(user_id, english_test='none')
    assert cleared.english_score == '' and cleared.english_date is None
    assert ('Work experience', '1.5 years') in scholarships.summary(cleared)
    assert scholarships.export(user_id)['study_details']['birth_year'] == 2003


# Document checklist


def test_checklist_statuses_for_a_new_account(db: None) -> None:
    user_id = new_user()
    view = vault.overview(user_id)
    assert view.total == 15 and view.ready == 0
    statuses = {r.key: r.status for r in (*view.application, *view.identity)}
    assert statuses['transcripts'] == 'missing' and statuses['domicile'] == 'missing'
    assert [s.key for s, _ in view.sections()] == ['personal', 'education', 'english', 'application', 'extras']
    assert [r.key for r in view.sections()[0][1]] == ['photo', 'cnic', 'passport', 'domicile', 'medical']
    assert statuses['sop'] == 'not-started' and statuses['references'] == 'missing'
    assert statuses['passport'] == 'missing' and statuses['medical'] == 'not-yet'
    assert vault.doc_status(view, 'form') == ('Fill online', '')
    assert vault.doc_status(view, 'later') == ('Later', '')
    assert vault.doc_status(view, 'sop')[0] == 'Write it'
    assert vault.doc_status(view, 'transcripts') == ('Missing', 'red')


def test_identity_documents_by_expiry_date_only(db: None) -> None:
    user_id = new_user()
    scholarships.save_details(user_id, stage='graduated', graduation_year=TODAY.year - 1)
    vault.set_identity(user_id, 'cnic', True, vault.month_end(TODAY.year + 6, 8))
    vault.set_identity(user_id, 'passport', True, vault.month_end(TODAY.year + 1, 3))
    view = vault.overview(user_id)
    rows = {r.key: r for r in view.identity}
    assert rows['cnic'].status == 'ready' and rows['cnic'].detail == f'Valid until August {TODAY.year + 6}'
    assert rows['passport'].status == 'renew' and rows['passport'].ready
    assert any(c.tone == 'warn' and c.title == 'Passport ends before a two-year course' for c in view.checks)
    vault.set_identity(user_id, 'passport', True, date(TODAY.year - 1, 1, 31))
    assert vault.overview(user_id).row('passport').status == 'expired'  # type: ignore[union-attr]
    vault.set_identity(user_id, 'passport', False, date(2030, 1, 31))
    passport = vault.overview(user_id).row('passport')
    assert passport is not None and passport.status == 'missing' and passport.expires_on is None
    with pytest.raises(vault.VaultError):
        vault.set_identity(user_id, 'transcripts', True, None)
    exported = vault.export(user_id)
    cnic = next(r for r in exported['identity_documents'] if r['document'] == 'CNIC')
    assert cnic == {'document': 'CNIC', 'status': 'Ready', 'expires': f'{TODAY.year + 6}-08'}


def test_checks_compare_names_and_english_validity(db: None) -> None:
    user_id = new_user()
    titles = {c.title: c.tone for c in vault.overview(user_id).checks}
    assert titles['Compare the names on your documents'] == 'info'
    scholarships.save_details(user_id, name_passport='Muhammad Ali', name_documents='Muhammad  ALI')
    assert {c.title: c.tone for c in vault.overview(user_id).checks}['Same name on your documents'] == 'ok'
    scholarships.save_details(user_id, name_documents='Muhammed Ali', english_test='ielts', english_score='7',
                              english_date=date(TODAY.year - 2, 1, 5))
    view = vault.overview(user_id)
    tones = {c.title: c.tone for c in view.checks}
    assert tones['Name spelling differs'] == 'warn'
    assert tones['English result will expire'] == 'warn'
    assert view.warnings == 2
    assert view.row('english').status == 'ready'  # type: ignore[union-attr]


def test_files_make_items_ready_and_count_for_saved_programmes(db: None) -> None:
    user_id = new_user()
    scholarships.set_status(user_id, 'erasmus-mundus', 'saved')
    for key in ('cv', 'transcripts', 'degree'):
        vault.add_file(user_id, key, f'{key}.pdf', PDF)
    vault.set_identity(user_id, 'passport', True, None)
    view = vault.overview(user_id)
    assert view.ready == 4 and view.percent == round(400 / 15)
    [(programme, done, total, missing)] = vault.by_scholarship(user_id, view)
    assert programme.key == 'erasmus-mundus' and (done, total) == (4, 7)
    assert missing == ['Motivation letter', 'English test result', 'Two reference letters']
    assert vault.needed_by(user_id)['motivation'] == ['Erasmus Mundus Joint Masters']
    assert vault.names_list(missing) == 'motivation letter, English test result and two reference letters'


def test_file_checks(db: None) -> None:
    user_id = new_user()
    with pytest.raises(vault.VaultError, match='PDF, JPG or PNG'):
        vault.add_file(user_id, 'transcripts', 'transcripts.docx', b'PK\x03\x04data')
    with pytest.raises(vault.VaultError, match='not a readable PDF'):
        vault.add_file(user_id, 'transcripts', 'transcripts.pdf', sample_png())
    with pytest.raises(vault.VaultError, match='not a readable PNG'):
        vault.add_file(user_id, 'photo', 'photo.png', PDF)
    with pytest.raises(vault.VaultError, match='not a readable JPG'):
        vault.add_file(user_id, 'photo', 'photo.jpg', PDF)
    with pytest.raises(vault.VaultError, match='up to 10 MB'):
        vault.add_file(user_id, 'transcripts', 'big.pdf', b'%PDF' + b'0' * vault.MAX_BYTES)
    with pytest.raises(vault.VaultError, match='empty'):
        vault.add_file(user_id, 'transcripts', 'empty.pdf', b'')
    for key in ('passport', 'cnic', 'medical'):
        with pytest.raises(vault.VaultError, match='Identity documents are tracked by date only'):
            vault.add_file(user_id, key, 'scan.pdf', PDF)
    assert vault.file_list(user_id) == []
    with pytest.raises(vault.VaultError, match='could not read this photo'):
        vault.add_file(user_id, 'photo', 'photo.jpg', b'\xff\xd8\xff\xe0jpeg')
    with pytest.raises(vault.VaultError, match='JPG or PNG photo'):
        vault.add_file(user_id, 'photo', 'photo.pdf', PDF)
    info = vault.add_file(user_id, 'photo', '../../My Photo!.jpg', demo_photo())
    assert info.filename == 'My Photo.jpg'


def test_replacing_reading_and_deleting_files(db: None, fresh_database: Path) -> None:
    user_id = new_user()
    other = new_user('bilal.ahmed@example.com')
    folder = fresh_database / 'var' / 'vault' / str(user_id)
    first = vault.add_file(user_id, 'transcripts', 'old.pdf', PDF)
    second = vault.add_file(user_id, 'transcripts', 'new.pdf', sample_pdf('Transcripts'))
    assert len(list(folder.iterdir())) == 1  # the old file is replaced, not kept
    with pytest.raises(vault.VaultError):
        vault.read_file(user_id, first.id)
    name, data, media = vault.read_file(user_id, second.id)
    assert name == 'new.pdf' and data.startswith(b'%PDF') and media == 'application/pdf'
    with pytest.raises(vault.VaultError):
        vault.read_file(other, second.id)
    vault.add_file(user_id, 'certificates', 'one.pdf', PDF)
    vault.add_file(user_id, 'certificates', 'two.png', sample_png())
    extras = vault.overview(user_id).row('certificates')
    assert extras is not None and len(extras.files) == 2 and extras.detail == '2 files'
    with pytest.raises(vault.VaultError):
        vault.delete_file(other, second.id)
    vault.delete_file(user_id, second.id)
    assert vault.overview(user_id).row('transcripts').status == 'missing'  # type: ignore[union-attr]
    exported = vault.export(user_id)
    assert {f['filename'] for f in exported['files']} == {'one.pdf', 'two.png'}
    assert all(set(f) == {'document', 'filename', 'size_bytes', 'uploaded_at'} for f in exported['files'])


def test_deleting_an_account_deletes_its_files(db: None, fresh_database: Path) -> None:
    user_id = new_user()
    other = new_user('bilal.ahmed@example.com')
    vault.add_file(user_id, 'cv', 'cv.pdf', PDF)
    vault.add_file(other, 'cv', 'cv.pdf', PDF)
    folder = fresh_database / 'var' / 'vault' / str(user_id)
    assert folder.exists()
    auth.delete_user(user_id)
    assert not folder.exists()
    assert (fresh_database / 'var' / 'vault' / str(other)).exists()
    assert vault.file_list(user_id) == []


# Pages


def demo_id() -> int:
    with session_scope() as session:
        user_id = session.exec(select(Account.id).where(Account.email == account.DEMO_EMAIL)).one()
    assert user_id is not None
    return user_id


async def test_scholarship_page_shows_the_fit_and_tracks(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/scholarships?key=erasmus-mundus')
    await user.should_see('Can I apply now?')
    await user.should_see('Erasmus Mundus Joint Masters')
    await user.should_see('Needs an English test result. Book a test date.')
    await user.should_see('Programmes we checked but do not list')
    await user.should_see('Saved (3)')
    user.find(marker='sch-save').click()
    await user.should_see('Removed from your saved scholarships')
    await user.should_see('Saved (2)')
    user.find(marker='sch-save').click()
    await user.should_see('Saved (3)')
    assert usage('scholarships.saved') == 1
    assert scholarships.saved(demo_id())['erasmus-mundus'].status == 'saved'
    user.find(marker='fit-yes').click()
    counts = scholarships.counts(scholarships.fits(demo_id()))
    await user.should_see(f'Showing {counts["yes"]} of {len(scholarships.programmes())}')
    user.find(marker='sch-search').type('hungary')
    await user.should_see('Showing 1 of')
    user.find(marker='sch-stipendium-hungaricum').click()
    await user.should_see('Also asks for HAT or USAT')


async def test_details_dialog_updates_the_fit(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/scholarships?key=erasmus-mundus')
    user.find(marker='edit-details').click()
    await user.should_see('Your study details')
    user.find(marker='study-cgpa').clear().type('4.6')
    user.find(marker='study-save').click()
    await user.should_see('Enter a CGPA between 0 and 4.00.')
    user.find(marker='study-cgpa').clear().type('3.42')
    for element in user.find(marker='study-english').elements:
        element.value = 'ielts'  # type: ignore[attr-defined]
    user.find(marker='study-score').type('7.0')
    user.find(marker='study-date').type(TODAY.isoformat())
    user.find(marker='study-save').click()
    await user.should_see('Your IELTS Academic result counts.')
    await user.should_see('IELTS Academic 7.0')
    assert scholarships.details(demo_id()).english_test == 'ielts'


async def test_documents_page_shows_the_checklist(user: User) -> None:
    await sign_in_demo(user)
    view = vault.overview(demo_id())
    assert (view.ready, view.total) == (10, 15)
    await user.open('/documents')
    for title in ('Personal and identity', 'Education', 'English', 'Application documents',
                  'Certificates, awards and research'):
        await user.should_see(title)
    await user.should_see(f'of {view.total}')
    ready = next(iter(user.find(marker='doc-ready').elements))
    assert ready.text == str(view.ready)  # type: ignore[attr-defined]
    await user.should_see('Date only, no copy kept')
    await user.should_see('Rukh never stores copies or numbers of them.')
    await user.should_see('Name spelling differs')
    await user.should_see('Erasmus Mundus Joint Masters')
    await user.should_see('Referee Kit')
    await user.should_see('Photo.jpg')
    await user.should_see('Add award')


async def test_documents_upload_and_identity_update(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/documents')
    await user.should_see('Application documents')
    button = next(iter(user.find(marker='doc-upload-english').elements))
    upload = next(e for e in button.parent_slot.children if isinstance(e, ui.upload))  # type: ignore[union-attr]
    await upload.handle_uploads([SmallFileUpload('IELTS-result.pdf', 'application/pdf', PDF)])
    await user.should_see('IELTS-result.pdf added to English test result')
    assert usage('documents.upload') == 1
    user.find(marker='doc-upload').click()
    await user.should_see('Upload a file')
    choose = next(iter(user.find(marker='upload-choose').elements))
    picker = next(e for e in choose.parent_slot.children if isinstance(e, ui.upload))  # type: ignore[union-attr]
    await picker.handle_uploads([SmallFileUpload('fake.pdf', 'application/pdf', sample_png())])
    await user.should_see('This file is not a readable PDF.')
    assert usage('documents.upload') == 1
    user.find(marker='id-update-medical').click()
    await user.should_see('I have this document')
    user.find(marker='id-save').click()
    await user.should_see('Medical certificate updated')
    user.find(marker='id-update-domicile').click()
    await user.should_see('Rukh never stores a copy or the number. Only whether you have it.')
    user.find(marker='id-save').click()
    await user.should_see('Domicile certificate updated')
    user.find(marker='doc-all-checks').click()
    user.find(marker='doc-names').click()
    user.find(marker='name-documents').clear().type('Muaz Rajput')
    user.find(marker='names-save').click()
    await user.should_see('Names saved')
    user.find(marker='doc-all-checks').click()
    await user.should_see('Same name on your documents')
