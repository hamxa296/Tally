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
    whole: bool = False             # one pot's share of a loan recorded once, on the payment itself (REQ-REV-15)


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
        if p.intent in LOAN_INTENTS and not p.whole:
            if p.loan_id is None:
                raise InvalidOperation("Choose which loan each repayment part is for")
            loan = loans.get(p.loan_id) or ledger._owned(db, Loan, p.loan_id, user_id)
            loans[p.loan_id] = loan
            want = LoanDirection.borrowed if out else LoanDirection.lent
            if loan.direction != want:
                raise InvalidOperation("Money out repays a loan you borrowed; money in repays a loan you gave")
            used[loan.id] = used.get(loan.id, 0) + p.amount  # more than is owed: the extra is owed back (loans.repay)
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
    # One unit with the undo above it: a re-split that fails keeps the old sort.
    with atomic(db):
        if txn.status == TxnStatus.assigned:
            ledger.unassign_transaction(db, user_id, txn.id)  # re-splitting or re-sorting: undo the old sort first
            txn = ledger._owned(db, Transaction, transaction_id, user_id)
        op = operation_id or new_operation_id()
        sign = 1 if txn.direction == Direction.credit else -1
        pending = system_pot(db, user_id, PotKind.pending)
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
                label_id=txn.label_id if p.intent in (Intent.purchase, Intent.other) else None,
            )
            db.add(part)
            db.flush()
            if p.loan_id is not None:
                from app.services import loans
                loans.repay(db, user_id, loan_map[p.loan_id], p.amount, txn.occurred_at, part.id, pot_id=p.pot_id)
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
        if txn.direction == Direction.debit and any(p.intent in (Intent.purchase, Intent.other) for p in parts):
            from app.services import notify
            notify.check_limits(db, user_id)  # REQ-NOT-06, as when one pot pays
    return txn


def share_parts(db: Session, user_id: int, txn: Transaction, intent: Intent, shares: list[tuple[int, int]],
                whole: bool = False) -> list[Part]:
    """One part per pot for a payment that several pots pay together. `shares` is (pot id, paisa). A pot
    with no home account counts as money in the account that paid, as it does when one pot pays."""
    if txn.direction != Direction.debit:
        raise InvalidOperation("Only money going out can be paid from several pots")
    if len({pot_id for pot_id, _ in shares}) != len(shares):
        raise InvalidOperation("Each pot can only be used once")
    parts = []
    for pot_id, amount in shares:
        pot = ledger._owned(db, Pot, pot_id, user_id)
        parts.append(Part(amount, intent, pot_id, account_id=pot.account_id or txn.account_id, whole=whole))
    return parts


def pay_from_pots(db: Session, user_id: int, transaction_id: int, intent: Intent, shares: list[tuple[int, int]],
                  operation_id: str | None = None) -> Transaction:
    """One payment, one kind, paid by several pots together (REQ-REV-15): for a payment bigger than any
    single pot, without moving money between pots first. Loans go through loans.sort_as_loan(shares=...)."""
    txn = ledger._owned(db, Transaction, transaction_id, user_id)
    if operation_id and ledger._existing_entry(db, user_id, operation_id) is not None:
        return txn  # idempotent replay
    return split_transaction(db, user_id, txn.id, share_parts(db, user_id, txn, intent, shares), operation_id)
