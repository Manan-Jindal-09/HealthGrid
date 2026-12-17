"""Database engine and session management (synchronous SQLAlchemy 2.x).

FastAPI runs ``def`` (non-async) endpoints in a thread pool, so synchronous
sessions do not block the event loop. Each request gets its own session via
the ``get_db`` dependency, and the session is always closed afterwards.
"""

from collections.abc import Generator
from typing import Annotated

from fastapi import Depends
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

_settings = get_settings()

engine = create_engine(
    _settings.database_url,
    pool_pre_ping=True,  # transparently replace dropped connections
    pool_size=5,
    max_overflow=10,
    echo=_settings.sql_echo,
    connect_args={"connect_timeout": _settings.db_connect_timeout_seconds},
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields one session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()  # anything not committed is rolled back here


# Shorthand for endpoint signatures: ``def endpoint(db: DbSession): ...``
DbSession = Annotated[Session, Depends(get_db)]
