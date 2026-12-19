"""Money to move between the user's own accounts (REQ-LED-15).

When money lands in one account but is sorted into a pot (or a part) that belongs to another, Tally
lists the move as a to-do. It checks nothing at the bank: when the user says "I've moved it" Tally
trusts that and records the transfer on both accounts. A bank alert for it that arrives later is
attached to those legs and not counted twice (REQ-CPY-10).
"""
from __future__ import annotations

from datetime import timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import AccountMove, Direction, Intent, Transaction, TxnStatus
from app.services import ledger
from app.services.ledger import InvalidOperation, TRANSFER_LEG_SOURCE, atomic


def plan(db: Session, user_id: int, txn: Transaction, placements: list[tuple[int, int]]) -> None:
    """placements: (account the money belongs in, paisa). Money that came in to txn.account_id but belongs
    elsewhere is moved there. Money that went out of txn.account_id but was taken from a pot kept in
    another account is moved from that account to cover it (paid from NayaPay out of Mess, kept in Meezan)."""
    by_account: dict[int, int] = {}
    for account_id, amount in placements:
        if account_id is not None and account_id != txn.account_id and amount > 0:
            by_account[account_id] = by_account.get(account_id, 0) + amount
    incoming = txn.direction == Direction.credit
    for account_id, amount in by_account.items():
        db.add(AccountMove(user_id=user_id, amount=amount, txn_id=txn.id,
                           from_account_id=txn.account_id if incoming else account_id,
                           to_account_id=account_id if incoming else txn.account_id))
    db.flush()


def plan_between(db: Session, user_id: int, from_account_id: int | None, to_account_id: int | None, amount: int) -> None:
    """Pot money moved between pots kept in different accounts: the cash has to follow (REQ-LED-15)."""
    if from_account_id is None or to_account_id is None or from_account_id == to_account_id or amount <= 0:
        return
    # Moving pots back the other way undoes an earlier move that hasn't been done at the bank yet:
    # the open to-dos cancel out instead of asking for money to go both ways (REQ-LED-15).
    for back in db.scalars(select(AccountMove).where(
            AccountMove.user_id == user_id, AccountMove.done_at.is_(None), AccountMove.txn_id.is_(None),
            AccountMove.from_account_id == to_account_id, AccountMove.to_account_id == from_account_id,
    ).order_by(AccountMove.id.desc())):
        if amount <= 0:
            break
        take = min(amount, back.amount)
        back.amount -= take
        amount -= take
        if back.amount == 0:
            db.delete(back)
    if amount > 0:
        db.add(AccountMove(user_id=user_id, from_account_id=from_account_id, to_account_id=to_account_id, amount=amount))
    db.flush()


def cancel_for(db: Session, txn_id: int) -> None:
    """Undoing a sort drops its reminders that are still open; moves already made stand."""
    db.execute(delete(AccountMove).where(AccountMove.txn_id == txn_id, AccountMove.done_at.is_(None)))


def open_moves(db: Session, user_id: int) -> list[AccountMove]:
    return list(db.scalars(select(AccountMove).where(
        AccountMove.user_id == user_id, AccountMove.done_at.is_(None)).order_by(AccountMove.id)))


# How far back an alert can be and still be the transfer the user says they just made.
MOVE_MATCH_WINDOW = timedelta(days=3)


def _side(db: Session, user_id: int, account_id: int, direction: Direction, amount: int, since,
          partner_account: int) -> list[Transaction]:
    """Transactions already in Tally that could be this side of the move: same account, direction and
    amount (fee aside), recent, and either still in Review or already a transfer (alone, or with the
    other account)."""
    out = []
    for t in db.scalars(select(Transaction).where(
            Transaction.user_id == user_id, Transaction.account_id == account_id, Transaction.direction == direction,
            Transaction.parent_id.is_(None), Transaction.status != TxnStatus.discarded)):
        if t.amount - (t.fee or 0) != amount or ledger._when(t) < since:
            continue
        if t.related_txn_id is not None:
            other = db.get(Transaction, t.related_txn_id)
            if not (t.intent == Intent.own_transfer and other is not None and other.account_id == partner_account):
                continue
        elif not (t.status == TxnStatus.pending or t.intent == Intent.own_transfer):
            continue   # sorted as income/spending on purpose: never taken over by a move
        out.append(t)
    return out


def _closest(cands: list[Transaction], now) -> Transaction | None:
    return min(cands, key=lambda t: abs((ledger._when(t) - now).total_seconds())) if cands else None


def mark_done(db: Session, user_id: int, move_id: int) -> AccountMove:
    """The user says they moved the money. If the bank alerts for it are already in Tally they become
    the transfer (nothing is added); a side with no alert yet is added, and its alert is matched to it
    when it comes (REQ-CPY-10)."""
    with atomic(db):
        move = ledger._owned(db, AccountMove, move_id, user_id)
        if move.done_at is not None:
            raise InvalidOperation("That move is already marked as done")
        now = ledger._now()
        naive_now = now.astimezone(timezone.utc).replace(tzinfo=None)
        since = naive_now - MOVE_MATCH_WINDOW
        outs = _side(db, user_id, move.from_account_id, Direction.debit, move.amount, since, move.to_account_id)
        ins = _side(db, user_id, move.to_account_id, Direction.credit, move.amount, since, move.from_account_id)
        # Already a transfer between these two accounts (both alerts came and were paired): done.
        paired = [(o, i) for o in outs for i in ins if o.related_txn_id == i.id]
        if paired:
            move.done_at = now
            for o, _ in paired[:1]:
                o.pot_move_pending = False   # the pots were placed when the money was sorted
            return move
        out = _closest([o for o in outs if o.related_txn_id is None], naive_now)
        inc = _closest([i for i in ins if i.related_txn_id is None], naive_now)
        legs = []
        for found, acct, direction in ((out, move.from_account_id, Direction.debit),
                                       (inc, move.to_account_id, Direction.credit)):
            if found is None:
                found, _ = ledger.record_transaction(
                    db, user_id, acct, move.amount, direction, now, counterparty="Moved between my accounts",
                    source=TRANSFER_LEG_SOURCE, external_ref=f"move:{move.id}:{direction.value}")
            legs.append(found)
        out, inc = legs
        out.related_txn_id, inc.related_txn_id = inc.id, out.id
        for leg in legs:   # both legs cancel out inside Pending; the pots were placed already
            if leg.status == TxnStatus.assigned and leg.intent != Intent.own_transfer:
                ledger.check_unsort_cover(db, user_id, leg)  # its pot may have spent it already
                ledger.unassign_transaction(db, user_id, leg.id)
            if leg.status == TxnStatus.pending:
                leg.intent, leg.status, leg.pot_id = Intent.own_transfer, TxnStatus.assigned, None
        out.pot_move_pending = False
        move.done_at = now
    return move
