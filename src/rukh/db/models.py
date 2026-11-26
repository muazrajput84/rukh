"""Database tables.

Reference data (skills, occupations and the links between them) is loaded from the starter catalogue.
Everything else belongs to a user and is removed with that user.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import JSON, Column, UniqueConstraint
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    """Current time as an aware UTC datetime. Stored as UTC and returned as UTC."""
    return datetime.now(UTC)


class Meta(SQLModel, table=True):
    __tablename__ = 'meta'

    key: str = Field(primary_key=True, max_length=64)
    value: str = Field(default='', max_length=512)


class Skill(SQLModel, table=True):
    __tablename__ = 'skills'

    id: int | None = Field(default=None, primary_key=True)
    key: str = Field(index=True, unique=True, max_length=80)
    label: str = Field(max_length=120)
    kind: str = Field(default='technical', max_length=16)
    proper: bool = False
    aliases: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    related: dict[str, float] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    source: str = Field(default='starter', max_length=32)
    # Left out of the catalogue after a switch to another one. The row stays, because profiles may point at it.
    retired: bool = False


class Occupation(SQLModel, table=True):
    __tablename__ = 'occupations'

    id: int | None = Field(default=None, primary_key=True)
    key: str = Field(index=True, unique=True, max_length=80)
    title: str = Field(max_length=160)
    field: str = Field(max_length=80)
    isco08: str = Field(max_length=8)
    summary: str = Field(default='', max_length=600)
    tasks: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    education_level: int = 4
    education_fields: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    regulated: bool = False
    riasec: dict[str, int] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    source: str = Field(default='starter', max_length=32)
    # A career left out of a newer catalogue is kept, hidden, while students still have it as a target, saved career,
    # roadmap or feedback, so switching catalogues never deletes their progress.
    retired: bool = False
    is_new: bool = False


class OccupationSkill(SQLModel, table=True):
    __tablename__ = 'occupation_skills'

    occupation_id: int = Field(foreign_key='occupations.id', primary_key=True, ondelete='CASCADE')
    skill_id: int = Field(foreign_key='skills.id', primary_key=True, ondelete='CASCADE')
    weight: float = 0.5
    essential: bool = False


class User(SQLModel, table=True):
    __tablename__ = 'users'

    id: int | None = Field(default=None, primary_key=True)
    email: str | None = Field(default=None, index=True, unique=True, max_length=254)
    name: str = Field(max_length=120)
    password_hash: str | None = Field(default=None, max_length=256)
    # Random value kept in the signed-in browser's session. Changing it signs the account out everywhere.
    session_key: str = Field(default='', max_length=64)
    is_guest: bool = False
    is_admin: bool = False
    headline: str = Field(default='', max_length=160)
    theme: str = Field(default='light', max_length=8)
    text_size: str = Field(default='default', max_length=8)
    reduce_motion: bool = False
    balance: int = 35
    weekly_hours: int = 6
    ai_local_only: bool = False
    ai_use_profile: bool = True
    chat_history: bool = True
    # Talk to Rukh: off until the person agrees to send their recordings to be written down.
    ai_voice: bool = False
    # The voice Rukh speaks with, the same in English and Urdu: 'female' or 'male'.
    voice_gender: str = Field(default='female', max_length=8)
    target_occupation_id: int | None = Field(default=None, foreign_key='occupations.id', ondelete='SET NULL')
    adult_confirmed: bool = False
    terms_accepted_at: datetime | None = None
    plan: str = Field(default='', max_length=8)
    semester: str = Field(default='', max_length=12)
    onboarded: bool = False
    # How many times the person has signed in, so Home says "Welcome" on the first visit and "Welcome back" after.
    sign_ins: int = 0
    created_at: datetime = Field(default_factory=utcnow)
    last_seen_at: datetime = Field(default_factory=utcnow)


class UserSkill(SQLModel, table=True):
    __tablename__ = 'user_skills'

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key='users.id', index=True, ondelete='CASCADE')
    skill_id: int | None = Field(default=None, foreign_key='skills.id', ondelete='SET NULL')
    label: str = Field(max_length=120)
    source: str = Field(default='typed', max_length=16)
    created_at: datetime = Field(default_factory=utcnow)


class Education(SQLModel, table=True):
    __tablename__ = 'education'

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key='users.id', index=True, ondelete='CASCADE')
    title: str = Field(max_length=160)
    institution: str = Field(default='', max_length=160)
    level: int = 4
    field: str = Field(default='other', max_length=40)
    # The degree chosen ('associate', 'bachelor', 'ms', 'mphil', 'phd') and the programme from disciplines.json,
    # for example 'mathematics'. Entries saved before October 2026 have neither and show their level and field.
    degree: str = Field(default='', max_length=12)
    discipline: str = Field(default='', max_length=40)
    start_year: int | None = None
    end_year: int | None = None
    in_progress: bool = False
    created_at: datetime = Field(default_factory=utcnow)


class InterestResult(SQLModel, table=True):
    __tablename__ = 'interest_results'

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key='users.id', index=True, unique=True, ondelete='CASCADE')
    instrument: str = Field(default='rukh-30', max_length=32)
    answers: list[Any] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    scores: dict[str, int] | None = Field(default=None, sa_column=Column(JSON, nullable=True))
    code: str | None = Field(default=None, max_length=3)
    completed_at: datetime | None = None
    updated_at: datetime = Field(default_factory=utcnow)


class MatchFeedback(SQLModel, table=True):
    __tablename__ = 'match_feedback'
    __table_args__ = (UniqueConstraint('user_id', 'occupation_id'),)

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key='users.id', index=True, ondelete='CASCADE')
    occupation_id: int = Field(foreign_key='occupations.id', ondelete='CASCADE')
    vote: str = Field(max_length=8)
    created_at: datetime = Field(default_factory=utcnow)


class SavedCareer(SQLModel, table=True):
    __tablename__ = 'saved_careers'
    __table_args__ = (UniqueConstraint('user_id', 'occupation_id'),)

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key='users.id', index=True, ondelete='CASCADE')
    occupation_id: int = Field(foreign_key='occupations.id', ondelete='CASCADE')
    created_at: datetime = Field(default_factory=utcnow)


class RoadmapTask(SQLModel, table=True):
    """Progress on one roadmap task for one career. Keys look like 'skill:power-bi' or 'project:sales-dashboard'."""

    __tablename__ = 'roadmap_tasks'
    __table_args__ = (UniqueConstraint('user_id', 'occupation_id', 'task_key'),)

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key='users.id', index=True, ondelete='CASCADE')
    occupation_id: int = Field(foreign_key='occupations.id', ondelete='CASCADE')
    task_key: str = Field(max_length=120)
    done: bool = False
    done_at: datetime | None = None
    created_at: datetime = Field(default_factory=utcnow)


class CVUpload(SQLModel, table=True):
    __tablename__ = 'cv_uploads'

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key='users.id', index=True, unique=True, ondelete='CASCADE')
    filename: str = Field(max_length=200)
    text: str = Field(default='')
    pages: int = 0
    skills_found: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    uploaded_at: datetime = Field(default_factory=utcnow)


class Resume(SQLModel, table=True):
    __tablename__ = 'resumes'

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key='users.id', index=True, unique=True, ondelete='CASCADE')
    template: str = Field(default='classic', max_length=16)
    data: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    updated_at: datetime = Field(default_factory=utcnow)


class ATSCheck(SQLModel, table=True):
    __tablename__ = 'ats_checks'

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key='users.id', index=True, ondelete='CASCADE')
    job_title: str = Field(default='', max_length=160)
    job_text: str = Field(default='')
    resume_source: str = Field(default='builder', max_length=16)
    score: int = 0
    report: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utcnow)


class CoverLetter(SQLModel, table=True):
    __tablename__ = 'cover_letters'

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key='users.id', index=True, ondelete='CASCADE')
    job_title: str = Field(default='', max_length=160)
    company: str = Field(default='', max_length=160)
    tone: str = Field(default='formal', max_length=16)
    length: str = Field(default='short', max_length=16)
    text: str = Field(default='')
    created_at: datetime = Field(default_factory=utcnow)


class InterviewSession(SQLModel, table=True):
    __tablename__ = 'interview_sessions'

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key='users.id', index=True, ondelete='CASCADE')
    occupation_key: str = Field(default='', max_length=80)
    questions: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    role: str = Field(default='', max_length=120)
    kind: str = Field(default='', max_length=16)
    level: str = Field(default='entry', max_length=16)
    question_count: int = 5
    overall: float | None = None
    report: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utcnow)
    ended_at: datetime | None = None


class InterviewAnswer(SQLModel, table=True):
    __tablename__ = 'interview_answers'
    __table_args__ = (UniqueConstraint('session_id', 'position'),)

    id: int | None = Field(default=None, primary_key=True)
    session_id: int = Field(foreign_key='interview_sessions.id', index=True, ondelete='CASCADE')
    user_id: int = Field(foreign_key='users.id', index=True, ondelete='CASCADE')
    position: int = 0
    answer: str = Field(default='')
    scores: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    overall: float = 0.0
    skipped: bool = False
    reported: bool = False
    created_at: datetime = Field(default_factory=utcnow)


class ChatThread(SQLModel, table=True):
    __tablename__ = 'chat_threads'

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key='users.id', index=True, ondelete='CASCADE')
    title: str = Field(default='New chat', max_length=160)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class ChatMessage(SQLModel, table=True):
    __tablename__ = 'chat_messages'

    id: int | None = Field(default=None, primary_key=True)
    thread_id: int = Field(foreign_key='chat_threads.id', index=True, ondelete='CASCADE')
    user_id: int = Field(foreign_key='users.id', index=True, ondelete='CASCADE')
    role: str = Field(max_length=16)
    content: str = Field(default='')
    sources: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    provider: str = Field(default='', max_length=32)
    latency_ms: int = 0
    vote: str | None = Field(default=None, max_length=8)
    report: str | None = Field(default=None, max_length=500)
    created_at: datetime = Field(default_factory=utcnow)


class LearningResource(SQLModel, table=True):
    __tablename__ = 'learning_resources'

    id: int | None = Field(default=None, primary_key=True)
    key: str = Field(index=True, unique=True, max_length=120)
    skill_key: str = Field(index=True, max_length=80)
    title: str = Field(max_length=200)
    provider: str = Field(max_length=120)
    url: str = Field(max_length=500)
    kind: str = Field(default='course', max_length=16)
    hours: float = 4.0
    pakistan: bool = False
    active: bool = True
    source: str = Field(default='curated', max_length=16)
    last_checked_at: datetime | None = None
    last_status: int | None = None


class AuditLog(SQLModel, table=True):
    __tablename__ = 'audit_log'

    id: int | None = Field(default=None, primary_key=True)
    actor_id: int | None = Field(default=None, foreign_key='users.id', ondelete='SET NULL')
    actor: str = Field(default='system', max_length=254)
    action: str = Field(max_length=80)
    detail: str = Field(default='', max_length=500)
    created_at: datetime = Field(default_factory=utcnow)


class UsageEvent(SQLModel, table=True):
    """Anonymous usage counters. No user id is stored."""

    __tablename__ = 'usage_events'

    id: int | None = Field(default=None, primary_key=True)
    kind: str = Field(index=True, max_length=40)
    value: float | None = None
    created_at: datetime = Field(default_factory=utcnow, index=True)


# Study abroad


class StudyProfile(SQLModel, table=True):
    """The details scholarship fit is worked out from. Only what the published rules ask about is kept."""

    __tablename__ = 'study_profiles'

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key='users.id', index=True, unique=True, ondelete='CASCADE')
    degree: str = Field(default='', max_length=120)
    stage: str = Field(default='studying', max_length=16)
    graduation_year: int | None = None
    # The day the degree finishes or finished, when the student chose one on the calendar.
    graduation_date: date | None = None
    cgpa: float | None = None
    cgpa_scale: float = 4.0
    field: str = Field(default='computing', max_length=40)
    discipline: str = Field(default='', max_length=40)  # the programme from disciplines.json, when chosen
    target_level: str = Field(default='master', max_length=16)
    english_test: str = Field(default='none', max_length=16)
    english_score: str = Field(default='', max_length=16)
    english_date: date | None = None
    has_gre: bool = False
    birth_year: int | None = None
    experience_years: float = 0.0
    show_women_only: bool = False
    regions: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    name_passport: str = Field(default='', max_length=120)
    name_documents: str = Field(default='', max_length=120)
    updated_at: datetime = Field(default_factory=utcnow)


class SavedScholarship(SQLModel, table=True):
    __tablename__ = 'saved_scholarships'
    __table_args__ = (UniqueConstraint('user_id', 'key'),)

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key='users.id', index=True, ondelete='CASCADE')
    key: str = Field(max_length=120)
    status: str = Field(default='saved', max_length=16)
    note: str = Field(default='', max_length=500)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class ScholarshipReview(SQLModel, table=True):
    """When an administrator last checked a programme against its official source. No user data."""

    __tablename__ = 'scholarship_reviews'

    key: str = Field(primary_key=True, max_length=120)
    status: str = Field(default='ok', max_length=16)
    checked_on: date | None = None
    note: str = Field(default='', max_length=300)
    active: bool = True


class VaultItem(SQLModel, table=True):
    """One line of the document checklist. Identity documents keep only a status and an expiry date."""

    __tablename__ = 'vault_items'
    __table_args__ = (UniqueConstraint('user_id', 'key'),)

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key='users.id', index=True, ondelete='CASCADE')
    key: str = Field(max_length=40)
    status: str = Field(default='missing', max_length=16)
    expires_on: date | None = None
    note: str = Field(default='', max_length=300)
    updated_at: datetime = Field(default_factory=utcnow)


class VaultFile(SQLModel, table=True):
    """A file kept for an application document. The file itself lives in the data folder, never in the database."""

    __tablename__ = 'vault_files'

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key='users.id', index=True, ondelete='CASCADE')
    item_key: str = Field(max_length=40)
    filename: str = Field(max_length=200)
    stored_name: str = Field(max_length=80)
    size: int = 0
    uploaded_at: datetime = Field(default_factory=utcnow)


class Statement(SQLModel, table=True):
    """A statement of purpose or motivation letter, written in five parts by the student."""

    __tablename__ = 'statements'

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key='users.id', index=True, ondelete='CASCADE')
    kind: str = Field(default='sop', max_length=16)
    title: str = Field(default='', max_length=160)
    scholarship_key: str = Field(default='', max_length=120)
    word_limit: int = 800
    parts: dict[str, str] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Referee(SQLModel, table=True):
    __tablename__ = 'referees'

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key='users.id', index=True, ondelete='CASCADE')
    name: str = Field(max_length=120)
    role: str = Field(default='', max_length=160)
    relation: str = Field(default='', max_length=160)
    status: str = Field(default='asked', max_length=16)
    asked_on: date | None = None
    agreed_on: date | None = None
    uploaded_on: date | None = None
    points: str = Field(default='', max_length=1000)
    created_at: datetime = Field(default_factory=utcnow)


# Jobs and contact


class JobApplication(SQLModel, table=True):
    __tablename__ = 'job_applications'

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key='users.id', index=True, ondelete='CASCADE')
    role: str = Field(max_length=160)
    organisation: str = Field(default='', max_length=160)
    link: str = Field(default='', max_length=500)
    occupation_key: str = Field(default='', max_length=80)
    stage: str = Field(default='saved', max_length=16)
    applied_on: date | None = None
    next_step: str = Field(default='', max_length=200)
    next_date: date | None = None
    notes: str = Field(default='', max_length=1000)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class LinkedInCheck(SQLModel, table=True):
    """The latest LinkedIn profile check. The pasted text is kept so the person can come back to it."""

    __tablename__ = 'linkedin_checks'

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key='users.id', index=True, unique=True, ondelete='CASCADE')
    occupation_key: str = Field(default='', max_length=80)
    fields: dict[str, str] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    score: int = 0
    passed: int = 0
    report: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utcnow)


class ContactMessage(SQLModel, table=True):
    """A message sent from the About page. Read only by administrators."""

    __tablename__ = 'contact_messages'

    id: int | None = Field(default=None, primary_key=True)
    user_id: int | None = Field(default=None, foreign_key='users.id', ondelete='CASCADE')
    name: str = Field(max_length=120)
    email: str = Field(max_length=254)
    topic: str = Field(default='general', max_length=32)
    message: str = Field(default='', max_length=3000)
    status: str = Field(default='new', max_length=16)
    created_at: datetime = Field(default_factory=utcnow)
