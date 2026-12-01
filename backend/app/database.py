"""SQLAlchemy database initialization and session dependency."""

from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_data_dir


class Base(DeclarativeBase):
    """Declarative base for all ORM entities."""


_engine = None
_SessionLocal = None
_active_db_path = None


def get_engine():
    """Return (or lazily rebuild if AIP_DATA_DIR changed) the SQLite engine."""
    global _engine, _SessionLocal, _active_db_path
    db_path = get_data_dir() / "aip.db"
    if _engine is None or _active_db_path != db_path:
        _active_db_path = db_path
        _engine = create_engine(
            f"sqlite:///{db_path}",
            connect_args={"check_same_thread": False},
            future=True,
        )
        _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    return _engine


def get_session_factory():
    get_engine()
    return _SessionLocal


def _ensure_sqlite_columns(engine) -> None:
    """Safely add newly introduced columns on existing SQLite installations."""
    migrations = {
        "patient_cases": {
            "created_by_user_id": "INTEGER",
        },
        "cam_builds": {
            "gcode_path": "VARCHAR(512) DEFAULT ''",
            "slicer_profile_path": "VARCHAR(512) DEFAULT ''",
            "fab_bundle_path": "VARCHAR(512) DEFAULT ''",
            "dispatch_log_json": "TEXT DEFAULT '{}'",
        },
    }
    with engine.begin() as conn:
        for table, cols in migrations.items():
            existing = {row[1] for row in conn.execute(text(f"PRAGMA table_info({table})")).fetchall()}
            for col_name, col_ddl in cols.items():
                if col_name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_ddl}"))


def init_db() -> None:
    """Create all database tables if they do not exist and apply additive column migrations."""
    from app import models  # noqa: F401

    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    _ensure_sqlite_columns(engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a database session."""
    SessionLocal = get_session_factory()
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
