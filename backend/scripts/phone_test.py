"""Build step of the phone test API (docs/05-deployment/Phone-Test-App.md), used instead of scripts.migrate.

The test app jumps between branches, and each branch has its own migrations. A database that one branch has
migrated can't be opened by another ("Can't locate revision"), so before migrating this swaps schemas:

- a database this branch can't open is set aside as schema stash_<revision>;
- the newest copy it can open is brought back, or an empty one is started with the same sign-ins, so nobody
  has to register again.

It moves whole schemas around, so it refuses to run on anything but a database it made its own while empty.
"""
import os
import sys

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool

from scripts import migrate

MARKER = "tally_phone_test"      # a schema that exists only in the test database
STASH = "stash_"
# Enough to sign in again. Everything else about a user takes this branch's defaults.
SIGN_IN = "id, email, password_hash, full_name, token_version, email_verified"


class Refused(RuntimeError):
    """Not the phone test project, or not the phone test database."""


def database_url(env) -> str:
    """The same choice scripts.migrate makes, but having no database is an error here."""
    url = (env.get("TALLY_MIGRATION_DATABASE_URL") or env.get("POSTGRES_URL_NON_POOLING")
           or env.get("TALLY_DATABASE_URL") or env.get("POSTGRES_URL") or "")
    if not url.startswith(("postgres://", "postgresql")):
        raise Refused("no test database is connected to this project")
    return url


def check_project(env) -> None:
    if env.get("TALLY_PHONE_TEST") != "1":
        raise Refused("TALLY_PHONE_TEST=1 is not set, so this is not the phone test project")
    if not env.get("TALLY_ALLOWED_EMAILS", "").strip():
        raise Refused("TALLY_ALLOWED_EMAILS is empty, so anyone could sign up. List the developers' emails")


def known_revisions() -> list[str]:
    """This branch's migrations, newest first."""
    cfg = Config(os.path.join(migrate.ROOT, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(migrate.ROOT, "migrations"))
    return [r.revision for r in ScriptDirectory.from_config(cfg).walk_revisions()]


def _exists(c, name: str) -> bool:
    return c.scalar(text("SELECT to_regclass(:n)"), {"n": name}) is not None


def claim(c) -> None:
    """Mark an empty database as the test database; refuse one that holds somebody's data."""
    if c.scalar(text("SELECT 1 FROM pg_namespace WHERE nspname = :n"), {"n": MARKER}):
        return
    if _exists(c, "public.users") and c.scalar(text("SELECT EXISTS (SELECT 1 FROM public.users)")):
        raise Refused("this database already has users and was not made for the phone test app. Is it the live one?")
    c.execute(text(f'CREATE SCHEMA "{MARKER}"'))


def swap_schema(c, known: list[str]) -> str | None:
    """Leave `public` in a state this branch can migrate. Returns the schema to copy sign-ins from, if any."""
    current = c.scalar(text("SELECT version_num FROM public.alembic_version")) \
        if _exists(c, "public.alembic_version") else None
    if current is None:
        return None
    stashed = set(c.scalars(text("SELECT nspname FROM pg_namespace")))
    # The newest copy this branch can open, so test data made on a branch is there when it comes back.
    best = next((r for r in known if r == current or STASH + r in stashed), None)
    if best == current:
        return None
    aside = STASH + current
    c.execute(text(f'DROP SCHEMA IF EXISTS "{aside}" CASCADE'))      # an older copy at the same revision
    c.execute(text(f'ALTER SCHEMA public RENAME TO "{aside}"'))
    c.execute(text(f'ALTER SCHEMA "{STASH + best}" RENAME TO public' if best else "CREATE SCHEMA public"))
    print(f"phone test: set {current} aside, " + (f"brought back {best}" if best else "starting an empty database"))
    return aside


def copy_sign_ins(engine, source: str) -> None:
    from sqlalchemy.orm import Session

    from app.models import User
    from app.services import ledger
    with Session(engine, expire_on_commit=False) as db:
        rows = db.execute(text(f'SELECT {SIGN_IN} FROM "{source}".users ORDER BY id')).mappings().all()
        have = {(u.id, u.email) for u in db.query(User)}
        ids, emails = {i for i, _ in have}, {e for _, e in have}
        for row in rows:
            if row["id"] in ids or row["email"] in emails:
                continue
            db.add(User(**row))
            db.flush()
            ledger.ensure_system_pots(db, row["id"])
        db.execute(text("SELECT setval(pg_get_serial_sequence('public.users', 'id'), "
                        "GREATEST((SELECT COALESCE(MAX(id), 1) FROM public.users), 1))"))
        db.commit()


def main() -> int:
    try:
        check_project(os.environ)
        url = database_url(os.environ)
        from app.db import normalize_url
        engine = create_engine(normalize_url(url), poolclass=NullPool)
        with engine.begin() as c:                       # all or nothing: a failed build changes nothing
            claim(c)
            source = swap_schema(c, known_revisions())
    except Refused as exc:
        print(f"phone test: refused, {exc}", file=sys.stderr)
        return 1
    os.environ["TALLY_MIGRATION_DATABASE_URL"] = url    # migrate exactly the database checked above
    result = migrate.main()
    if source:
        copy_sign_ins(engine, source)
    return result


if __name__ == "__main__":
    sys.exit(main())
