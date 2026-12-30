"""The Alembic migrations must build exactly the schema the models describe (SRS 6.1)."""
import os

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect

from app.db import Base, make_engine

ROOT = os.path.dirname(os.path.dirname(__file__))


def _run(url, monkeypatch):
    monkeypatch.setenv("TALLY_DATABASE_URL", url)
    from app.config import get_settings
    get_settings.cache_clear() if hasattr(get_settings, "cache_clear") else None
    cfg = Config(os.path.join(ROOT, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(ROOT, "migrations"))
    command.upgrade(cfg, "head")
    eng = make_engine(url)
    with eng.connect() as c:
        diff = compare_metadata(MigrationContext.configure(c, opts={'compare_type': True}), Base.metadata)
        tables = set(inspect(c).get_table_names()) - {"alembic_version"}
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")  # downgrade must leave nothing behind (e.g. Postgres enum types)
    eng.dispose()
    return diff, tables


def test_migrations_match_models(tmp_path, monkeypatch):
    url = os.environ.get("TALLY_TEST_POSTGRES_URL") or f"sqlite:///{tmp_path}/m.db"
    if url.startswith("postgres"):
        from sqlalchemy import text
        eng = make_engine(url)
        with eng.begin() as c:
            c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
        eng.dispose()
    diff, tables = _run(url, monkeypatch)
    assert tables == set(Base.metadata.tables)
    if url.startswith("postgres"):  # SQLite cannot hold the circular FK, so only Postgres is compared exactly
        assert diff == []


def test_a_database_ahead_of_the_code_is_left_alone(tmp_path):
    """An open pull request's preview may have migrated the shared database already (see scripts/migrate.py)."""
    from sqlalchemy import text

    from scripts.migrate import ahead
    url = f"sqlite:///{tmp_path}/ahead.db"
    cfg = Config(os.path.join(ROOT, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(ROOT, "migrations"))
    eng = make_engine(url)

    def at(revision):
        with eng.begin() as c:
            c.execute(text("DROP TABLE IF EXISTS alembic_version"))
            c.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)"))
            c.execute(text("INSERT INTO alembic_version VALUES (:r)"), {"r": revision})
    assert ahead(cfg, url) is False                  # empty: migrate as usual
    Base.metadata.create_all(eng)
    at("c4e1a7d93b52")
    assert ahead(cfg, url) is False                  # a revision this version knows
    at("not_in_this_branch")
    assert ahead(cfg, url) is True
    with eng.begin() as c:
        c.execute(text("ALTER TABLE loans DROP COLUMN kind"))
    assert ahead(cfg, url) is False                  # something is missing: let the build fail
    eng.dispose()
