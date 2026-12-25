"""The phone test app (docs/05-deployment/Phone-Test-App.md): who can join, and moving its database between branches."""
import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import Settings, get_settings
from app.db import get_db, make_engine
from app.main import app
from scripts import phone_test

PG = os.environ.get("TALLY_TEST_POSTGRES_URL")
ENV = {"TALLY_PHONE_TEST": "1", "TALLY_ALLOWED_EMAILS": "dev@example.com"}


@pytest.mark.parametrize("missing", list(ENV))
def test_build_refuses_outside_the_test_project(missing):
    with pytest.raises(phone_test.Refused):
        phone_test.check_project({**ENV, missing: ""})
    phone_test.check_project(ENV)


def test_build_refuses_without_a_database():
    with pytest.raises(phone_test.Refused):
        phone_test.database_url({"TALLY_DATABASE_URL": "sqlite:///./tally.db"})


def test_only_listed_emails_can_sign_up(db):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_settings] = lambda: Settings(allowed_emails="Dev@Example.com, two@example.com")
    try:
        with TestClient(app) as c:
            def join(email):
                return c.post("/auth/register", json={"email": email, "password": "long-enough-pass-1"}).status_code
            assert join("stranger@example.com") == 403
            assert join("dev@example.com") == 201
            app.dependency_overrides[get_settings] = lambda: Settings(allowed_emails="")
            assert join("stranger@example.com") == 201       # the real app stays open to everyone
    finally:
        app.dependency_overrides.clear()


@pytest.fixture()
def pg(monkeypatch):
    if not PG:
        pytest.skip("needs PostgreSQL")
    eng = make_engine(PG)

    def wipe():
        with eng.begin() as c:
            for s in c.scalars(text("SELECT nspname FROM pg_namespace WHERE nspname = 'public' "
                                    "OR nspname = 'tally_phone_test' OR nspname LIKE 'stash%'")).all():
                c.execute(text(f'DROP SCHEMA "{s}" CASCADE'))
            c.execute(text("CREATE SCHEMA public"))
    wipe()
    for k, v in {**ENV, "TALLY_MIGRATION_DATABASE_URL": PG}.items():
        monkeypatch.setenv(k, v)
    yield eng
    wipe()
    eng.dispose()


def _add_user(eng, email="dev@example.com"):
    with eng.begin() as c:
        c.execute(text("INSERT INTO users (email, password_hash, llm_opt_in, security_discards, created_at, token_version) "
                       "VALUES (:e, 'hash', false, 0, now(), 3)"), {"e": email})


def test_switching_branches_keeps_sign_ins_and_data(pg):
    assert phone_test.main() == 0
    _add_user(pg)
    assert phone_test.main() == 0                       # same branch again: nothing moves
    with pg.begin() as c:
        head = c.scalar(text("SELECT version_num FROM alembic_version"))
        c.execute(text("UPDATE users SET full_name = 'On another branch'"))
        c.execute(text("UPDATE alembic_version SET version_num = 'otherbranch1'"))   # as another branch leaves it

    assert phone_test.main() == 0                       # back on this one: starts empty, sign-in carried over
    with pg.connect() as c:
        assert c.scalar(text("SELECT version_num FROM alembic_version")) == head
        assert c.execute(text("SELECT id, email, password_hash, token_version FROM users")).all() == \
            [(1, "dev@example.com", "hash", 3)]
        assert c.scalar(text("SELECT count(*) FROM pots")) == 2
        assert c.scalar(text("SELECT full_name FROM stash_otherbranch1.users")) == "On another branch"
    _add_user(pg, "two@example.com")                    # ids carry on after the copied ones

    with pg.begin() as c:                               # the other branch builds again, then this one
        c.execute(text(f"ALTER SCHEMA public RENAME TO stash_{head}"))
        c.execute(text("ALTER SCHEMA stash_otherbranch1 RENAME TO public"))
    assert phone_test.main() == 0
    with pg.connect() as c:
        assert c.scalar(text("SELECT count(*) FROM users")) == 2      # this branch's own data came back


def test_refuses_a_database_that_already_has_users(pg):
    from scripts import migrate
    assert migrate.main() == 0
    _add_user(pg)
    assert phone_test.main() == 1
    with pg.connect() as c:
        assert c.scalar(text("SELECT count(*) FROM users")) == 1
        assert not c.scalar(text("SELECT EXISTS (SELECT 1 FROM pg_namespace WHERE nspname = 'tally_phone_test')"))


def test_preview_builds_never_migrate(monkeypatch):
    from scripts import migrate
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.setenv("TALLY_MIGRATION_DATABASE_URL", "postgresql://nobody@127.0.0.1:1/none")
    monkeypatch.setattr(migrate.command, "upgrade", lambda *a: pytest.fail("a preview build touched the database"))
    assert migrate.main() == 0
