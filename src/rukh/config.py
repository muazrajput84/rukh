"""Application settings, read from environment variables and an optional .env file."""

from __future__ import annotations

import contextlib
import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PACKAGE_DIR = Path(__file__).resolve().parent
STARTER_DATA_DIR = PACKAGE_DIR / 'data' / 'starter'
STATIC_DIR = PACKAGE_DIR / 'ui' / 'static'


def private(path: Path) -> None:
    """Let only the person who runs Rukh read a file (the session secret, the database). On Windows the data folder's
    permissions are set by Start Rukh.bat instead."""
    with contextlib.suppress(OSError):
        os.chmod(path, 0o600)


class Settings(BaseSettings):
    """Runtime configuration. Every field can be set with a RUKH_ prefixed environment variable."""

    # An empty value (RUKH_LINKEDIN_MUAZ= in an older .env) keeps the value Rukh ships with.
    model_config = SettingsConfigDict(env_prefix='RUKH_', env_file='.env', env_file_encoding='utf-8', extra='ignore',
                                      env_ignore_empty=True)

    host: str = '127.0.0.1'
    port: int = 8080
    # Extra names Rukh may be opened under, separated by commas (for example rukh.pk or a fixed tunnel name).
    # This computer and *.trycloudflare.com are always allowed.
    allowed_hosts: str = ''
    data_dir: Path = Path('var')
    database_url: str = ''
    storage_secret: str = ''
    # Fixed passwords for the demo student and the administrator account, set in .env (never in the code). Each time
    # Rukh starts it sets both accounts to these passwords, so they never change and are never chosen at random.
    demo_password: str = ''
    admin_email: str = 'muazrajput84@gmail.com'
    # RUKH_OWNER_PASSWORD is the name used on Render before October 2026, and still works.
    admin_password: str = Field(default='', validation_alias=AliasChoices('RUKH_ADMIN_PASSWORD', 'RUKH_OWNER_PASSWORD'))
    open_browser: bool = True
    guest_ttl_hours: int = 24
    remember_days: int = 30
    session_hours: int = 12
    # Sample students in the Admin Console, so its lists and charts show Rukh in use. They cannot sign in. Turn this
    # off (RUKH_SAMPLE_ACCOUNTS=false) before Rukh goes live and they are removed at the next start.
    sample_accounts: bool = True
    max_skills: int = 60
    max_education: int = 8
    chat_retention_days: int = 30

    # Ask Rukh. Keys stay in the environment or .env and are never stored in the database.
    groq_api_key: str = ''
    groq_model: str = 'openai/gpt-oss-20b'
    # Talk to Rukh writes down speech with Groq's Whisper model, using the same Groq key.
    groq_stt_model: str = 'whisper-large-v3-turbo'
    gemini_api_key: str = ''
    gemini_model: str = 'gemini-3.5-flash-lite'
    ollama_url: str = 'http://127.0.0.1:11434'
    ollama_model: str = 'llama3.2:3b'
    ai_timeout_seconds: float = 20.0

    # The About page. The contact email shows in its Contact section and in Help and About; LinkedIn and GitHub buttons
    # appear only for the addresses filled in here.
    contact_email: str = 'muazrajput84@gmail.com'
    linkedin_company: str = ''
    linkedin_muaz: str = 'https://www.linkedin.com/in/muazrajput84/'
    linkedin_rafay: str = ''
    linkedin_huzaifa: str = ''
    github_muaz: str = 'https://github.com/muazrajput84'
    github_rafay: str = ''
    github_huzaifa: str = ''

    @property
    def db_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f'sqlite:///{(self.data_dir / "rukh.db").as_posix()}'

    def ensure_data_dir(self) -> Path:
        """The data folder, readable only by the person who runs Rukh (on Windows Start Rukh.bat sets this)."""
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        if os.name == 'posix':
            with contextlib.suppress(OSError):
                os.chmod(self.data_dir, 0o700)
        return self.data_dir

    def resolve_storage_secret(self) -> str:
        """Return the configured secret, or create one in the data folder on first run."""
        if self.storage_secret:
            return self.storage_secret
        path = self.ensure_data_dir() / 'secret.key'
        if path.exists():
            value = path.read_text(encoding='utf-8').strip()
            if value:
                return value
        value = secrets.token_urlsafe(48)
        path.write_text(value, encoding='utf-8')
        private(path)
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def reset_settings() -> None:
    """Forget cached settings so the next call reads the environment again (used by tests and the CLI)."""
    get_settings.cache_clear()


def catalog_dir() -> Path:
    """The imported catalogue (for example from ESCO) when one exists, otherwise the starter catalogue."""
    imported = get_settings().data_dir / 'catalog'
    if (imported / 'occupations.json').exists() and (imported / 'skills.json').exists():
        return imported
    return STARTER_DATA_DIR
