import os

os.environ.setdefault("TALLY_DATABASE_URL", "sqlite://")
os.environ.setdefault("TALLY_SECRET_KEY", "test-secret-key-that-is-at-least-32-bytes")

import pytest
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy import create_engine, event

from app.db import Base
from app.models import User
from app.services import ledger


PG_URL = os.environ.get("TALLY_TEST_POSTGRES_URL")  # e.g. postgres://tally@localhost:54329/tally


@pytest.fixture()
def engine():
    if PG_URL:  # run the same suite on Postgres, the production database
        from app.db import make_engine
        from sqlalchemy import text
        eng = make_engine(PG_URL)
        with eng.begin() as c:  # fresh schema per test
            c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
        Base.metadata.create_all(eng)
        yield eng
        with eng.begin() as c:  # leave the database empty, so the CI migration check starts from nothing
            c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
        eng.dispose()
        return
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(eng, "connect")
    def _fk(dbapi_conn, _):
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def db(engine):
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    yield session
    session.close()


def make_user(db, email="a@example.com"):
    u = User(email=email, password_hash="x")
    db.add(u)
    db.flush()
    ledger.ensure_system_pots(db, u.id)
    db.commit()
    return u


@pytest.fixture()
def user(db):
    return make_user(db)


def first_account(client, headers) -> int:
    """With several accounts a pot must name its home account (REQ-LED-14)."""
    rows = client.get("/accounts", headers=headers).json()
    return rows[0]["id"] if rows else None
