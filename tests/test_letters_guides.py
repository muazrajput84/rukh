"""SOP and Letters (statements, checks, Referee Kit) and Guides (English tests, attestation, scam checker)."""

from __future__ import annotations

import json
from datetime import date
from itertools import pairwise

import pytest
from nicegui.testing import User
from sqlmodel import col, select

from rukh.db.engine import session_scope
from rukh.db.models import UsageEvent
from rukh.db.models import User as Account
from rukh.services import account, auth, guides, profiles, referees, scholarships, statements, vault
from rukh.services.statements import Draft
from test_ui import sign_in_demo

WORDS_20 = ' '.join(['word'] * 20)
GOOD_PARTS = {
    'goal': 'I want to study for a master’s degree in Artificial Intelligence in Türkiye and then work as an AI '
            'engineer who builds tools that hospitals in Multan can trust and use every day.',
    'why': 'My interest started in my fifth semester, when our class cleaned two years of hospital waiting times and I '
           'saw how a simple model could shorten queues for patients and nurses.',
    'done': 'For my final year project I built a triage dashboard in Python and SQL. It cut the average waiting time '
            'in our test by 18 percent, and the hospital staff asked us to keep it running.',
    'programme': 'The programme at Middle East Technical University offers modules in machine learning and medical '
                 'imaging, and its research group on health data matches the work I want to do.',
    'after': 'After I finish, I will return to Pakistan and help district hospitals use dashboards and models to plan '
             'staff and beds, building on the goal I described in part one.',
}


def new_user(name: str = 'Sana Ali', email: str = 'sana.ali@example.com') -> int:
    account.prepare_database()
    user = auth.create_account(name, email, 'a-good-password-1', adult=True, terms=True)
    assert user.id is not None
    return user.id


def usage(kind: str) -> int:
    with session_scope() as session:
        return len(session.exec(select(UsageEvent).where(col(UsageEvent.kind) == kind)).all())


def demo_id() -> int:
    with session_scope() as session:
        user_id = session.exec(select(Account.id).where(Account.email == account.DEMO_EMAIL)).one()
    assert user_id is not None
    return user_id


def draft(parts: dict[str, str], *, key: str = 'turkiye-burslari', title: str = 'Türkiye Scholarships',
          limit: int = 800, kind: str = 'sop') -> Draft:
    full = {k: parts.get(k, '') for k in statements.PART_KEYS}
    return Draft(1, kind, title, key, limit, full)


def by_key(checks: list[statements.Check]) -> dict[str, statements.Check]:
    return {c.key: c for c in checks}


# Statements


def test_word_counts_parts_written_and_progress(db: None) -> None:
    user_id = new_user()
    sop = statements.create(user_id, 'sop', scholarship_key='turkiye-burslari')
    assert (sop.title, sop.word_limit) == ('Türkiye Scholarships', 800)
    letter = statements.create(user_id, 'motivation', title='MSc Data Science, University of Padua')
    assert letter.word_limit == 1000
    statements.save_part(user_id, sop.id, 'goal', ' '.join(['word'] * 19))
    statements.save_part(user_id, sop.id, 'why', WORDS_20)
    saved = statements.get(user_id, sop.id)
    assert saved is not None
    assert (saved.words, saved.parts_written, saved.written('goal'), saved.written('why')) == (39, 1, False, True)
    rows = statements.progress(user_id)
    assert rows[0] == ('sop', 'Türkiye Scholarships', 1, 39)
    assert (rows[1].kind, rows[1].parts_written, rows[1].words) == ('motivation', 0, 0)
    assert vault.overview(user_id).row('sop').detail == '1 of 5 parts written'  # type: ignore[union-attr]
    assert statements.word_count('  two   words\n') == 2


def test_rename_limit_delete_and_errors(db: None) -> None:
    user_id = new_user()
    other = new_user('Bilal Khan', 'bilal.khan@example.com')
    sop = statements.create(user_id, 'sop', scholarship_key='erasmus-mundus', word_limit=900)
    assert statements.rename(user_id, sop.id, '  Erasmus   Mundus  draft ').title == 'Erasmus Mundus draft'
    assert statements.set_word_limit(user_id, sop.id, '650').word_limit == 650
    with pytest.raises(statements.StatementError, match='between 100 and 5000'):
        statements.set_word_limit(user_id, sop.id, 20)
    with pytest.raises(statements.StatementError, match='Choose a saved scholarship or type'):
        statements.create(user_id, 'sop')
    with pytest.raises(statements.StatementError, match='not in Rukh'):
        statements.create(user_id, 'sop', scholarship_key='no-such-programme')
    with pytest.raises(statements.StatementError):
        statements.create(user_id, 'cover', title='Something')
    with pytest.raises(statements.StatementError, match='Unknown part'):
        statements.save_part(user_id, sop.id, 'intro', 'text')
    with pytest.raises(statements.StatementError, match='not found'):
        statements.save_part(other, sop.id, 'goal', 'not mine')
    statements.delete(user_id, sop.id)
    assert statements.drafts(user_id) == []


def test_checks_find_a_generic_opening_wrong_country_repeats_and_the_limit() -> None:
    parts = {
        'goal': 'Since childhood I have been passionate about computers, and I want to study in Hungary. I am '
                'passionate about data and passionate about people, and I am passionate about learning more.',
        'why': 'In today’s world technology matters. I applied for Stipendium Hungaricum last year as well.',
    }
    found = by_key(statements.check(draft(parts, limit=100)))
    assert found['opening'].tone == 'warn'
    assert 'Since childhood I have been passionate' in found['opening'].text
    assert found['country'].tone == 'warn'
    assert '“study in Hungary”' in found['country'].text and 'Türkiye Scholarships' in found['country'].text
    assert found['repeats'].tone == 'info' and '“passionate” appears 4 times' in found['repeats'].text
    assert found['evidence'].tone == 'info'
    assert found['structure'].text == 'Part 1 done, part 2 in progress, parts 3, 4 and 5 empty.'
    over = by_key(statements.check(draft({'goal': ' '.join(['word'] * 120)}, limit=100)))['limit']
    assert over.tone == 'warn' and over.text.startswith('20 words over the limit of 100')


def test_checks_pass_for_a_specific_complete_statement() -> None:
    found = statements.check(draft(GOOD_PARTS, limit=250))
    assert [c.tone for c in found] == ['ok'] * 6, [(c.title, c.text) for c in found]
    evidence = by_key(found)['evidence'].text
    assert 'numbers' in evidence and 'Python' in evidence


def test_country_check_follows_the_target_programme() -> None:
    europe = draft({'goal': 'I want to study in Germany or Italy with a joint master’s across Europe and then '
                            'return to Pakistan to teach.'}, key='erasmus-mundus', title='Erasmus Mundus')
    assert by_key(statements.check(europe))['country'].tone == 'ok'
    us = draft({'goal': 'I hope to study in the United Kingdom next year and later work in Lahore on public data.'},
               key='fulbright', title='Fulbright')
    assert by_key(statements.check(us))['country'].tone == 'warn'
    typed = draft({'goal': 'I want to join the Chevening programme and study at a good university in Lahore soon.'},
                  key='', title='MSc AI, University of Padua')
    assert 'Chevening”, but this statement is for MSc AI' in by_key(statements.check(typed))['country'].text


def test_empty_statement_checks_are_suggestions(db: None) -> None:
    found = statements.check(draft({}))
    assert {c.tone for c in found} <= {'info'}
    assert all(c.text for c in found)


def test_plain_text_and_word_download(db: None) -> None:
    user_id = new_user()
    sop = statements.create(user_id, 'sop', scholarship_key='turkiye-burslari')
    statements.save_part(user_id, sop.id, 'goal', GOOD_PARTS['goal'])
    statements.save_part(user_id, sop.id, 'done', GOOD_PARTS['done'])
    current = statements.get(user_id, sop.id)
    assert current is not None
    assert statements.plain_text(current) == GOOD_PARTS['goal'] + '\n\n' + GOOD_PARTS['done']
    data = statements.to_docx(current, 'Sana Ali')
    assert data.startswith(b'PK') and len(data) > 1000
    assert statements.filename(current, 'docx') == 'SOP_Turkiye_Scholarships.docx'


def test_demo_statement_has_two_parts(db: None) -> None:
    user_id = new_user()
    statements.seed_demo(user_id)
    rows = statements.drafts(user_id)
    assert len(rows) == 1 and statements.drafts(user_id, 'motivation') == []
    sop = rows[0]
    assert (sop.kind, sop.title, sop.scholarship_key) == ('sop', 'Türkiye Scholarships', 'turkiye-burslari')
    written = [k for k in statements.PART_KEYS if sop.parts[k]]
    assert written == ['goal', 'why']
    assert all(40 <= sop.part_words(k) <= 80 for k in written)
    exported = statements.export(user_id)
    assert exported['statements'][0]['parts']['Your goal'] == sop.parts['goal']
    json.dumps(exported)


# Referees


def test_referee_status_steps_and_dates(db: None) -> None:
    user_id = new_user()
    person = referees.add(user_id, 'Dr. Sana Iqbal', 'Head of Department, Computer Science',
                          'taught me Artificial Intelligence', asked_on=date(2026, 9, 18))
    assert (person.status, person.initials) == ('asked', 'SI')
    assert person.pill(date(2026, 9, 20)) == ('Waiting', 'orange')
    assert person.pill(date(2026, 10, 2)) == ('No reply yet', 'orange')
    assert referees.steps(person, date(2026, 9, 20))[1].text.endswith('after 25 Sep')
    agreed = referees.advance(user_id, person.id, today=date(2026, 9, 21))
    assert (agreed.status, agreed.agreed_on) == ('agreed', date(2026, 9, 21))
    assert referees.steps(agreed)[1].text == 'Agreed on 21 Sep'
    uploaded = referees.advance(user_id, person.id, today=date(2026, 10, 1))
    assert (uploaded.status, uploaded.uploaded_on, uploaded.pill()) == ('uploaded', date(2026, 10, 1),
                                                                         ('Uploaded', 'green'))
    back = referees.set_status(user_id, person.id, 'asked')
    assert (back.agreed_on, back.uploaded_on, back.asked_on) == (None, None, date(2026, 9, 18))
    with pytest.raises(referees.RefereeError):
        referees.set_status(user_id, person.id, 'sent')
    with pytest.raises(referees.RefereeError, match='name'):
        referees.add(user_id, '   ')


def test_two_uploaded_letters_make_references_ready(db: None) -> None:
    user_id = new_user()
    first = referees.add(user_id, 'Mr. Bilal Ahmed')
    second = referees.add(user_id, 'Dr. Sana Iqbal')
    assert vault.overview(user_id).row('references').status == 'requested'  # type: ignore[union-attr]
    referees.set_status(user_id, first.id, 'uploaded')
    referees.set_status(user_id, second.id, 'uploaded')
    assert referees.ready_count(user_id) == 2
    assert vault.overview(user_id).row('references').ready  # type: ignore[union-attr]
    referees.update(user_id, first.id, name='Mr. Bilal Ahmed', role='Lecturer', relation='supervised my project')
    referees.delete(user_id, second.id)
    assert [r.name for r in referees.list_referees(user_id)] == ['Mr. Bilal Ahmed']


def test_request_message_summary_and_pdf(db: None) -> None:
    user_id = new_user('Ayesha Khan', 'ayesha.khan@example.com')
    profiles.save_education(user_id, title='BS Computer Science', institution='University of Southern Punjab, Multan',
                            level=4, field='computing', start_year=2023, end_year=2027, in_progress=True)
    profiles.add_skill(user_id, 'Python')
    profiles.set_plan(user_id, 'study', '7th')
    scholarships.save_details(user_id, cgpa=3.42, cgpa_scale=4.0)
    scholarships.set_status(user_id, 'erasmus-mundus', 'saved')
    scholarships.set_status(user_id, 'turkiye-burslari', 'saved')
    person = referees.add(user_id, 'Mr. Bilal Ahmed', 'Lecturer, Department of Computer Science',
                          'Supervised my final year project', points='My data pipeline\nMy teamwork')
    message = referees.request_message(user_id, person)
    assert message.startswith('Dear Mr. Ahmed,')
    assert 'You supervised my final year project.' in message
    assert 'Erasmus Mundus Joint Masters (usually October to January)' in message
    assert 'Türkiye Scholarships (usually January to February)' in message
    assert message.endswith('Ayesha Khan\nBS Computer Science, 7th semester')
    assert ' - ' not in message and ' — ' not in message
    rows = dict(referees.summary(user_id, person))
    assert rows['CGPA'] == '3.42 of 4.00'
    assert rows['Degree'].startswith('BS Computer Science, University of Southern Punjab, Multan')
    assert rows['Top skills'] == 'Python'
    assert rows['Applying for'] == 'Master’s: Erasmus Mundus Joint Masters, Türkiye Scholarships'
    assert rows['How you know my work'] == 'Supervised my final year project'
    pdf = referees.summary_pdf(user_id, person.id)
    assert pdf.startswith(b'%PDF')
    assert referees.pdf_filename(person) == 'Summary_for_Mr_Bilal_Ahmed.pdf'
    assert referees.salutation('Sana Iqbal') == 'Dear Sana Iqbal,'


def test_demo_referees(db: None) -> None:
    user_id = new_user()
    referees.seed_demo(user_id)
    people = referees.list_referees(user_id)
    assert [(p.status, p.asked_on) for p in people] == [('asked', date(2026, 9, 18))] * 2
    assert 'supervised my work on Rukh' in people[0].relation and 'Head of Department' in people[1].role
    exported = referees.export(user_id)
    assert exported['referees'][0]['status'] == 'Asked'
    json.dumps(exported)


# Guides


def test_english_rules_are_read_honestly() -> None:
    def rule(key: str) -> guides.EnglishRule:
        programme = scholarships.get(key)
        assert programme is not None
        return guides.read_rule(programme.english)

    erasmus = rule('erasmus-mundus')
    assert erasmus.tests == {'ielts', 'toefl'} and erasmus.own_rule
    assert rule('stipendium-hungaricum').tests == {'moi'}
    turkiye = rule('turkiye-burslari')
    assert turkiye.tests == frozenset() and turkiye.not_to_apply
    assert rule('fulbright').tests == frozenset()
    assert rule('aauw-international-fellowships').tests == {'ielts', 'toefl', 'duolingo', 'moi'}
    assert rule('hec-us-pak-corridor').tests == frozenset()


def test_which_test_counts_saved_scholarships(db: None) -> None:
    user_id = new_user()
    assert guides.which_test(user_id).empty
    for key in ('erasmus-mundus', 'stipendium-hungaricum', 'turkiye-burslari'):
        scholarships.set_status(user_id, key, 'saved')
    advice = guides.which_test(user_id, date(2026, 10, 2))
    counts = {c.key: c.count for c in advice.counts}
    assert advice.total == 3
    assert counts == {'ielts': 1, 'toefl': 1, 'pte': 0, 'duolingo': 0, 'moi': 1}
    assert advice.lead == 'IELTS Academic or TOEFL iBT'
    assert 'Erasmus Mundus Joint Masters' in advice.suggestion
    assert 'usually open now' in advice.timing


def test_guides_content_avoids_prices_links_and_claims() -> None:
    text = json.dumps([guides.ENGLISH_TESTS, guides.BEFORE_YOU_BOOK, guides.ATTESTATION_STEPS,
                       guides.ATTESTATION_CARDS, guides.STAY_SAFE, guides.IF_TARGETED], default=str)
    for banned in ('http', 'www.', 'PKR', 'Rs.', 'USD', '$', ' - ', ' — '):
        assert banned not in text, banned
    assert 'Apostille Convention' in text and 'National Cyber Crime Investigation Agency' in text
    assert guides.export(1) == {}


def test_scam_checker_finds_warning_signs() -> None:
    sample = ('Congratulations! You have been selected for a fully funded master’s scholarship abroad with a '
              'guaranteed visa. Pay PKR 45,000 processing fee within 24 hours to confirm your seat. Send a copy of '
              'your passport and CNIC on WhatsApp to 0300 0000000.')
    result = guides.check_scam(sample)
    levels = {s.key: s.level for s in result.signs}
    assert levels == {'fee': 'high', 'guarantee': 'high', 'documents': 'high', 'urgency': 'medium',
                      'contact': 'medium'}
    assert [s.level for s in result.signs][:3] == ['high'] * 3
    assert result.headline == '5 warning signs found' and result.advice.startswith('Do not pay')
    fee = next(s for s in result.signs if s.key == 'fee')
    assert fee.quotes == ('Pay PKR 45,000 processing fee',)
    marks = result.marks()
    assert all(a < b <= c for (a, b, _), (c, _, _) in pairwise(marks))


@pytest.mark.parametrize(('message', 'key', 'level'), [
    ('Send the amount through Easypaisa to confirm your place.', 'payment', 'high'),
    ('Buy a Google Play card and share the code with our officer.', 'payment', 'high'),
    ('We need your bank account number and the OTP you received.', 'documents', 'high'),
    ('Admission guaranteed, 100% success rate for every student.', 'guarantee', 'high'),
    ('Official offer from the scholarship committee: write to awards.desk@gmail.com today.', 'email', 'medium'),
    ('Dear candidate, your scholorship is aproved. Kindly do the needful!!', 'spelling', 'medium'),
    ('Only 3 seats left, act now before midnight.', 'urgency', 'medium'),
])
def test_scam_checker_single_signs(message: str, key: str, level: str) -> None:
    signs = {s.key: s.level for s in guides.check_scam(message).signs}
    assert signs.get(key) == level, signs


def test_scam_checker_clean_text_is_not_called_genuine() -> None:
    result = guides.check_scam('Thank you for applying to the Erasmus Mundus programme. The consortium will '
                               'review applications and write to you by email after the selection meeting.')
    assert result.signs == ()
    assert result.headline == 'No common warning signs found'
    assert 'does not prove it is genuine' in result.advice


# Pages


async def test_letters_page_shows_the_demo_statement_and_saves(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/letters')
    await user.should_see('SOP and Letters')
    await user.should_see('Türkiye Scholarships')
    await user.should_see('2 of 5 written')
    await user.should_see('What have you done so far that prepares you?')
    await user.should_see('Parts 1 and 2 done, parts 3, 4 and 5 empty.')
    await user.should_see('It never writes the statement for you')
    user.find(marker='part-text').type(GOOD_PARTS['done']).trigger('blur')
    await user.should_see('3 of 5 written')
    sop = statements.drafts(demo_id(), 'sop')[0]
    assert sop.parts['done'] == GOOD_PARTS['done']
    assert usage('statements.checked') == 1
    user.find(marker='mark-final').click()
    await user.should_see('Marked as final')
    assert vault.overview(demo_id()).row('sop').status == 'ready'  # type: ignore[union-attr]


async def test_letters_new_motivation_letter(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/letters?tab=motivation')
    await user.should_see('Write your first motivation letter')
    user.find(marker='new-statement').click()
    await user.should_see('New motivation letter')
    user.find(marker='create-statement').click()
    await user.should_see('New motivation letter for Erasmus Mundus Joint Masters')
    assert [d.word_limit for d in statements.drafts(demo_id(), 'motivation')] == [1000]


async def test_referee_kit_shows_referees_and_advances(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/letters?tab=referees')
    await user.should_see('Your referees')
    await user.should_see('Mr. Bilal Ahmed')
    await user.should_see('Dr. Sana Iqbal')
    await user.should_see('Dear Mr. Ahmed,')
    await user.should_see('Rukh does not send emails for you.')
    await user.should_see('Rukh never writes the reference letter.')
    first = referees.list_referees(demo_id())[0]
    user.find(marker=f'advance-{first.id}').click()
    await user.should_see('Agreed on')
    assert referees.get(demo_id(), first.id).status == 'agreed'  # type: ignore[union-attr]
    user.find(marker='add-referee').click()
    user.find(marker='ref-name').type('Ms. Hina Raza')
    user.find(marker='ref-role').type('Team Lead, Systems Limited')
    user.find(marker='ref-save').click()
    await user.should_see('Ms. Hina Raza added')
    assert usage('referees.added') == 1


async def test_guides_scam_checker_flags_a_fee_request(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/guides?tab=scams')
    await user.should_see('Check an offer')
    await user.should_see('If you were targeted')
    user.find(marker='scam-text').type('You are selected. Pay a processing fee of PKR 20,000 by JazzCash today.')
    user.find(marker='scam-check').click()
    await user.should_see('Asks for a fee to confirm an award')
    await user.should_see('Asks for payment by mobile wallet, gift card or a personal account')
    await user.should_see('Do not pay or send any documents.')
    assert usage('guides.scam_check') == 1


async def test_guides_english_and_attestation(user: User) -> None:
    await sign_in_demo(user)
    await user.open('/guides')
    await user.should_see('English tests compared')
    await user.should_see('Duolingo English Test')
    await user.should_see('Named by your 3 saved scholarships, read from each one’s published English rule.')
    await user.open('/guides?tab=attestation')
    await user.should_see('The usual order')
    await user.should_see('Apostille or attestation?')
    await user.should_see('Rukh does not attest documents')
