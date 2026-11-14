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


# ---------------------------------------------------------------- registered loans (REQ-LON-06..10)
from app.models import Direction, Loan, LoanDirection, LoanPayment, Pot, PotKind  # noqa: E402
from app.services.ledger import InvalidOperation, NotFound, _owned, atomic  # noqa: E402


@dataclass
class LoanView:
    loan: Loan
    paid: int
    pot_name: str | None

    @property
    def outstanding(self) -> int:
        return self.loan.principal - self.paid

    @property
    def settled(self) -> bool:
        return self.outstanding <= 0


def _view(db: Session, loan: Loan) -> LoanView:
    pot = db.get(Pot, loan.pot_id) if loan.pot_id else None
    return LoanView(loan, sum(p.amount for p in loan.payments), pot.name if pot else None)


def _check_pot(db: Session, user_id: int, pot_id: int | None) -> int | None:
    if pot_id is None:
        return None
    pot = _owned(db, Pot, pot_id, user_id)
    if pot.kind == PotKind.pending:
        raise InvalidOperation("Choose a pot other than Pending")
    return pot.id


def list_registered(db: Session, user_id: int) -> list[LoanView]:
    loans = db.scalars(select(Loan).where(Loan.user_id == user_id).order_by(Loan.started_at.desc(), Loan.id.desc()))
    views = [_view(db, x) for x in loans]
    return sorted(views, key=lambda v: v.settled)  # open loans first, newest first within each group


def create_loan(db: Session, user_id: int, *, direction: LoanDirection, person: str, principal: int,
                started_at: datetime, due_at: datetime | None = None, pot_id: int | None = None,
                note: str | None = None, counterparty_id: int | None = None) -> LoanView:
    if principal <= 0:
        raise InvalidOperation("Loan amount must be positive")
    if not person.strip():
        raise InvalidOperation("Who is the loan with?")
    with atomic(db):
        if counterparty_id is not None:
            _owned(db, Counterparty, counterparty_id, user_id)
        loan = Loan(user_id=user_id, direction=direction, person=person.strip(), principal=principal,
                    started_at=started_at, due_at=due_at, pot_id=_check_pot(db, user_id, pot_id),
                    note=(note or "").strip() or None, counterparty_id=counterparty_id)
        db.add(loan)
        db.flush()
    return _view(db, loan)


_KEEP = object()


def update_loan(db: Session, user_id: int, loan_id: int, *, person: str | None = None,
                principal: int | None = None, due_at=_KEEP, pot_id=_KEEP, note=_KEEP) -> LoanView:
    with atomic(db):
        loan = _owned(db, Loan, loan_id, user_id)
        if person is not None:
            if not person.strip():
                raise InvalidOperation("Who is the loan with?")
            loan.person = person.strip()
        if principal is not None:
            paid = sum(p.amount for p in loan.payments)
            if principal <= 0 or principal < paid:
                raise InvalidOperation("Amount must be positive and at least what has been repaid")
            loan.principal = principal
        if due_at is not _KEEP:
            loan.due_at = due_at
        if pot_id is not _KEEP:
            loan.pot_id = _check_pot(db, user_id, pot_id)
        if note is not _KEEP:
            loan.note = (note or "").strip() or None
    return _view(db, loan)


def delete_loan(db: Session, user_id: int, loan_id: int) -> None:
    with atomic(db):
        db.delete(_owned(db, Loan, loan_id, user_id))


def add_payment(db: Session, user_id: int, loan_id: int, *, amount: int | None = None,
                paid_at: datetime | None = None, transaction_id: int | None = None) -> LoanView:
    """Record a repayment, typed in or taken from a real transaction (REQ-LON-08).

    A linked transaction must go the right way: money out when you repay what you borrowed, money in
    when someone repays you. Nothing is ever linked automatically (REQ-LON-03).
    """
    with atomic(db):
        loan = _owned(db, Loan, loan_id, user_id)
        if transaction_id is not None:
            txn = _owned(db, Transaction, transaction_id, user_id)
            want = Direction.debit if loan.direction == LoanDirection.borrowed else Direction.credit
            if txn.direction != want:
                raise InvalidOperation("That transaction goes the wrong way for this loan")
            if db.scalar(select(LoanPayment).where(LoanPayment.transaction_id == txn.id)) is not None:
                raise InvalidOperation("That transaction is already counted as a loan repayment")
            amount = amount or txn.amount - (txn.fee or 0)
            paid_at = paid_at or txn.occurred_at
        if amount is None or amount <= 0:
            raise InvalidOperation("Repayment must be positive")
        outstanding = loan.principal - sum(p.amount for p in loan.payments)
        if amount > outstanding:
            raise InvalidOperation(f"That is more than is still owed ({outstanding} paisa)")
        loan.payments.append(LoanPayment(amount=amount, paid_at=paid_at or datetime.now().astimezone(),
                                         transaction_id=transaction_id))
        db.flush()
    db.refresh(loan)
    return _view(db, loan)


def delete_payment(db: Session, user_id: int, loan_id: int, payment_id: int) -> LoanView:
    with atomic(db):
        loan = _owned(db, Loan, loan_id, user_id)
        pay = db.get(LoanPayment, payment_id)
        if pay is None or pay.loan_id != loan.id:
            raise NotFound("Payment not found")
        db.delete(pay)
        db.flush()
    db.refresh(loan)
    return _view(db, loan)


def owed_by_pot(db: Session, user_id: int) -> dict[int, int]:
    """Per pot: how much of it you still owe on borrowed loans kept there (REQ-LON-09)."""
    out: dict[int, int] = {}
    for v in list_registered(db, user_id):
        if v.loan.direction == LoanDirection.borrowed and v.loan.pot_id and v.outstanding > 0:
            out[v.loan.pot_id] = out.get(v.loan.pot_id, 0) + v.outstanding
    return out
