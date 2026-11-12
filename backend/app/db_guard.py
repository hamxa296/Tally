"""Layer 2: the database refuses to store anything that looks like a secret.

Independent of the ingestion check: even if a future parser bug let an OTP email through,
this hook raises before the data reaches the database, and the whole transaction rolls back.
"""
from sqlalchemy import String, event, inspect
from sqlalchemy.orm import Session

from app.models import Counterparty, CounterpartyAlias, ReviewItem, Transaction
from app.sensitive import SensitiveDataBlocked, looks_sensitive


def _guarded(obj) -> bool:
    if isinstance(obj, (ReviewItem, Counterparty, CounterpartyAlias)):
        return True
    # only alert-derived transactions; a user typing "password manager" for a manual entry is fine
    return isinstance(obj, Transaction) and (obj.source or "").startswith("email:")


def _string_values(obj):
    for col in inspect(obj).mapper.columns:
        if isinstance(col.type, String):
            v = getattr(obj, col.key, None)
            if isinstance(v, str) and not v.startswith("acct:"):
                yield col.key, v


@event.listens_for(Session, "before_flush")
def _block_secrets(session: Session, _ctx, _instances) -> None:
    for obj in list(session.new) + list(session.dirty):
        if _guarded(obj):
            for key, value in _string_values(obj):
                if looks_sensitive(value):
                    raise SensitiveDataBlocked(f"{type(obj).__name__}.{key} looks like it contains a secret")
