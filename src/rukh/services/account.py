"""Data export, account start-up tasks and the demo account."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlmodel import col, select

from rukh import __version__
from rukh.config import get_settings, private
from rukh.db.engine import init_db, session_scope
from rukh.db.models import (
    ATSCheck,
    ChatMessage,
    ChatThread,
    CoverLetter,
    CVUpload,
    Education,
    MatchFeedback,
    Meta,
    Occupation,
    Resume,
    RoadmapTask,
    SavedCareer,
    User,
    UserSkill,
    utcnow,
)
from rukh.db.seed import SeedReport, seed_catalog, seed_resources
from rukh.services import auth, interests, matching, profiles
from rukh.services.catalog import get_catalog, invalidate_catalog


def prepare_database(*, force_seed: bool = False) -> SeedReport:
    """Create tables and load the starter catalogue when it is missing or out of date."""
    init_db()
    with session_scope() as session:
        report = seed_catalog(session, force=force_seed)
        seed_resources(session)
    invalidate_catalog()
    _upgrade_v1_interviews()
    _light_by_default()
    _onboard_existing_accounts()
    _count_earlier_sign_ins()
    auth.ensure_session_keys()
    return report


SIGN_INS_KEY = 'sign-ins-v1'


def _count_earlier_sign_ins() -> None:
    """Sign-ins are counted from October 2026. Accounts made before then have signed in already, so Home greets them
    with "Welcome back", not "Welcome"."""
    with session_scope() as session:
        if session.get(Meta, SIGN_INS_KEY) is not None:
            return
        for user in session.exec(select(User).where(col(User.is_guest).is_(False), User.sign_ins == 0)).all():
            user.sign_ins = 2
            session.add(user)
        session.add(Meta(key=SIGN_INS_KEY, value='1'))


LIGHT_DEFAULT_KEY = 'light-default'


def _light_by_default() -> None:
    """Light became the default appearance on 7 October 2026. Accounts still on the old default, Automatic, move to
    Light once; anyone can pick Dark or Automatic again in Settings, and that choice is then kept."""
    with session_scope() as session:
        if session.get(Meta, LIGHT_DEFAULT_KEY) is not None:
            return
        for user in session.exec(select(User).where(User.theme == 'auto')).all():
            user.theme = 'light'
            session.add(user)
        session.add(Meta(key=LIGHT_DEFAULT_KEY, value='1'))


ONBOARDED_KEY = 'onboarded-v1-accounts'


def _onboard_existing_accounts() -> None:
    """The first sign-in steps arrived in version 2. Students who already built a profile in version 1 (skills,
    education, a plan or a target career) count as onboarded, so they go straight to Home. Runs once."""
    with session_scope() as session:
        if session.get(Meta, ONBOARDED_KEY) is not None:
            return
        with_skills = set(session.exec(select(UserSkill.user_id)).all())
        with_education = set(session.exec(select(Education.user_id)).all())
        for user in session.exec(select(User).where(col(User.onboarded).is_(False))).all():
            if (user.id in with_skills or user.id in with_education or user.plan
                    or user.target_occupation_id is not None):
                user.onboarded = True
                session.add(user)
        session.add(Meta(key=ONBOARDED_KEY, value='1'))


def _upgrade_v1_interviews() -> None:
    """Give practice sessions saved by version 1 a role, a question count and an overall score, so they show
    properly among past reports. Runs once: upgraded sessions get the kind 'practice'."""
    from rukh.db.models import InterviewAnswer, InterviewSession

    catalog = get_catalog()
    with session_scope() as session:
        rows = session.exec(select(InterviewSession).where(InterviewSession.kind == '')).all()
        for row in rows:
            occupation = catalog.occupations.get(row.occupation_key)
            row.role = row.role or (occupation.title if occupation else 'Practice')
            row.kind = 'practice'
            row.question_count = len(row.questions or []) or row.question_count
            if row.report is None:
                row.report = {}
            scores = session.exec(select(InterviewAnswer.overall).where(InterviewAnswer.session_id == row.id)).all()
            if row.overall is None and scores:
                row.overall = round(sum(scores) / len(scores), 1)
            session.add(row)


def _iso(value: datetime | None) -> str | None:
    return value.astimezone(UTC).strftime('%Y-%m-%dT%H:%M:%SZ') if value else None


def export_data(user_id: int) -> dict[str, Any]:
    """Everything stored about a person, in a portable form. Password hashes are left out."""
    with session_scope() as session:
        user = session.get(User, user_id)
        if user is None:
            raise ValueError('unknown user')
        # Every career, retired ones included: progress on a career dropped from the catalogue is still the person's.
        careers: dict[int | None, str] = {row[0]: row[1] for row in session.exec(select(Occupation.id, Occupation.key))}
        votes = session.exec(select(MatchFeedback).where(MatchFeedback.user_id == user_id)).all()
        feedback = [{'career': careers.get(v.occupation_id), 'vote': v.vote, 'date': _iso(v.created_at)}
                    for v in votes]
        extra = _activity(session, user_id, careers)
        target = careers.get(user.target_occupation_id)
    state = interests.get_state(user_id)
    ranking = matching.rank_for_user(user_id)
    return {
        'exported_at': _iso(utcnow()),
        'application': f'Rukh {__version__}',
        'account': {
            'name': user.name,
            'email': user.email,
            'guest': user.is_guest,
            'headline': user.headline,
            'created_at': _iso(user.created_at),
            'target_career': target,
            'plan_after_bachelors': profiles.PLANS.get(user.plan) if user.plan else None,
            'semester': user.semester or None,
            'confirmed_18_or_older': user.adult_confirmed,
            'terms_accepted_at': _iso(user.terms_accepted_at),
            'settings': {'theme': user.theme, 'text_size': user.text_size, 'reduce_motion': user.reduce_motion,
                         'balance': user.balance, 'weekly_hours': user.weekly_hours,
                         'ask_rukh_local_only': user.ai_local_only, 'ask_rukh_uses_profile': user.ai_use_profile,
                         'save_chat_history': user.chat_history, 'talk_to_rukh_voice': user.ai_voice,
                         'rukh_voice': user.voice_gender},
        },
        'skills': [{'label': s.label, 'catalogue_key': s.key, 'kind': s.kind} for s in profiles.list_skills(user_id)],
        'education': [{'title': e.title, 'institution': e.institution, 'level': e.level_label, 'field': e.field_label,
                       'start_year': e.start_year, 'end_year': e.end_year, 'in_progress': e.in_progress}
                      for e in profiles.list_education(user_id)],
        'interest_test': {'instrument': interests.instrument(), 'answers': state.answers, 'scores': state.scores,
                          'code': state.code},
        'matches': [{'career': r.occupation.title, 'isco08': r.occupation.isco08, 'score': r.rounded,
                     'skill_fit': round(r.skill_fit),
                     'interest_fit': None if r.interest_fit is None else round(r.interest_fit),
                     'education_fit': None if r.education_fit is None else round(r.education_fit)}
                    for r in ranking.results[:10]] if ranking.ready else [],
        'match_feedback': feedback,
        **extra,
        **_feature_exports(user_id),
    }


def _feature_exports(user_id: int) -> dict[str, Any]:
    """Interviews, study abroad, job search and contact records, each from the service that stores them."""
    from rukh.services import applications, contact, interview, linkedin, referees, scholarships, statements, vault

    return {
        **interview.export(user_id),
        **scholarships.export(user_id),
        'documents': vault.export(user_id),
        **statements.export(user_id),
        **referees.export(user_id),
        **applications.export(user_id),
        **linkedin.export(user_id),
        **contact.export(user_id),
    }


def _activity(session: Any, user_id: int, careers: dict[int | None, str]) -> dict[str, Any]:
    """Roadmap progress, documents, checks, practice and chats, for the export."""
    saved = session.exec(select(SavedCareer).where(SavedCareer.user_id == user_id)).all()
    tasks = session.exec(select(RoadmapTask).where(RoadmapTask.user_id == user_id)).all()
    resume = session.exec(select(Resume).where(Resume.user_id == user_id)).first()
    upload = session.exec(select(CVUpload).where(CVUpload.user_id == user_id)).first()
    checks = session.exec(select(ATSCheck).where(ATSCheck.user_id == user_id).order_by(col(ATSCheck.created_at))).all()
    letters = session.exec(select(CoverLetter).where(CoverLetter.user_id == user_id)
                           .order_by(col(CoverLetter.created_at))).all()
    threads = session.exec(select(ChatThread).where(ChatThread.user_id == user_id)
                           .order_by(col(ChatThread.created_at))).all()
    messages = session.exec(select(ChatMessage).where(ChatMessage.user_id == user_id)
                            .order_by(col(ChatMessage.id))).all()
    by_thread: dict[int, list[ChatMessage]] = {}
    for message in messages:
        by_thread.setdefault(message.thread_id, []).append(message)
    return {
        'saved_careers': [careers.get(r.occupation_id) for r in saved],
        'roadmap': [{'career': careers.get(t.occupation_id), 'step': t.task_key,
                     'done': t.done, 'done_at': _iso(t.done_at)} for t in tasks],
        'resume': {'template': resume.template, 'content': resume.data, 'updated_at': _iso(resume.updated_at)}
        if resume else None,
        'uploaded_cv': {'filename': upload.filename, 'pages': upload.pages, 'skills_found': upload.skills_found,
                        'text': upload.text, 'uploaded_at': _iso(upload.uploaded_at)} if upload else None,
        'ats_checks': [{'job_title': c.job_title, 'score': c.score, 'resume_source': c.resume_source,
                        'job_post': c.job_text, 'report': c.report, 'date': _iso(c.created_at)} for c in checks],
        'cover_letters': [{'job_title': c.job_title, 'company': c.company, 'tone': c.tone, 'text': c.text,
                           'date': _iso(c.created_at)} for c in letters],
        'chats': [{'title': t.title, 'started': _iso(t.created_at),
                   'messages': [{'role': m.role, 'text': m.content, 'date': _iso(m.created_at)}
                                for m in by_thread.get(t.id or 0, [])]} for t in threads],
    }


DEMO_EMAIL = auth.DEMO_STUDENT_EMAIL
# Earlier sign-in emails of the demo student. Its account moves to DEMO_EMAIL, keeping its profile.
OLD_DEMO_EMAILS = ('muaz.rajput@example.com',)
DEMO_NAME = 'Muaz Rajput'
DEMO_ADMIN_EMAIL = 'admin@example.com'
DEMO_ADMIN_NAME = 'Muhammad Muaz'
DEMO_SKILLS = ('Python', 'Machine learning', 'Deep learning', 'PyTorch', 'SQL', 'Git', 'REST APIs',
               'Prompt engineering', 'Large language models', 'RAG', 'Data cleaning', 'Vector databases', 'Teamwork')
DEMO_ANSWERS = (3, 4, 2, 1, 2, 3, 4, 4, 1, 1, 1, 3, 3, 3, 2, 2, 2, 2, 3, 4, 2, 1, 1, 3, 3, 4, 1, 0, 2, 2)


def create_demo_account(password: str) -> User:
    """A sample student for demonstrations. Replaces an earlier demo student, under this email or an old one."""
    with session_scope() as session:
        old_ids = [u.id for u in session.exec(select(User).where(col(User.email).in_([DEMO_EMAIL, *OLD_DEMO_EMAILS])))
                   .all() if u.id is not None]
    for old_id in old_ids:
        auth.delete_user(old_id)
    user = auth.create_account(DEMO_NAME, DEMO_EMAIL, password, adult=True, terms=True, reserved_ok=True)
    assert user.id is not None
    profiles.update_details(user.id, headline='Aspiring AI Engineer')
    for label in DEMO_SKILLS:
        profiles.add_skill(user.id, label)
    profiles.save_education(user.id, title='BS Computer Science', institution='University of Southern Punjab, Multan',
                            level=4, field='computing', discipline='computer-science', degree='bachelor',
                            start_year=2023, end_year=2027, in_progress=True)
    for index, answer in enumerate(DEMO_ANSWERS):
        interests.save_answer(user.id, index, answer)
    profiles.set_target(user.id, 'ai-engineer')
    profiles.set_plan(user.id, 'both', '7th')
    _seed_feature_demos(user.id)
    return user


def _seed_feature_demos(user_id: int) -> None:
    """Sample study abroad, job search and practice records, so every page of the demo has something to show."""
    from rukh.services import demo

    demo.seed(user_id)


def create_demo_admin(password: str) -> User:
    """An administrator for demonstrations of the Admin Console. Replaces an earlier one with the same email."""
    from rukh.services import admin

    with session_scope() as session:
        old = session.exec(select(User).where(User.email == DEMO_ADMIN_EMAIL)).first()
        old_id = old.id if old else None
    if old_id is not None:
        auth.delete_user(old_id)
    auth.create_account(DEMO_ADMIN_NAME, DEMO_ADMIN_EMAIL, password, adult=True, terms=True)
    return admin.make_admin(DEMO_ADMIN_EMAIL)


# Passwords that earlier versions printed in the launcher and the README. Anyone could read them, so a demo account
# that still uses one is set to the fixed password in .env, or locked until one is added there.
PUBLISHED_DEMO_PASSWORDS = ('rukh-demo-2026',)
DEMO_DETAILS_FILE = 'demo-accounts.txt'


def save_demo_details() -> Path:
    """Note the demo student's email in the private data folder. The password is never written here: it lives only in
    .env (RUKH_DEMO_PASSWORD)."""
    path = get_settings().ensure_data_dir() / DEMO_DETAILS_FILE
    path.write_text(f'  Demo student:  {DEMO_EMAIL}   password: the one set in RUKH_DEMO_PASSWORD in .env\n',
                    encoding='utf-8')
    private(path)
    return path


def secure_demo_accounts() -> str | None:
    """A demo account that still uses a published password gets the fixed password from .env, or is locked (it cannot
    sign in) until one is added there. Rukh never makes up a password. Returns a message for the Rukh window, or None
    when nothing needed to change."""
    with session_scope() as session:
        users = session.exec(select(User).where(col(User.email).in_([DEMO_EMAIL, DEMO_ADMIN_EMAIL]))).all()
        exposed = [u.email for u in users if any(auth.verify_password(u.password_hash, p)
                                                  for p in PUBLISHED_DEMO_PASSWORDS)]
    if not exposed:
        return None
    lines = apply_fixed_accounts()
    still = []
    with session_scope() as session:
        for user in session.exec(select(User).where(col(User.email).in_(exposed))).all():
            if any(auth.verify_password(user.password_hash, p) for p in PUBLISHED_DEMO_PASSWORDS):
                user.password_hash = None  # locked: no password works until .env sets one
                user.session_key = auth.new_session_key()
                session.add(user)
                still.append(user.email or '')
    if still:
        return (f'{", ".join(still)} used a password printed in an earlier version, so it is locked. Add '
                'RUKH_DEMO_PASSWORD to .env and start Rukh again to use it.')
    return 'The demo accounts used a password printed in an earlier version. They now use the passwords in .env. ' + \
        ' '.join(line for line in lines if line.startswith('Check:'))


def administrators() -> list[tuple[str, str]]:
    """Name and email of every administrator, for the safety check before sharing."""
    with session_scope() as session:
        rows = session.exec(select(User).where(col(User.is_admin).is_(True))).all()
        return [(u.name, u.email or '') for u in rows]


OWNER_NAME = 'Muhammad Muaz'


def owner_email() -> str:
    return auth.normalise_email(get_settings().admin_email)


def _owner() -> User | None:
    with session_scope() as session:
        return session.exec(select(User).where(User.email == owner_email())).first()


def owner_ready() -> bool:
    """True when the owner's administrator account exists."""
    user = _owner()
    return bool(user and user.is_admin)


def owner_exists() -> bool:
    return _owner() is not None


def setup_owner(password: str | None = None) -> User:
    """The administrator account of the person who runs this copy of Rukh. The old demo administrator, whose password
    nobody chose, is removed once the owner can sign in.

    Anyone can sign up with any email address, so an ordinary account that already uses the owner's email may not be
    the owner's. It only becomes the administrator together with the password given here, which replaces its old one
    and signs it out everywhere. An existing administrator keeps its password."""
    from rukh.services import admin

    email = owner_email()
    existing = _owner()
    if existing is None or not existing.is_admin:
        if password is None:
            raise auth.AuthError('Choose a password for the administrator account.')
        if existing is None:
            auth.create_account(OWNER_NAME, email, password, adult=True, terms=True)
        else:
            auth.reset_password(email, password)
    user = admin.make_admin(email)
    if email != DEMO_ADMIN_EMAIL:
        _remove_demo_admin()
    return user


ADMIN_DETAILS_FILE = 'admin-account.txt'


def forget_admin_details() -> None:
    """Remove the administrator password file that versions before October 2026 wrote. The password now lives only
    in .env (RUKH_ADMIN_PASSWORD)."""
    (get_settings().ensure_data_dir() / ADMIN_DETAILS_FILE).unlink(missing_ok=True)


# Fixed accounts


def _find(email: str) -> User | None:
    with session_scope() as session:
        return session.exec(select(User).where(User.email == email)).first()


def _move_old_demo_student() -> None:
    """The demo student signed in as muaz.rajput@example.com before October 2026. Its account, with its profile and
    history, moves to the new email, unless an account already uses that email."""
    if _find(DEMO_EMAIL) is not None:
        return
    with session_scope() as session:
        for old in OLD_DEMO_EMAILS:
            user = session.exec(select(User).where(User.email == old)).first()
            if user is not None:
                user.email = DEMO_EMAIL
                session.add(user)
                return


def _set_fixed_password(email: str, password: str) -> bool:
    """Make the account's password the fixed one. Returns True when it had to change (which also signs the account
    out everywhere, as any password change does)."""
    user = _find(email)
    if user is None or auth.verify_password(user.password_hash, password):
        return False
    auth.reset_password(email, password)
    return True


def apply_fixed_accounts() -> list[str]:
    """Set up the demo student and the administrator from .env, every time Rukh starts: the same emails and the same
    passwords (RUKH_DEMO_PASSWORD and RUKH_ADMIN_PASSWORD), never random ones. Returns lines for the Rukh window,
    which name the accounts but never show a password."""
    settings = get_settings()
    lines: list[str] = []
    admin_email = owner_email()
    if admin_email == DEMO_EMAIL:
        return [f'Check: RUKH_ADMIN_EMAIL is the demo student\'s email ({DEMO_EMAIL}). Use a different email for the '
                'administrator in .env.']
    _move_old_demo_student()

    student = settings.demo_password
    if student:
        try:
            auth.check_password(student)
            if _find(DEMO_EMAIL) is None:
                create_demo_account(student)
            else:
                _set_fixed_password(DEMO_EMAIL, student)
            save_demo_details()
            lines.append(f'Student account: {DEMO_EMAIL}, with the password in .env (RUKH_DEMO_PASSWORD).')
        except auth.AuthError as error:
            lines.append(f'Check: RUKH_DEMO_PASSWORD in .env was not used. {error}')
    else:
        lines.append(f'Check: no student password in .env. Add RUKH_DEMO_PASSWORD=your-password so {DEMO_EMAIL} '
                     'always signs in with it.')

    admin_password = settings.admin_password
    if admin_password:
        try:
            auth.check_password(admin_password)
            if owner_ready():
                _set_fixed_password(admin_email, admin_password)
            else:
                setup_owner(admin_password)
            forget_admin_details()  # an old random password, no longer in use
            lines.append(f'Administrator: {admin_email}, with the password in .env (RUKH_ADMIN_PASSWORD).')
        except auth.AuthError as error:
            lines.append(f'Check: RUKH_ADMIN_PASSWORD in .env was not used. {error}')
    else:
        lines.append(f'Check: no administrator password in .env. Add RUKH_ADMIN_PASSWORD=your-password so '
                     f'{admin_email} always signs in with it.')
    return lines


def fixed_password(email: str | None) -> bool:
    """Whether this account's password is set in .env (and accepted), so Rukh restores it at every start."""
    settings = get_settings()
    if not email:
        return False
    if email == DEMO_EMAIL:
        password = settings.demo_password
    elif email == owner_email():
        password = settings.admin_password
    else:
        return False
    try:
        auth.check_password(password)
    except auth.AuthError:
        return False
    return True


def _remove_demo_admin() -> None:
    with session_scope() as session:
        old = session.exec(select(User).where(User.email == DEMO_ADMIN_EMAIL)).first()
        old_id = old.id if old else None
    if old_id is not None:
        auth.delete_user(old_id)
    path = get_settings().ensure_data_dir() / DEMO_DETAILS_FILE
    if path.exists():
        lines = [line for line in path.read_text(encoding='utf-8').splitlines(keepends=True)
                 if DEMO_ADMIN_EMAIL not in line]
        path.write_text(''.join(lines), encoding='utf-8')
        private(path)
