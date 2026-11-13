"""Database engine and session handling."""
from collections.abc import Iterator

import os

from sqlalchemy import MetaData, create_engine, event
from sqlalchemy.pool import NullPool
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    # Named constraints so Alembic can drop/alter them later (Postgres needs names for that).
    metadata = MetaData(naming_convention={
        "ix": "ix_%(column_0_label)s",
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s",
    })


# Query parameters libpq understands; integrations add others (e.g. Supabase's "supa=", "pgbouncer=")
# that would make psycopg refuse to connect.
_LIBPQ_PARAMS = {"sslmode", "sslrootcert", "sslcert", "sslkey", "connect_timeout", "application_name",
                 "options", "target_session_attrs", "channel_binding", "keepalives", "keepalives_idle"}


def normalize_url(url: str) -> str:
    """Neon/Supabase give postgres:// or postgresql:// URLs; SQLAlchemy needs the psycopg 3 driver name."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            url = "postgresql+psycopg://" + url[len(prefix):]
            parts = urlsplit(url)
            query = [(k, v) for k, v in parse_qsl(parts.query) if k in _LIBPQ_PARAMS]
            return urlunsplit(parts._replace(query=urlencode(query)))
    return url


def make_engine(url: str):
    url = normalize_url(url)
    kwargs = {}
    if not url.startswith("sqlite"):
        kwargs["pool_pre_ping"] = True
        # Transaction-mode poolers (Supabase :6543, Neon -pooler) don't support prepared statements.
        kwargs["connect_args"] = {"prepare_threshold": None}
        if os.environ.get("VERCEL"):
            # Serverless: each invocation may run in a fresh instance, so don't hold connections open.
            # Use Neon's *pooled* connection string (host contains "-pooler").
            kwargs["poolclass"] = NullPool
            kwargs.pop("pool_pre_ping")
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        # SQLite ignores foreign keys unless asked.
        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _):
            dbapi_conn.execute("PRAGMA foreign_keys=ON")
    return engine


engine = make_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
