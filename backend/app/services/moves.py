"""Money to move between the user's own accounts (REQ-LED-15).

When money lands in one account but is sorted into a pot (or a part) that belongs to another, Tally
lists the move as a to-do. It checks nothing at the bank: when the user says "I've moved it" Tally
trusts that and records the transfer on both accounts. A bank alert for it that arrives later is
attached to those legs and not counted twice (REQ-CPY-10).
"""
from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import AccountMove, Direction, Intent, Transaction, TxnStatus
from app.services import ledger
from app.services.ledger import InvalidOperation, TRANSFER_LEG_SOURCE, atomic


def plan(db: Session, user_id: int, txn: Transaction, placements: list[tuple[int, int]]) -> None:
    """placements: (account the money belongs in, paisa). Only money coming in is planned: it arrived in
    txn.account_id and belongs elsewhere."""
    if txn.direction != Direction.credit:
        return
    by_account: dict[int, int] = {}
    for account_id, amount in placements:
        if account_id is not None and account_id != txn.account_id and amount > 0:
            by_account[account_id] = by_account.get(account_id, 0) + amount
    for account_id, amount in by_account.items():
        db.add(AccountMove(user_id=user_id, from_account_id=txn.account_id, to_account_id=account_id,
                           amount=amount, txn_id=txn.id))
    db.flush()


def plan_between(db: Session, user_id: int, from_account_id: int | None, to_account_id: int | None, amount: int) -> None:
    """Pot money moved between pots kept in different accounts: the cash has to follow (REQ-LED-15)."""
    if from_account_id is None or to_account_id is None or from_account_id == to_account_id or amount <= 0:
        return
    db.add(AccountMove(user_id=user_id, from_account_id=from_account_id, to_account_id=to_account_id, amount=amount))
    db.flush()


def cancel_for(db: Session, txn_id: int) -> None:
    """Undoing a sort drops its reminders that are still open; moves already made stand."""
    db.execute(delete(AccountMove).where(AccountMove.txn_id == txn_id, AccountMove.done_at.is_(None)))


def open_moves(db: Session, user_id: int) -> list[AccountMove]:
    return list(db.scalars(select(AccountMove).where(
        AccountMove.user_id == user_id, AccountMove.done_at.is_(None)).order_by(AccountMove.id)))


def mark_done(db: Session, user_id: int, move_id: int) -> AccountMove:
    with atomic(db):
        move = ledger._owned(db, AccountMove, move_id, user_id)
        if move.done_at is not None:
            raise InvalidOperation("That move is already marked as done")
        now = ledger._now()
        legs = []
        for acct, direction in ((move.from_account_id, Direction.debit), (move.to_account_id, Direction.credit)):
            leg, _ = ledger.record_transaction(
                db, user_id, acct, move.amount, direction, now, counterparty="Moved between my accounts",
                source=TRANSFER_LEG_SOURCE, external_ref=f"move:{move.id}:{direction.value}")
            legs.append(leg)
        out, inc = legs
        out.related_txn_id, inc.related_txn_id = inc.id, out.id
        for leg in legs:   # both legs cancel out inside Pending; the pots were placed already
            leg.intent, leg.status, leg.pot_id = Intent.own_transfer, TxnStatus.assigned, None
        move.done_at = now
    return move
