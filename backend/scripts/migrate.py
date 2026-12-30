"""Run database migrations during the Vercel build (vercel.json buildCommand).

Uses POSTGRES_URL_NON_POOLING from the Supabase/Neon integration (or TALLY_MIGRATION_DATABASE_URL), so the
database password never has to be copied by hand. Does nothing when no Postgres database is configured,
e.g. in preview builds without a database.

The database can be ahead of the code being built: a preview build of an open pull request has already added
that pull request's columns. Alembic then stops with "Can't locate revision". If the database still has every
table and column this version uses, there is nothing to migrate and the build goes on; if not, it fails as before.
"""
import os
import sys

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def ahead(cfg: Config, url: str) -> bool:
    """Is the database at a revision this version doesn't have, with everything this version needs in it?"""
    sys.path.insert(0, ROOT)
    from app import models  # noqa: F401  (registers every table)
    from app.db import Base, make_engine
    known = {r.revision for r in ScriptDirectory.from_config(cfg).walk_revisions()}
    engine = make_engine(url)
    try:
        with engine.connect() as c:
            if set(MigrationContext.configure(c).get_current_heads()) <= known:
                return False
            db = inspect(c)
            have = {t: {x["name"] for x in db.get_columns(t)} for t in db.get_table_names()}
    finally:
        engine.dispose()
    missing = [f"{t.name}.{col.name}" for t in Base.metadata.sorted_tables for col in t.columns
               if col.name not in have.get(t.name, set())]
    if missing:
        print("migrate: the database is at another branch's revision and lacks", ", ".join(missing))
    return not missing


def main() -> int:
    url = (os.environ.get("TALLY_MIGRATION_DATABASE_URL") or os.environ.get("POSTGRES_URL_NON_POOLING")
           or os.environ.get("TALLY_DATABASE_URL") or os.environ.get("POSTGRES_URL") or "")
    if not url.startswith(("postgres://", "postgresql")):
        print("migrate: no PostgreSQL database configured, skipping")
        return 0
    cfg = Config(os.path.join(ROOT, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(ROOT, "migrations"))
    os.environ.setdefault("TALLY_MIGRATION_DATABASE_URL", url)
    if ahead(cfg, url):
        print("migrate: the database is ahead of this version and has all it needs, leaving it alone")
        return 0
    command.upgrade(cfg, "head")
    print("migrate: database is up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
