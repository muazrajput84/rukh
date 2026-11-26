from __future__ import annotations

from datetime import timedelta

import pytest
from sqlmodel import select

from rukh.db.engine import session_scope
from rukh.db.models import Education, InterestResult, User, UserSkill
from rukh.services import account, auth, interests, matching, profiles

pytestmark = pytest.mark.usefixtures('db')


def make_user(email: str = 'sara@example.com') -> int:
    user = auth.create_account('Sara Ahmed', email, 'long-enough-1', adult=True, terms=True)
    assert user.id is not None
    return user.id


# Accounts


def test_create_account_stores_a_hash_not_the_password() -> None:
    user_id = make_user()
    with session_scope() as session:
        user = session.get(User, user_id)
        assert user is not None and user.password_hash
        assert 'long-enough-1' not in user.password_hash
        assert user.password_hash.startswith('$argon2id$')


@pytest.mark.parametrize(('name', 'email', 'password', 'message'), [
    ('', 'a@example.com', 'long-enough-1', 'full name'),
    ('Sara', 'not-an-email', 'long-enough-1', 'valid email'),
    ('Sara', 'a@example.com', 'short', 'at least 10'),
    ('Sara', 'a@example.com', 'aaaaaaaaaa', 'harder to guess'),
])
def test_account_validation(name: str, email: str, password: str, message: str) -> None:
    with pytest.raises(auth.AuthError, match=message):
        auth.create_account(name, email, password, adult=True, terms=True)


def test_email_must_be_unique_ignoring_case() -> None:
    make_user('sara@example.com')
    with pytest.raises(auth.AuthError, match='already exists'):
        auth.create_account('Another', 'SARA@example.com', 'long-enough-2', adult=True, terms=True)


def test_sign_in_checks_the_password() -> None:
    make_user()
    assert auth.authenticate(' Sara@Example.com ', 'long-enough-1').email == 'sara@example.com'
    with pytest.raises(auth.AuthError, match='incorrect'):
        auth.authenticate('sara@example.com', 'wrong-password')
    with pytest.raises(auth.AuthError, match='incorrect'):
        auth.authenticate('nobody@example.com', 'long-enough-1')


def test_repeated_failures_lock_the_email_for_a_while() -> None:
    make_user()
    for _ in range(auth.throttle.limit):
        with pytest.raises(auth.AuthError):
            auth.authenticate('sara@example.com', 'wrong-password')
    with pytest.raises(auth.AuthError, match='Too many attempts'):
        auth.authenticate('sara@example.com', 'long-enough-1')


def test_guest_can_become_an_account_and_keeps_data() -> None:
    guest = auth.create_guest()
    assert guest.id is not None and guest.is_guest
    profiles.add_skill(guest.id, 'SQL')
    user = auth.upgrade_guest(guest.id, 'Bilal Raza', 'bilal@example.com', 'long-enough-1')
    assert not user.is_guest and user.id == guest.id
    assert [s.label for s in profiles.list_skills(guest.id)] == ['SQL']
    assert auth.authenticate('bilal@example.com', 'long-enough-1').id == guest.id


def test_old_guests_are_deleted_with_their_data() -> None:
    guest = auth.create_guest()
    assert guest.id is not None
    profiles.add_skill(guest.id, 'SQL')
    with session_scope() as session:
        row = session.get(User, guest.id)
        assert row is not None
        row.created_at = row.created_at - timedelta(hours=25)
        session.add(row)
    make_user()
    assert auth.cleanup_guests() == 1
    with session_scope() as session:
        assert session.get(User, guest.id) is None
        assert session.exec(select(UserSkill).where(UserSkill.user_id == guest.id)).first() is None
        assert len(session.exec(select(User)).all()) == 1


def test_change_and_reset_password() -> None:
    user_id = make_user()
    with pytest.raises(auth.AuthError, match='current password'):
        auth.change_password(user_id, 'wrong-password', 'new-password-2')
    auth.change_password(user_id, 'long-enough-1', 'new-password-2')
    assert auth.authenticate('sara@example.com', 'new-password-2').id == user_id
    auth.reset_password('sara@example.com', 'third-password-3')
    assert auth.authenticate('sara@example.com', 'third-password-3').id == user_id


def test_delete_user_removes_everything() -> None:
    user_id = make_user()
    profiles.add_skill(user_id, 'Python')
    profiles.save_education(user_id, title='BS CS', institution='USP', level=4, field='computing',
                            start_year=2022, end_year=None, in_progress=True)
    interests.save_answer(user_id, 0, 3)
    auth.delete_user(user_id)
    with session_scope() as session:
        for table in (UserSkill, Education, InterestResult):
            assert session.exec(select(table).where(table.user_id == user_id)).first() is None  # type: ignore[attr-defined]


# Profile


def test_add_skill_resolves_text_in_any_language() -> None:
    user_id = make_user()
    assert profiles.add_skill(user_id, 'ڈیٹا تجزیہ').skill.label == 'Data analysis'
    assert profiles.add_skill(user_id, 'excell').skill.label == 'Microsoft Excel'
    duplicate = profiles.add_skill(user_id, 'MS Excel')
    assert not duplicate.added and 'already' in duplicate.message
    custom = profiles.add_skill(user_id, 'Kite flying')
    assert custom.added and not custom.skill.matched and 'does not change matches' in custom.message
    assert [s.label for s in profiles.list_skills(user_id)] == ['Data analysis', 'Microsoft Excel', 'Kite flying']


def test_remove_skill_only_touches_own_skills() -> None:
    owner = make_user('a@example.com')
    other = make_user('b@example.com')
    skill = profiles.add_skill(owner, 'SQL').skill
    assert profiles.remove_skill(other, skill.id) is None
    assert profiles.remove_skill(owner, skill.id) == 'SQL'
    assert profiles.list_skills(owner) == []


def test_education_is_validated() -> None:
    user_id = make_user()
    with pytest.raises(profiles.ProfileError, match='before the start year'):
        profiles.save_education(user_id, title='BS CS', institution='', level=4, field='computing',
                                start_year=2024, end_year=2020, in_progress=False)
    with pytest.raises(profiles.ProfileError, match='field of study'):
        profiles.save_education(user_id, title='BS CS', institution='', level=4, field='astrology',
                                start_year=None, end_year=None, in_progress=False)
    saved = profiles.save_education(user_id, title='BS CS', institution='USP', level=4, field='computing',
                                    start_year=2022, end_year=2026, in_progress=True)
    assert saved.end_year is None and saved.when == '2022 to now'


def test_profile_strength_counts_each_part() -> None:
    user_id = make_user()
    assert profiles.profile_strength(user_id).value == 0
    for label in ('SQL', 'Python', 'Statistics', 'Microsoft Excel'):
        profiles.add_skill(user_id, label)
    strength = profiles.profile_strength(user_id)
    assert 0 < strength.value < 100 and 'skills' in strength.missing


# Interest test and matching


def test_interest_test_scores_when_every_question_is_answered() -> None:
    user_id = make_user()
    total = len(interests.items())
    for index in range(total - 1):
        state = interests.save_answer(user_id, index, 4 if interests.items()[index].area == 'I' else 1)
        assert not state.complete
    state = interests.save_answer(user_id, total - 1, 1)
    assert state.complete and state.code and state.code[0] == 'I'
    interests.reset(user_id)
    retake = interests.get_state(user_id)
    assert retake.has_result and not retake.complete and retake.answered == 0


def test_demo_student_is_matched_to_ai_careers() -> None:
    user = account.create_demo_account('demo-password-1')
    assert user.id is not None
    ranking = matching.rank_for_user(user.id)
    top = [r.occupation.key for r in ranking.results[:3]]
    assert top[0] == 'ai-engineer'
    assert 'machine-learning-engineer' in top
    pharmacist = ranking.find('pharmacist')
    assert pharmacist is not None and pharmacist[1].education_fit == 0
    detail = matching.detail(ranking.results[0], ranking.profile)
    assert detail.next_skill is not None and detail.next_skill.gain > 0
    assert detail.factors


def test_votes_can_be_set_changed_and_cleared() -> None:
    user_id = make_user()
    matching.set_vote(user_id, 'data-analyst', 'up')
    assert matching.get_vote(user_id, 'data-analyst') == 'up'
    matching.set_vote(user_id, 'data-analyst', 'down')
    assert matching.get_vote(user_id, 'data-analyst') == 'down'
    matching.set_vote(user_id, 'data-analyst', None)
    assert matching.get_vote(user_id, 'data-analyst') is None


def test_export_contains_the_profile_but_no_password() -> None:
    user = account.create_demo_account('demo-password-1')
    assert user.id is not None
    data = account.export_data(user.id)
    assert data['account']['email'] == account.DEMO_EMAIL
    assert len(data['skills']) == len(account.DEMO_SKILLS)
    assert data['interest_test']['code'] == 'IRC'
    assert data['matches'][0]['career'] == 'AI Engineer'
    assert 'password' not in str(data).lower().replace('password_hash', '')
    assert '$argon2' not in str(data)


def test_reseeding_keeps_user_data() -> None:
    user_id = make_user()
    profiles.add_skill(user_id, 'SQL')
    report = account.prepare_database(force_seed=True)
    assert report.changed
    assert [s.label for s in profiles.list_skills(user_id)] == ['SQL']
