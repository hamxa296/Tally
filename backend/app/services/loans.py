"""Personal loans (SRS 4.12, a Could feature).

A loan is recorded by sorting a transaction as `loan_given` (money out) and later `loan_repayment`
(money in). What someone owes is computed from those confirmed transactions, never stored, and a
repayment only counts once the user has sorted it as one: an incoming amount that happens to match
is never assumed to be a repayment (REQ-LON-03).
"""
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Counterparty, Intent, Transaction


@dataclass
class LoanBalance:
    key: str
    name: str
    counterparty_id: int | None
    lent: int = 0
    repaid: int = 0
    last_at: datetime | None = None
    transaction_ids: list[int] = field(default_factory=list)

    @property
    def outstanding(self) -> int:
        return self.lent - self.repaid


def balances(db: Session, user_id: int) -> list[LoanBalance]:
    rows = db.scalars(select(Transaction).where(
        Transaction.user_id == user_id, Transaction.intent.in_([Intent.loan_given, Intent.loan_repayment]),
    ).order_by(Transaction.occurred_at))
    names = {c.id: c.display_name for c in db.scalars(select(Counterparty).where(Counterparty.user_id == user_id))}
    out: dict[str, LoanBalance] = {}
    for t in rows:
        key = f"cp:{t.counterparty_id}" if t.counterparty_id else f"name:{(t.counterparty or 'Someone').casefold()}"
        name = names.get(t.counterparty_id) or t.counterparty or "Someone"
        b = out.setdefault(key, LoanBalance(key, name, t.counterparty_id))
        if t.intent == Intent.loan_given:
            b.lent += t.amount
        else:
            b.repaid += t.amount
        b.last_at = t.occurred_at
        b.transaction_ids.append(t.id)
    return sorted(out.values(), key=lambda b: -b.outstanding)
