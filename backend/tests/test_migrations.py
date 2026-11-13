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
