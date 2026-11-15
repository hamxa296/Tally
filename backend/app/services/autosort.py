"""Apply unanswered suggestions for users who asked for that (REQ-SUG-09).

Nothing here runs unless the user chose "auto". Even then Tally only applies a suggestion that
would not have needed a question anyway: an ordinary purchase or income into an unprotected pot,
backed by history. Loans, protected pots, transfers and thin history always wait for the user.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import Actor, Intent, Transaction, User
from app.services import ledger, suggest

WAIT = timedelta(hours=24)  # how long the user has to answer first
AUTO_INTENTS = {Intent.purchase, Intent.income}


def _seen_at(t: Transaction) -> datetime:
    c = t.created_at
    return c if c.tzinfo else c.replace(tzinfo=timezone.utc)


def apply_due(db: Session, user: User, now: datetime | None = None) -> list[Transaction]:
    if (user.sort_mode or "ask") != "auto":
        return []
    now = now or datetime.now(timezone.utc)
    done = []
    for s in suggest.suggest_pending(db, user.id):
        if s.flags or s.loan_id is not None or s.pot_id is None or s.intent not in AUTO_INTENTS:
            continue
        txn = db.get(Transaction, s.transaction_id)
        if txn is None or now - _seen_at(txn) < WAIT:
            continue
        try:
            ledger.assign_transaction(db, user.id, txn.id, s.intent, s.pot_id, actor=Actor.suggestion)
            with ledger.atomic(db):
                txn.auto_sorted = True
            done.append(txn)
        except ledger.LedgerError:
            db.rollback()  # leave it in Review; the user sorts it
    return done
