"""Engine and session handling. SQLite runs in WAL mode with foreign keys switched on."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, create_engine

from rukh.config import get_settings, private

_engine: Engine | None = None


def _sqlite_pragmas(dbapi_connection: Any, _record: Any) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute('PRAGMA journal_mode=WAL')
    cursor.execute('PRAGMA foreign_keys=ON')
    cursor.execute('PRAGMA synchronous=NORMAL')
    cursor.execute('PRAGMA busy_timeout=5000')
    cursor.close()


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        settings = get_settings()
        url = settings.db_url
        connect_args: dict[str, Any] = {}
        if url.startswith('sqlite'):
            settings.ensure_data_dir()
            connect_args['check_same_thread'] = False
        _engine = create_engine(url, connect_args=connect_args)
        if url.startswith('sqlite'):
            event.listen(_engine, 'connect', _sqlite_pragmas)
    return _engine


def reset_engine() -> None:
    """Dispose of the current engine so the next call builds one from fresh settings."""
    global _engine
    if _engine is not None:
        _engine.dispose()
    _engine = None


def init_db() -> list[str]:
    """Create missing tables and add columns that newer versions introduced. Returns the columns added."""
    from rukh.db import models  # noqa: F401  (registers the tables)

    engine = get_engine()
    SQLModel.metadata.create_all(engine)
    added = upgrade_schema(engine)
    database = engine.url.database if engine.dialect.name == 'sqlite' else None
    if database and database != ':memory:':
        private(Path(database))
    return added


def _default_sql(column: Any) -> str | None:
    default = column.default.arg if column.default is not None and not callable(column.default.arg) else None
    if isinstance(default, bool):
        return '1' if default else '0'
    if isinstance(default, (int, float)):
        return str(default)
    if isinstance(default, str):
        return "'" + default.replace("'", "''") + "'"
    return None


def upgrade_schema(engine: Engine) -> list[str]:
    """Add columns missing from existing SQLite tables, so a database from an earlier version keeps working.

    Only additive changes are handled: new columns get their model default. Removing or renaming columns needs a
    proper migration.
    """
    if engine.dialect.name != 'sqlite':
        return []
    added: list[str] = []
    with engine.begin() as connection:
        for table in SQLModel.metadata.sorted_tables:
            rows = connection.exec_driver_sql(f'PRAGMA table_info("{table.name}")').fetchall()
            existing = {row[1] for row in rows}
            if not existing:
                continue
            for column in table.columns:
                if column.name in existing:
                    continue
                sql_type = column.type.compile(dialect=engine.dialect)
                default = _default_sql(column)
                clause = f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {sql_type}'
                if default is not None:
                    clause += f' NOT NULL DEFAULT {default}' if not column.nullable else f' DEFAULT {default}'
                connection.exec_driver_sql(clause)
                added.append(f'{table.name}.{column.name}')
    return added


@contextmanager
def session_scope() -> Iterator[Session]:
    """A session that commits on success and rolls back on error."""
    with Session(get_engine(), expire_on_commit=False) as session:
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
