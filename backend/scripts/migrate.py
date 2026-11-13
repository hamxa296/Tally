"""Run database migrations during the Vercel build (vercel.json buildCommand).

Uses POSTGRES_URL_NON_POOLING from the Supabase/Neon integration (or TALLY_MIGRATION_DATABASE_URL), so the
database password never has to be copied by hand. Does nothing when no Postgres database is configured,
e.g. in preview builds without a database.
"""
import os
import sys

from alembic import command
from alembic.config import Config

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main() -> int:
    url = (os.environ.get("TALLY_MIGRATION_DATABASE_URL") or os.environ.get("POSTGRES_URL_NON_POOLING")
           or os.environ.get("TALLY_DATABASE_URL") or os.environ.get("POSTGRES_URL") or "")
    if not url.startswith(("postgres://", "postgresql")):
        print("migrate: no PostgreSQL database configured, skipping")
        return 0
    cfg = Config(os.path.join(ROOT, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(ROOT, "migrations"))
    os.environ.setdefault("TALLY_MIGRATION_DATABASE_URL", url)
    command.upgrade(cfg, "head")
    print("migrate: database is up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
