"""Apply suggestions by themselves for users who asked for that (REQ-SUG-09, REQ-SUG-10).

"auto": an unanswered suggestion is applied after a day.
"unsure": Tally sorts at once when it is sure (the user's own choice for this payee, at least twice
and every time, or nearly) and asks otherwise.
Nothing here runs in "ask" or "off". Even then Tally only applies a suggestion that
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


SURE = 0.8          # share of this payee's past payments that went the same way
SURE_PROVIDERS = {"payee_baseline"}   # the user's own past choice, not a model's guess


def is_sure(s) -> bool:
    return (not s.flags and s.loan_id is None and s.pot_id is not None and s.intent in AUTO_INTENTS
            and s.provider in SURE_PROVIDERS and s.confidence >= SURE and len(s.evidence_ids) >= 2)


def apply_due(db: Session, user: User, now: datetime | None = None, only: int | None = None) -> list[Transaction]:
    mode = user.sort_mode or "ask"
    if mode not in ("auto", "unsure"):
        return []
    now = now or datetime.now(timezone.utc)
    done = []
    for s in suggest.suggest_pending(db, user.id):
        if only is not None and s.transaction_id != only:
            continue
        if s.flags or s.loan_id is not None or s.pot_id is None or s.intent not in AUTO_INTENTS:
            continue
        if mode == "unsure" and not is_sure(s):
            continue
        txn = db.get(Transaction, s.transaction_id)
        if txn is None or (mode == "auto" and now - _seen_at(txn) < WAIT):
            continue
        try:
            ledger.assign_transaction(db, user.id, txn.id, s.intent, s.pot_id, actor=Actor.suggestion)
            with ledger.atomic(db):
                txn.auto_sorted = True
            done.append(txn)
        except ledger.LedgerError:
            db.rollback()  # leave it in Review; the user sorts it
    return done
