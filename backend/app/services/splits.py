"""Splitting one payment into several parts at sort time (REQ-REV-06..08).

A split payment stays one real transaction (the one the bank reported). Its parts are child
transactions that carry the amount, what it was, the pot, and, for a repayment, the loan. Money out
can also be lent in a part: a bill shared with friends is split into your share and a new loan for
each friend's share (REQ-REV-12). All the
pot postings go into a single journal entry on the parent, so undoing the split is one reversal.
"""
from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Account, Direction, Intent, Loan, LoanDirection, LoanPayment, Pot, PotKind, Transaction, TxnStatus,
)
from app.services import ledger, moves
from app.services.ledger import EntryKind, InvalidOperation, atomic, new_operation_id, system_pot

MIN_PARTS, MAX_PARTS = 2, 12
OUT_INTENTS = {Intent.purchase, Intent.other, Intent.loan_given}
IN_INTENTS = {Intent.income, Intent.other, Intent.loan_repayment}
LOAN_INTENTS = {Intent.loan_given, Intent.loan_repayment}


@dataclass
class Part:
    amount: int          # paisa
    intent: Intent
    pot_id: int
    loan_id: int | None = None
    account_id: int | None = None   # where the money belongs; worked out from the pot or the only account
    person: str | None = None       # money out lent in this part: a new loan to this person (REQ-REV-12)


def parts_of(db: Session, txn: Transaction) -> list[Transaction]:
    return list(db.scalars(select(Transaction).where(Transaction.parent_id == txn.id).order_by(Transaction.id)))


def _resolve_accounts(db: Session, user_id: int, parts: list[Part]) -> None:
    """Every part belongs to an account (REQ-REV-09): its pot's home account, else the one the user chose,
    else the user's only account. With several accounts and none of those, the user must choose."""
    active = list(db.scalars(select(Account).where(Account.user_id == user_id, Account.archived.is_(False))))
    for n, p in enumerate(parts, 1):
        pot = ledger._owned(db, Pot, p.pot_id, user_id)
        if pot.account_id is not None:
            if p.account_id not in (None, pot.account_id):
                raise InvalidOperation(f"Part {n}: that pot is kept in another account, so the part goes there")
            p.account_id = pot.account_id
        elif p.account_id is not None:
            ledger._home_account(db, user_id, p.account_id)
        elif len(active) == 1:
            p.account_id = active[0].id
        else:
            raise InvalidOperation(f"Choose which account part {n} belongs in")


def _validate(db: Session, user_id: int, txn: Transaction, parts: list[Part]) -> dict[int, Loan]:
    out = txn.direction == Direction.debit
    if not MIN_PARTS <= len(parts) <= MAX_PARTS:
        raise InvalidOperation(f"A split needs between {MIN_PARTS} and {MAX_PARTS} parts")
    if txn.parent_id is not None:
        raise InvalidOperation("A part of a split can't be split again")
    if txn.status not in (TxnStatus.pending, TxnStatus.assigned):
        raise InvalidOperation("This transaction can't be split")
    if txn.intent in (Intent.own_transfer, Intent.reversal) or txn.related_txn_id is not None:
        raise InvalidOperation("Transfers and reversals can't be split")
    if sum(p.amount for p in parts) != txn.amount:
        raise InvalidOperation("The parts must add up to the full amount")
    loans: dict[int, Loan] = {}
    used: dict[int, int] = {}
    for p in parts:
        if p.amount <= 0:
            raise InvalidOperation("Each part must be more than zero")
        if p.intent not in (OUT_INTENTS if out else IN_INTENTS):
            raise InvalidOperation("That choice doesn't fit money going " + ("out" if out else "in"))
        pot = ledger._owned(db, Pot, p.pot_id, user_id)
        if pot.kind == PotKind.pending or pot.archived:
            raise InvalidOperation("Choose an active pot other than Pending")
        if p.person is not None:
            if not (out and p.intent == Intent.loan_given and p.loan_id is None):
                raise InvalidOperation("Only money out can be lent to someone in a part")
            continue
        if p.intent in LOAN_INTENTS:
            if p.loan_id is None:
                raise InvalidOperation("Choose which loan each repayment part is for")
            loan = loans.get(p.loan_id) or ledger._owned(db, Loan, p.loan_id, user_id)
            loans[p.loan_id] = loan
            want = LoanDirection.borrowed if out else LoanDirection.lent
            if loan.direction != want:
                raise InvalidOperation("Money out repays a loan you borrowed; money in repays a loan you gave")
            used[loan.id] = used.get(loan.id, 0) + p.amount
            owed = loan.principal - sum(x.amount for x in loan.payments)
            if used[loan.id] > owed:
                raise InvalidOperation(f"That is more than is still owed to or by {loan.person} ({owed} paisa)")
        elif p.loan_id is not None:
            raise InvalidOperation("Only repayment parts name a loan")
    return loans


def split_transaction(db: Session, user_id: int, transaction_id: int, parts: list[Part],
                      operation_id: str | None = None) -> Transaction:
    txn = ledger._owned(db, Transaction, transaction_id, user_id)
    loan_map = _validate(db, user_id, txn, parts)
    _resolve_accounts(db, user_id, parts)
    if txn.direction == Direction.debit:   # check before undoing an earlier sort (REQ-LED-17)
        need: dict[int, int] = {}
        for p in parts:
            need[p.pot_id] = need.get(p.pot_id, 0) + p.amount
        ledger.check_pots_cover(db, user_id, need, resorting=txn)
    else:   # money in that already moved on from its pot can't be taken back out of it
        keep: dict[int, int] = {}
        for p in parts:
            keep[p.pot_id] = keep.get(p.pot_id, 0) + p.amount
        ledger.check_unsort_cover(db, user_id, txn, keep)
    if txn.status == TxnStatus.assigned:
        ledger.unassign_transaction(db, user_id, txn.id)  # re-splitting or re-sorting: undo the old sort first
        txn = ledger._owned(db, Transaction, transaction_id, user_id)
    op = operation_id or new_operation_id()
    sign = 1 if txn.direction == Direction.credit else -1
    pending = system_pot(db, user_id, PotKind.pending)
    with atomic(db):
        by_pot: dict[int, int] = {}
        for p in parts:
            by_pot[p.pot_id] = by_pot.get(p.pot_id, 0) + sign * p.amount
        entry = ledger._post(
            db, user_id, op, EntryKind.assignment, [],
            [(pending.id, -sign * txn.amount)] + list(by_pot.items()),
            transaction_id=txn.id, memo=f"split into {len(parts)} parts",
        )
        for i, p in enumerate(parts):
            part = Transaction(
                user_id=user_id, account_id=p.account_id, amount=p.amount, direction=txn.direction,
                occurred_at=txn.occurred_at, counterparty=txn.counterparty, counterparty_id=txn.counterparty_id,
                fee=0, source="split", fingerprint=f"split:{txn.id}:{i}:{op}"[:64], status=TxnStatus.assigned,
                intent=p.intent, pot_id=p.pot_id, parent_id=txn.id,
            )
            db.add(part)
            db.flush()
            if p.loan_id is not None:
                loan_map[p.loan_id].payments.append(LoanPayment(amount=p.amount, paid_at=txn.occurred_at,
                                                                transaction_id=part.id))
            elif p.person is not None:
                from app.services import loans
                lent = Loan(user_id=user_id, direction=LoanDirection.lent, person=p.person[:120], principal=p.amount,
                            started_at=txn.occurred_at, pot_id=p.pot_id, transaction_id=part.id,
                            note=f"Share of {txn.counterparty}"[:300] if txn.counterparty else "Share of a split bill")
                loans._set_person(db, user_id, lent, p.person)
                db.add(lent)
        txn.intent, txn.pot_id, txn.status = None, None, TxnStatus.assigned
        txn.assignment_entry_id = entry.id
        txn.auto_sorted = False
        moves.plan(db, user_id, txn, [(p.account_id, p.amount) for p in parts])
    return txn
