"""Database engine configuration with enterprise connection pooling and thread-safe schema init."""
from __future__ import annotations

import logging
import threading
from collections.abc import Iterator
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings

logger = logging.getLogger("aerosense.db")

settings = get_settings()
DATABASE_URL = settings.database_url

_connect_args: dict[str, bool] = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
_engine_kwargs: dict[str, Any] = {"connect_args": _connect_args}

if DATABASE_URL == "sqlite:///:memory:":
    _engine_kwargs["poolclass"] = StaticPool
elif not DATABASE_URL.startswith("sqlite"):
    _engine_kwargs.update({
        "pool_size": settings.db_pool_size,
        "max_overflow": settings.db_max_overflow,
        "pool_pre_ping": True,
        "pool_recycle": settings.db_pool_recycle,
    })

engine = create_engine(DATABASE_URL, **_engine_kwargs)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

_init_lock = threading.Lock()
_initialized_urls: set[str] = set()


class Base(DeclarativeBase):
    """Base declarative class for all SQLAlchemy ORM models."""

    pass


def init_db() -> None:
    """Initialize database tables safely once per engine URL and check persistent mount safety."""
    from app import models  # noqa: F401

    engine_url = str(engine.url)
    with _init_lock:
        if engine_url in _initialized_urls and not engine_url.endswith(":memory:"):
            return

        if settings.environment == "production" and DATABASE_URL.startswith("sqlite"):
            db_path = DATABASE_URL.replace("sqlite:///", "")
            is_mounted = any(db_path.startswith(p) for p in ("/data", "/mnt", "/var/lib", "C:\\data"))
            if not is_mounted:
                logger.warning(
                    "OPERATIONAL RISK NOTICE: Running file-based SQLite in production container without a persistent volume mount. "
                    "For high-availability production, configure PostgreSQL or mount a persistent volume at /data."
                )

        Base.metadata.create_all(bind=engine)
        _initialized_urls.add(engine_url)


def get_db() -> Iterator[Session]:
    """Ensure schema initialization and yield a transactional SQLAlchemy database session."""
    init_db()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
