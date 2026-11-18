"""Password reset by a 6-digit code sent to the account's email.

Only an HMAC of the code is stored, it lives 15 minutes, allows 5 tries, and a new request replaces
the old code. Asking for a code never says whether the email has an account."""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import PasswordReset, User
from app.security import hash_password
from app.services import mailer
from app.services.ledger import InvalidOperation, atomic

TTL = timedelta(minutes=15)
MAX_TRIES = 5


def _hash(settings: Settings, user_id: int, code: str) -> str:
    return hmac.new(settings.secret_key.encode(), f"{user_id}:{code}".encode(), hashlib.sha256).hexdigest()


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def request(db: Session, settings: Settings, email: str) -> None:
    user = db.scalar(select(User).where(User.email == email.lower()))
    if user is None:
        return
    code = f"{secrets.randbelow(10**6):06d}"
    with atomic(db):
        db.execute(delete(PasswordReset).where(PasswordReset.user_id == user.id))
        db.add(PasswordReset(user_id=user.id, code_hash=_hash(settings, user.id, code),
                             expires_at=datetime.now(timezone.utc) + TTL))
    mailer.send(settings, user.email, "Your Tally reset code",
           f"Your Tally password reset code is {code}.\n\nIt works for 15 minutes. If you didn't ask for it, "
           "ignore this email; your password stays the same.")


def confirm(db: Session, settings: Settings, email: str, code: str, new_password: str) -> User:
    bad = InvalidOperation("That code is wrong or has expired. Ask for a new one.")
    user = db.scalar(select(User).where(User.email == email.lower()))
    if user is None:
        raise bad
    with atomic(db):
        r = db.scalar(select(PasswordReset).where(PasswordReset.user_id == user.id))
        if r is None or _aware(r.expires_at) < datetime.now(timezone.utc) or r.attempts >= MAX_TRIES:
            raise bad
        if not hmac.compare_digest(r.code_hash, _hash(settings, user.id, code)):
            r.attempts += 1
            db.flush()
            db.commit()
            raise bad
        user.password_hash = hash_password(new_password)
        user.token_version = (user.token_version or 0) + 1  # sign out every other device
        user.email_verified = True
        db.delete(r)
    return user
