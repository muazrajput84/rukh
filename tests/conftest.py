from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from rukh.config import Settings, reset_settings
from rukh.db.engine import reset_engine
from rukh.services import auth, limits
from rukh.services.catalog import invalidate_catalog

# Tests never read the .env file of the computer they run on, so its passwords and keys cannot change the results.
Settings.model_config['env_file'] = None


@pytest.fixture(autouse=True)
def fresh_database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Every test gets its own data folder and database, and no RUKH_ setting from the computer's environment."""
    for name in [n for n in os.environ if n.startswith('RUKH_')]:
        monkeypatch.delenv(name)
    monkeypatch.setenv('RUKH_DATA_DIR', str(tmp_path / 'var'))
    monkeypatch.setenv('RUKH_DATABASE_URL', '')
    monkeypatch.setenv('RUKH_STORAGE_SECRET', 'test-secret')
    monkeypatch.setenv('RUKH_OPEN_BROWSER', 'false')
    monkeypatch.setenv('RUKH_ALLOWED_HOSTS', 'test,testserver')
    reset_settings()
    reset_engine()
    invalidate_catalog()
    auth.throttle._state.clear()
    auth.email_throttle._state.clear()
    limits.reset_all()
    from rukh.services import admin

    admin.forget_top_matches()
    yield tmp_path
    reset_engine()
    invalidate_catalog()
    reset_settings()


@pytest.fixture
def db() -> None:
    """Tables created and the starter catalogue loaded."""
    from rukh.services.account import prepare_database

    prepare_database()


AYESHA_SKILLS = ('Python', 'SQL', 'Microsoft Excel', 'Tableau', 'Statistics', 'Data cleaning', 'Machine learning',
                 'Git', 'Data visualisation', 'Report writing', 'Presenting findings', 'Teamwork')
AYESHA_ANSWERS = (1, 4, 2, 3, 3, 4, 1, 3, 1, 2, 3, 3, 1, 4, 2, 2, 2, 3, 0, 3, 2, 3, 3, 3, 1, 4, 1, 2, 3, 3)


def make_ayesha(password: str = 'demo-password-1') -> object:
    """A data analysis student used by feature tests: Ayesha Khan, final-year BS Computer Science, aiming for
    Data Analyst. Kept separate from the demo account so the tests do not change when the demo does."""
    from rukh.services import account, interests, profiles

    account.prepare_database()
    user = auth.create_account('Ayesha Khan', 'ayesha.khan@example.com', password, adult=True, terms=True)
    assert user.id is not None
    profiles.update_details(user.id, headline='Final-year BS Computer Science')
    for label in AYESHA_SKILLS:
        profiles.add_skill(user.id, label)
    profiles.save_education(user.id, title='BS Computer Science', institution='University of Southern Punjab, Multan',
                            level=4, field='computing', start_year=2022, end_year=None, in_progress=True)
    profiles.save_education(user.id, title='Intermediate in Computer Science (ICS)', institution='BISE Multan',
                            level=2, field='computing', start_year=2019, end_year=2021, in_progress=False)
    for index, answer in enumerate(AYESHA_ANSWERS):
        interests.save_answer(user.id, index, answer)
    profiles.set_target(user.id, 'data-analyst')
    profiles.set_plan(user.id, 'job', '8th')
    return user


@pytest.fixture(autouse=True)
def patient_user(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sign-in and password checks now run off the event loop, so pages can take a moment longer to change."""
    from nicegui.testing import User

    original = User.should_see

    async def should_see(self: User, *args: object, retries: int = 30, **kwargs: object) -> None:
        await original(self, *args, retries=retries, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(User, 'should_see', should_see)
