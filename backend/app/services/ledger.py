"""Ledger service: the only code allowed to change balances.

Every public function that writes runs inside `atomic()` so it either fully
commits or leaves nothing behind (REQ-LED-09).
"""
import hashlib
import secrets
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Account, AccountKind, AccountMove, Actor, Counterparty, CounterpartyAlias, Direction, EntryKind, Intent, JournalEntry, Posting, Pot, PotKind,
    Reconciliation, ReviewItem, Transaction, TxnStatus, User, Forwarding, Rule, Commitment, SpendingLimit,
    Loan, LoanPayment, Person,
)
from app.services import features


# ---------------------------------------------------------------- errors
class LedgerError(Exception):
    """Base class; `code` is returned to API clients."""
    code = "ledger_error"


class NotFound(LedgerError):
    code = "not_found"


class InvalidOperation(LedgerError):
    code = "invalid_operation"


class ProtectedPotError(LedgerError):
    """Raised when money would leave a protected pot without confirmation (REQ-PRT-02)."""
    code = "protected_pot_confirmation_required"

    def __init__(self, pot: Pot, amount: int, balance_after: int):
        super().__init__(f"Pot '{pot.name}' is protected; confirm to move money out of it")
        self.pot_id, self.amount, self.balance_after = pot.id, amount, balance_after


class TransferNeedsOtherSide(LedgerError):
    """An own transfer was asked for, but Tally has not seen where the money went or came from."""

    def __init__(self):
        super().__init__("Tally hasn't seen the other side of this transfer. Choose the account it "
                         "went to or came from, or leave it in Review until that account's alert arrives.")


class InvariantViolation(LedgerError):
    code = "invariant_violation"


# ---------------------------------------------------------------- helpers
@contextmanager
def atomic(db: Session) -> Iterator[None]:
    """One unit of work: commit at the end, roll back on any error.

    Units nest. Features grew by calling each other (sorting a loan sorts the payment, a split sorts each
    part, Settle up repays several loans), and each step used to commit on its own, so a failure half way
    left the first steps saved: a payment sorted with no loan, pots moved for a transfer that never
    linked. Now only the outermost unit commits; an error anywhere rolls the whole request back.
    """
    depth = db.info.get("atomic_depth", 0)
    db.info["atomic_depth"] = depth + 1
    try:
        yield
        if depth == 0:
            db.commit()
        else:
            db.flush()
    except Exception:
        db.rollback()
        raise
    finally:
        db.info["atomic_depth"] = depth


def new_operation_id() -> str:
    return uuid.uuid4().hex


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _owned(db: Session, model, obj_id: int, user_id: int):
    """Fetch a row only if it belongs to the user; otherwise NotFound (REQ-AUTH-04)."""
    obj = db.get(model, obj_id)
    if obj is None or obj.user_id != user_id:
        raise NotFound(f"{model.__name__} {obj_id} not found")
    return obj


def system_pot(db: Session, user_id: int, kind: PotKind) -> Pot:
    pot = db.scalar(select(Pot).where(Pot.user_id == user_id, Pot.kind == kind))
    if pot is None:
        raise InvalidOperation(f"User {user_id} has no {kind.value} pot")
    return pot


def ensure_system_pots(db: Session, user_id: int) -> None:
    """Every workspace has Pending and Unallocated pots that cannot be deleted (REQ-LED-03)."""
    for kind, name in ((PotKind.pending, "Pending"), (PotKind.unallocated, "Unallocated")):
        if db.scalar(select(Pot).where(Pot.user_id == user_id, Pot.kind == kind)) is None:
            db.add(Pot(user_id=user_id, name=name, kind=kind))
    db.flush()
    # The ready-made labels are made with the account, not on first use: two requests at once must
    # never both try to create them (REQ-LBL-01).
    from app.services import labels
    labels.ensure(db, user_id)


def _existing_entry(db: Session, user_id: int, operation_id: str) -> JournalEntry | None:
    return db.scalar(
        select(JournalEntry).where(JournalEntry.user_id == user_id, JournalEntry.operation_id == operation_id)
    )


def _post(
    db: Session, user_id: int, operation_id: str, kind: EntryKind,
    accounts: list[tuple[int, int]], pots: list[tuple[int, int]], *,
    actor: Actor = Actor.user, memo: str | None = None, effective_at: datetime | None = None,
    transaction_id: int | None = None, reverses_id: int | None = None,
) -> JournalEntry:
    """Write one balanced journal entry. Caller handles commit via atomic().

    accounts / pots: lists of (target_id, signed_paisa).
    """
    accounts = [(a, amt) for a, amt in accounts if amt != 0]
    pots = [(p, amt) for p, amt in pots if amt != 0]
    if not accounts and not pots:
        raise InvalidOperation("Entry has no postings")
    if sum(a for _, a in accounts) != sum(a for _, a in pots):
        # REQ-LED-04 / NFR-SAF-01: refuse anything that would unbalance accounts vs pots.
        raise InvariantViolation("Account and pot postings must sum to the same amount")
    for acc_id, _ in accounts:
        _owned(db, Account, acc_id, user_id)
    for pot_id, _ in pots:
        _owned(db, Pot, pot_id, user_id)

    entry = JournalEntry(
        user_id=user_id, operation_id=operation_id, kind=kind, actor=actor, memo=memo,
        effective_at=effective_at or _now(), transaction_id=transaction_id, reverses_id=reverses_id,
    )
    entry.postings = [Posting(account_id=a, amount=amt) for a, amt in accounts] + [
        Posting(pot_id=p, amount=amt) for p, amt in pots
    ]
    db.add(entry)
    db.flush()
    return entry


# ---------------------------------------------------------------- balances
@dataclass
class Balances:
    accounts: dict[int, int]
    pots: dict[int, int]

    @property
    def total_accounts(self) -> int:
        return sum(self.accounts.values())

    @property
    def total_pots(self) -> int:
        return sum(self.pots.values())


def balances(db: Session, user_id: int, as_of: datetime | None = None) -> Balances:
    q = select(Posting.account_id, Posting.pot_id, func.sum(Posting.amount)).join(JournalEntry).where(
        JournalEntry.user_id == user_id
    )
    if as_of is not None:
        q = q.where(JournalEntry.effective_at <= as_of)
    q = q.group_by(Posting.account_id, Posting.pot_id)
    acc: dict[int, int] = {a.id: 0 for a in db.scalars(select(Account).where(Account.user_id == user_id))}
    pots: dict[int, int] = {p.id: 0 for p in db.scalars(select(Pot).where(Pot.user_id == user_id))}
    for account_id, pot_id, total in db.execute(q):
        if account_id is not None:
            acc[account_id] = int(total)
        else:
            pots[pot_id] = int(total)
    return Balances(acc, pots)


def check_invariant(db: Session, user_id: int) -> None:
    b = balances(db, user_id)
    if b.total_accounts != b.total_pots:
        raise InvariantViolation(f"accounts={b.total_accounts} pots={b.total_pots}")


def update_account(db: Session, user_id: int, account_id: int, *, name: str | None = None,
                   identifier: str | None = None, institution: str | None = None,
                   archived: bool | None = None) -> Account:
    """Rename, fix the digits alerts are matched on, or archive an account. Archiving needs the
    account empty and no active pot kept in it, so no money or pot is left pointing nowhere."""
    with atomic(db):
        a = _owned(db, Account, account_id, user_id)
        if name is not None:
            a.name = name
        if identifier is not None:
            a.identifier = identifier.strip() or None
        if institution is not None:
            a.institution = None if institution == "other" else institution
        if archived is True and not a.archived:
            held = balances(db, user_id).accounts.get(a.id, 0)
            if held != 0:
                raise InvalidOperation(f"{a.name} still holds PKR {held / 100:,.0f}. Move it to another account first.")
            homed = [p.name for p in db.scalars(select(Pot).where(Pot.user_id == user_id, Pot.account_id == a.id,
                                                                   Pot.archived.is_(False)))]
            if homed:
                raise InvalidOperation(f"These pots are kept in {a.name}: {', '.join(homed)}. "
                                       "Give them another account first.")
            pending = db.scalar(select(func.count()).select_from(Transaction).where(
                Transaction.account_id == a.id, Transaction.status == TxnStatus.pending))
            if pending:
                raise InvalidOperation(f"{a.name} has {pending} transaction(s) still to sort. Sort them first.")
            a.archived = True
        elif archived is False:
            a.archived = False
    return a


# ---------------------------------------------------------------- users
def delete_user(db: Session, user_id: int) -> None:
    """Permanently delete a user and all their data (REQ-AUTH-05)."""
    with atomic(db):
        entry_ids = select(JournalEntry.id).where(JournalEntry.user_id == user_id)
        db.execute(delete(Posting).where(Posting.entry_id.in_(entry_ids)))
        db.execute(delete(Reconciliation).where(Reconciliation.user_id == user_id))
        db.execute(
            Transaction.__table__.update().where(Transaction.user_id == user_id).values(assignment_entry_id=None)
        )
        db.execute(
            JournalEntry.__table__.update().where(JournalEntry.user_id == user_id).values(
                reverses_id=None, transaction_id=None
            )
        )
        db.execute(delete(JournalEntry).where(JournalEntry.user_id == user_id))
        db.execute(
            Transaction.__table__.update().where(Transaction.user_id == user_id).values(
                related_txn_id=None, counterparty_id=None, parent_id=None)
        )
        db.execute(Transaction.__table__.update().where(Transaction.user_id == user_id).values(rule_id=None))
        db.execute(delete(Rule).where(Rule.user_id == user_id))
        db.execute(delete(Transaction).where(Transaction.user_id == user_id))
        cp_ids = select(Counterparty.id).where(Counterparty.user_id == user_id)
        db.execute(delete(CounterpartyAlias).where(CounterpartyAlias.counterparty_id.in_(cp_ids)))
        db.execute(delete(Counterparty).where(Counterparty.user_id == user_id))
        db.execute(delete(ReviewItem).where(ReviewItem.user_id == user_id))
        from app.models import AlertLog, AssistantAction, ForwardingSource, Notification, PasswordReset, PushSubscription
        db.execute(delete(AssistantAction).where(AssistantAction.user_id == user_id))
        db.execute(delete(ForwardingSource).where(ForwardingSource.user_id == user_id))
        db.execute(delete(Forwarding).where(Forwarding.user_id == user_id))
        db.execute(delete(AlertLog).where(AlertLog.user_id == user_id))
        db.execute(delete(Notification).where(Notification.user_id == user_id))
        from app.models import Label
        db.execute(delete(Label).where(Label.user_id == user_id))  # after transactions and counterparties
        db.execute(delete(PushSubscription).where(PushSubscription.user_id == user_id))
        db.execute(delete(PasswordReset).where(PasswordReset.user_id == user_id))
        db.execute(delete(Commitment).where(Commitment.user_id == user_id))
        db.execute(delete(SpendingLimit).where(SpendingLimit.user_id == user_id))
        from app.services import peers
        peers.detach_user(db, user_id)
        loan_ids = select(Loan.id).where(Loan.user_id == user_id)
        db.execute(delete(LoanPayment).where(LoanPayment.loan_id.in_(loan_ids)))
        db.execute(delete(Loan).where(Loan.user_id == user_id))
        db.execute(delete(Person).where(Person.user_id == user_id))
        db.execute(delete(Pot).where(Pot.user_id == user_id))
        db.execute(delete(Account).where(Account.user_id == user_id))
        db.execute(delete(User).where(User.id == user_id))


# ---------------------------------------------------------------- accounts & pots
def create_account(
    db: Session, user_id: int, name: str, kind: AccountKind, opening_balance: int = 0,
    identifier: str | None = None, as_of: datetime | None = None, operation_id: str | None = None,
    institution: str | None = None,
) -> Account:
    """Opening balance goes to the account and to Unallocated (REQ-LED-01)."""
    if opening_balance < 0:
        raise InvalidOperation("Opening balance cannot be negative")
    with atomic(db):
        acct = Account(user_id=user_id, name=name.strip(), kind=kind, identifier=identifier, institution=institution)
        db.add(acct)
        try:
            db.flush()
        except IntegrityError as exc:
            raise InvalidOperation(f"An account named '{name}' already exists") from exc
        if opening_balance:
            unalloc = system_pot(db, user_id, PotKind.unallocated)
            _post(
                db, user_id, operation_id or new_operation_id(), EntryKind.opening,
                [(acct.id, opening_balance)], [(unalloc.id, opening_balance)],
                memo=f"Opening balance: {acct.name}", effective_at=as_of,
            )
    return acct


def _home_account(db: Session, user_id: int, account_id: int | None) -> int | None:
    if account_id is None:
        return None
    acct = _owned(db, Account, account_id, user_id)
    if acct.archived:
        raise InvalidOperation("That account is archived")
    return acct.id


def create_pot(db: Session, user_id: int, name: str, protected: bool = False,
               account_id: int | None = None) -> Pot:
    with atomic(db):
        pot = Pot(user_id=user_id, name=name.strip(), kind=PotKind.user, protected=protected,
                  account_id=_home_account(db, user_id, account_id))
        db.add(pot)
        try:
            db.flush()
        except IntegrityError as exc:
            raise InvalidOperation(f"A pot named '{name}' already exists") from exc
    return pot


_UNSET = object()


def update_pot(db: Session, user_id: int, pot_id: int, *, name: str | None = None,
               protected: bool | None = None, archived: bool | None = None, account_id=_UNSET) -> Pot:
    """account_id: an account id to set the pot's home, None to clear it, or omitted to keep it."""
    with atomic(db):
        pot = _owned(db, Pot, pot_id, user_id)
        if pot.kind != PotKind.user:
            raise InvalidOperation("System pots cannot be changed")
        if archived and balances(db, user_id).pots.get(pot.id, 0) != 0:
            raise InvalidOperation("Move the money out of this pot before archiving it")
        if name is not None:
            pot.name = name.strip()
        if protected is not None:
            pot.protected = protected
        if archived is not None:
            pot.archived = archived
        if account_id is not _UNSET:
            pot.account_id = _home_account(db, user_id, account_id)
    return pot


# ---------------------------------------------------------------- transactions
def fingerprint(account_id: int, amount: int, direction: Direction, occurred_at: datetime,
                counterparty: str | None, external_ref: str | None) -> str:
    """Duplicate key: bank reference if present, otherwise the transaction's content (REQ-IMP-04)."""
    if external_ref:
        raw = f"ref|{account_id}|{external_ref.strip().lower()}"
    else:
        ts = occurred_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M")
        cp = " ".join((counterparty or "").lower().split())
        raw = f"content|{account_id}|{amount}|{direction.value}|{ts}|{cp}"
    return hashlib.sha256(raw.encode()).hexdigest()


def record_transaction(
    db: Session, user_id: int, account_id: int, amount: int, direction: Direction,
    occurred_at: datetime, *, counterparty: str | None = None, source: str = "manual",
    external_ref: str | None = None, operation_id: str | None = None, fee: int = 0,
    category: str | None = None, counterparty_id: int | None = None,
) -> tuple[Transaction, bool]:
    """Post a real money movement to its account and to Pending (REQ-IMP-03).

    Returns (transaction, created). Duplicates return the existing transaction with created=False.
    """
    if amount <= 0:
        raise InvalidOperation("Amount must be positive; use direction for in/out")
    if occurred_at.tzinfo is None:
        occurred_at = occurred_at.replace(tzinfo=timezone.utc)
    occurred_at = occurred_at.astimezone(timezone.utc)  # store UTC everywhere
    with atomic(db):
        acct = _owned(db, Account, account_id, user_id)
        if acct.archived:
            raise InvalidOperation("Account is archived")
        if source == "manual" and not external_ref:
            # Typed in by the user: two identical teas in one minute are two teas. Only a retry of the
            # same submit (same operation id) counts as a duplicate.
            fp = hashlib.sha256(f"manual|{user_id}|{operation_id or secrets.token_hex(16)}".encode()).hexdigest()
        else:
            fp = fingerprint(account_id, amount, direction, occurred_at, counterparty, external_ref)
        existing = db.scalar(select(Transaction).where(Transaction.user_id == user_id, Transaction.fingerprint == fp))
        if existing is not None:
            return existing, False
        txn = Transaction(
            user_id=user_id, account_id=account_id, amount=amount, direction=direction,
            occurred_at=occurred_at, counterparty=counterparty, source=source,
            external_ref=external_ref, fingerprint=fp, fee=fee, category=category,
            counterparty_id=counterparty_id,
        )
        from app.services import labels
        labels.auto_label(db, txn)  # REQ-LBL-03: what it was for, from the payee
        db.add(txn)
        db.flush()
        signed = amount if direction == Direction.credit else -amount
        pending = system_pot(db, user_id, PotKind.pending)
        _post(
            db, user_id, operation_id or f"txn:{fp}", EntryKind.transaction,
            [(account_id, signed)], [(pending.id, signed)],
            actor=Actor.system, effective_at=occurred_at, transaction_id=txn.id,
            memo=counterparty,
        )
    return txn, True


def unsorted_spending(db: Session, user_id: int) -> int:
    """Paisa paid out in transactions not sorted into a pot yet. They sit as a minus in Pending, so the pots
    they will come from still look full; Free to spend takes this off (unsorted money in is not counted)."""
    # PostgreSQL returns SUM(bigint) as numeric (Decimal); keep paisa an int.
    return int(db.scalar(select(func.coalesce(func.sum(Transaction.amount), 0)).where(
        Transaction.user_id == user_id, Transaction.status == TxnStatus.pending,
        Transaction.direction == Direction.debit, Transaction.parent_id.is_(None))) or 0)


def _signed(txn: Transaction) -> int:
    return txn.amount if txn.direction == Direction.credit else -txn.amount


# These intents leave the money in Pending, where the two legs cancel out.
NO_POT_INTENTS = {Intent.own_transfer, Intent.reversal}


def _uses_pots(db: Session, user_id: int) -> bool:
    return features.POTS in features.of_id(db, user_id)


def check_pots_cover(db: Session, user_id: int, out: dict[int, int], resorting: "Transaction | None" = None) -> None:
    """Money going out must come from pots that hold it (REQ-LED-17): a pot at PKR 0 can't pay PKR 140.
    `out` maps pot id to the paisa leaving it. When `resorting` is a transaction that is already sorted,
    what it currently takes from its pots counts as available, since re-sorting gives that back first."""
    have = dict(balances(db, user_id).pots)
    if resorting is not None and resorting.status == TxnStatus.assigned and resorting.direction == Direction.debit:
        kids = list(db.scalars(select(Transaction).where(Transaction.parent_id == resorting.id)))
        for t in kids or [resorting]:
            if t.pot_id is not None:
                have[t.pot_id] = have.get(t.pot_id, 0) + t.amount
    for pot_id, amount in out.items():
        if amount <= 0:
            continue
        held = have.get(pot_id, 0)
        if amount > held:
            pot = db.get(Pot, pot_id)
            if pot is None or pot.user_id != user_id:
                raise NotFound(f"Pot {pot_id} not found")
            if pot.kind == PotKind.unallocated and not _uses_pots(db, user_id):
                continue   # one balance, no pots to choose from: the bank already let the payment through
            name = "Not in a pot yet" if pot.kind == PotKind.unallocated else pot.name
            raise InvalidOperation(
                f"{name} only has PKR {max(held, 0) / 100:,.0f}, so it can't pay PKR {amount / 100:,.0f}. "
                "Choose a pot that has enough, move money into it first, or split the payment across pots.")


def assign_transaction(
    db: Session, user_id: int, transaction_id: int, intent: Intent, pot_id: int | None = None, *,
    actor: Actor = Actor.user, operation_id: str | None = None, to_account_id: int | None = None,
) -> Transaction:
    """Move a Pending transaction into a pot (REQ-REV-02).

    Own transfers don't move money between pots: the outgoing and incoming legs
    cancel out inside Pending (BR-01).
    """
    op = operation_id or new_operation_id()
    with atomic(db):
        txn = _owned(db, Transaction, transaction_id, user_id)
        if _existing_entry(db, user_id, op) is not None:
            return txn  # idempotent replay
        if txn.status != TxnStatus.pending:
            raise InvalidOperation("Transaction is already assigned; use reassign")
        if intent == Intent.reversal and txn.related_txn_id is None:
            raise InvalidOperation("A reversal needs the payment it cancels. Sort this as a loan repayment, income or other instead")
        if intent in NO_POT_INTENTS:
            if pot_id is not None:
                raise InvalidOperation(f"{intent.value} is not assigned to a pot")
            txn.intent, txn.status, txn.pot_id, txn.assignment_entry_id = intent, TxnStatus.assigned, None, None
            if intent == Intent.own_transfer:
                if txn.related_txn_id is None:
                    _pair_sorted_transfer(db, user_id, txn)
                flag_transfer_pots(db, user_id, txn)
            return txn
        if pot_id is None and not _uses_pots(db, user_id):
            pot_id = system_pot(db, user_id, PotKind.unallocated).id   # no pots in this Tally: it all sits in one place
        if pot_id is None:
            raise InvalidOperation("A pot is required for this intent")
        pot = _owned(db, Pot, pot_id, user_id)
        if pot.kind == PotKind.pending or pot.archived:
            raise InvalidOperation("Choose an active pot other than Pending")
        pending = system_pot(db, user_id, PotKind.pending)
        s = _signed(txn)
        if s < 0 and actor != Actor.system:
            check_pots_cover(db, user_id, {pot.id: -s})
        entry = _post(
            db, user_id, op, EntryKind.assignment, [], [(pending.id, -s), (pot.id, s)],
            actor=actor, transaction_id=txn.id, memo=f"{intent.value} -> {pot.name}",
        )
        txn.intent, txn.pot_id, txn.status, txn.assignment_entry_id = intent, pot.id, TxnStatus.assigned, entry.id
        # Money that came in to one account but belongs in another is a reminder to move it (REQ-LED-15).
        belongs = pot.account_id if pot.account_id is not None else (
            _home_account(db, user_id, to_account_id) if to_account_id is not None else None)
        if belongs is not None:
            from app.services import moves
            moves.plan(db, user_id, txn, [(belongs, txn.amount)])
        if s < 0 and intent in (Intent.purchase, Intent.other):
            from app.services import notify
            notify.check_limits(db, user_id)  # REQ-NOT-06: close to or over a spending limit
    return txn


def _pots_homed_in(db: Session, user_id: int, account_ids: list[int]) -> bool:
    return db.scalar(select(func.count(Pot.id)).where(
        Pot.user_id == user_id, Pot.kind == PotKind.user, Pot.archived.is_(False),
        Pot.account_id.in_(account_ids))) > 0


def _transfer_legs(db: Session, txn: Transaction) -> tuple[Transaction, Transaction] | None:
    """(outgoing, incoming) legs of a paired own transfer, or None if it isn't paired yet."""
    if txn.related_txn_id is None:
        return None
    other = db.get(Transaction, txn.related_txn_id)
    if other is None or other.intent != Intent.own_transfer or txn.intent != Intent.own_transfer:
        return None
    return (txn, other) if txn.direction == Direction.debit else (other, txn)


TRANSFER_PAIR_WINDOW_S = 30 * 60


def _pair_sorted_transfer(db: Session, user_id: int, txn: Transaction) -> None:
    """Sorting both sides of a transfer by hand links them (as alert pairing does, BR-01): opposite
    direction, another account, same amount ignoring fees, within 30 minutes, and exactly one match."""
    opposite = Direction.credit if txn.direction == Direction.debit else Direction.debit
    principal = txn.amount - (txn.fee or 0)
    when = txn.occurred_at.replace(tzinfo=None) if txn.occurred_at.tzinfo is None else \
        txn.occurred_at.astimezone(timezone.utc).replace(tzinfo=None)
    cands = []
    for c in db.scalars(select(Transaction).where(
            Transaction.user_id == user_id, Transaction.id != txn.id, Transaction.account_id != txn.account_id,
            Transaction.direction == opposite, Transaction.intent == Intent.own_transfer,
            Transaction.related_txn_id.is_(None))):
        cw = c.occurred_at.replace(tzinfo=None) if c.occurred_at.tzinfo is None else \
            c.occurred_at.astimezone(timezone.utc).replace(tzinfo=None)
        if c.amount - (c.fee or 0) == principal and abs((cw - when).total_seconds()) <= TRANSFER_PAIR_WINDOW_S:
            cands.append(c)
    if len(cands) == 1:
        txn.related_txn_id, cands[0].related_txn_id = cands[0].id, txn.id


TRANSFER_LEG_SOURCE = "manual:transfer"   # the side of a transfer Tally added because no alert came
# Sorts that may turn out to be one side of a transfer between the user's own accounts.
TRANSFER_RESORTABLE = {Intent.own_transfer, Intent.purchase, Intent.income, Intent.other}
TRANSFER_MATCH_WINDOW_S = 24 * 3600


def _when(t: Transaction) -> datetime:
    return t.occurred_at.replace(tzinfo=None) if t.occurred_at.tzinfo is None else \
        t.occurred_at.astimezone(timezone.utc).replace(tzinfo=None)


def complete_transfer(db: Session, user_id: int, transaction_id: int,
                      other_account_id: int | None = None) -> Transaction:
    """Sort a transaction as a transfer between the user's own accounts, with both sides (REQ-CPY-09).

    A transfer is never recorded one-sided: that would take money out of one account without it
    arriving anywhere. The other side is, in order:
      1. an unlinked transaction already in Tally going the opposite way for the same amount (fees
         ignored), in the chosen account within a day, or in any other account within 30 minutes;
      2. otherwise a new transaction Tally adds to the chosen account, marked as added by the user.
    With no other side and no account chosen, it refuses, and the transaction stays in Review.
    """
    with atomic(db):
        txn = _owned(db, Transaction, transaction_id, user_id)
        if txn.related_txn_id is not None:
            relinked = _resume_linked_transfer(db, user_id, txn, other_account_id)
            if relinked is not None:
                return relinked
        if other_account_id is not None:
            other_acct = _owned(db, Account, other_account_id, user_id)
            if other_acct.id == txn.account_id:
                raise InvalidOperation("Choose a different account from the one this transaction is in")
            if other_acct.archived:
                raise InvalidOperation("That account is archived")
        opposite = Direction.credit if txn.direction == Direction.debit else Direction.debit
        principal = txn.amount - (txn.fee or 0)
        window = TRANSFER_MATCH_WINDOW_S if other_account_id is not None else TRANSFER_PAIR_WINDOW_S
        q = select(Transaction).where(
            Transaction.user_id == user_id, Transaction.id != txn.id, Transaction.direction == opposite,
            Transaction.related_txn_id.is_(None),
            Transaction.account_id == other_account_id if other_account_id is not None
            else Transaction.account_id != txn.account_id)
        # The other side may still be in Review, already a transfer, or sorted as something else by
        # mistake (income, purchase, other): then it is moved into the transfer instead of Tally adding
        # a second copy of it. Loan sides and split parts are left alone.
        cands = [c for c in db.scalars(q)
                 if c.amount - (c.fee or 0) == principal and c.parent_id is None
                 and (c.status == TxnStatus.pending or c.intent in TRANSFER_RESORTABLE)
                 and not db.scalar(select(Transaction.id).where(Transaction.parent_id == c.id).limit(1))
                 and abs((_when(c) - _when(txn)).total_seconds()) <= window]
        cands.sort(key=lambda c: abs((_when(c) - _when(txn)).total_seconds()))
        if cands and (other_account_id is not None or len(cands) == 1):
            other = cands[0]
        elif other_account_id is None:
            raise TransferNeedsOtherSide()
        else:
            other, _ = record_transaction(
                db, user_id, other_account_id, principal, opposite, txn.occurred_at,
                counterparty=txn.counterparty, source=TRANSFER_LEG_SOURCE,
                external_ref=f"transfer-of:{txn.id}", counterparty_id=txn.counterparty_id)
        txn.related_txn_id, other.related_txn_id = other.id, txn.id
        for t in (txn, other):
            if t.status == TxnStatus.assigned and t.intent != Intent.own_transfer:
                check_unsort_cover(db, user_id, t)  # its pot may have spent it already (no double count)
                unassign_transaction(db, user_id, t.id)
            if t.status == TxnStatus.pending:
                assign_transaction(db, user_id, t.id, Intent.own_transfer)
        flag_transfer_pots(db, user_id, txn)
    return txn


def suspected_transfers(db: Session, user_id: int) -> list[tuple[Transaction, Transaction]]:
    """Money that left one of the user's accounts and arrived in another (same amount ignoring fees,
    within 30 minutes) but is counted as spending, income or other instead of a transfer. Each pair
    is returned (outgoing, incoming) only when neither side has any other candidate."""
    rows = list(db.scalars(select(Transaction).where(
        Transaction.user_id == user_id, Transaction.related_txn_id.is_(None), Transaction.parent_id.is_(None),
        Transaction.status == TxnStatus.assigned,
        Transaction.intent.in_([Intent.purchase, Intent.income, Intent.other]))))
    split_parents = set(db.scalars(select(Transaction.parent_id).where(
        Transaction.user_id == user_id, Transaction.parent_id.is_not(None))))
    rows = [t for t in rows if t.id not in split_parents]
    outs = [t for t in rows if t.direction == Direction.debit]
    ins = [t for t in rows if t.direction == Direction.credit]

    def match(a: Transaction, b: Transaction) -> bool:
        return (a.account_id != b.account_id and a.amount - (a.fee or 0) == b.amount - (b.fee or 0)
                and abs((_when(a) - _when(b)).total_seconds()) <= TRANSFER_PAIR_WINDOW_S)
    pairs = []
    for o in outs:
        cand = [i for i in ins if match(o, i)]
        if len(cand) == 1 and sum(match(x, cand[0]) for x in outs) == 1:
            pairs.append((o, cand[0]))
    return sorted(pairs, key=lambda p: _when(p[0]), reverse=True)


def link_as_transfer(db: Session, user_id: int, out_id: int, in_id: int) -> Transaction:
    """Count two transactions the user confirmed as one transfer between their own accounts."""
    with atomic(db):
        out, inc = _owned(db, Transaction, out_id, user_id), _owned(db, Transaction, in_id, user_id)
        if (out.direction, inc.direction) != (Direction.debit, Direction.credit) or out.account_id == inc.account_id:
            raise InvalidOperation("Choose money leaving one of your accounts and arriving in another")
        if out.amount - (out.fee or 0) != inc.amount - (inc.fee or 0):
            raise InvalidOperation("The two amounts don't match")
        if out.related_txn_id is not None or inc.related_txn_id is not None:
            raise InvalidOperation("One of these is already linked to another transaction")
        for t in (out, inc):
            if t.parent_id is not None or (t.status == TxnStatus.assigned and t.intent not in TRANSFER_RESORTABLE):
                raise InvalidOperation("Undo the loan or split on this payment first")
        out.related_txn_id, inc.related_txn_id = inc.id, out.id
        for t in (out, inc):
            if t.status == TxnStatus.assigned and t.intent != Intent.own_transfer:
                check_unsort_cover(db, user_id, t)  # its pot may have spent it already (no double count)
                unassign_transaction(db, user_id, t.id)
            if t.status == TxnStatus.pending:
                assign_transaction(db, user_id, t.id, Intent.own_transfer)
        flag_transfer_pots(db, user_id, out)
    return out


def _resume_linked_transfer(db: Session, user_id: int, txn: Transaction,
                            other_account_id: int | None) -> Transaction | None:
    """A transaction already linked to another one is being sorted as a transfer.

    Before both sides went back to Review together, sending one side back left it linked to the other
    (still sorted as a transfer), so sorting it again was refused. Now: if the linked side is its
    matching other side (opposite way, same amount ignoring fees, in the chosen account if one was
    chosen), the transfer is simply sorted again. Otherwise the old link is stale: it is undone, the
    old side goes back to Review too, and the transfer is matched afresh (returns None).
    A link that isn't a transfer (a reversal) is never undone here.
    """
    if txn.status == TxnStatus.assigned and txn.intent == Intent.own_transfer:
        raise InvalidOperation("This transaction is already linked to another one")
    other = db.get(Transaction, txn.related_txn_id)
    if other is not None and Intent.reversal in (txn.intent, other.intent):
        raise InvalidOperation("This is linked to the payment it reverses. Send that back to Review first")
    fits = (other is not None and other.user_id == user_id and other.related_txn_id == txn.id
            and other.direction != txn.direction and other.account_id != txn.account_id
            and other.amount - (other.fee or 0) == txn.amount - (txn.fee or 0)
            and (other_account_id is None or other.account_id == other_account_id)
            and (other.status == TxnStatus.pending or other.intent in TRANSFER_RESORTABLE))
    if fits:
        for t in (txn, other):
            if t.status == TxnStatus.assigned and t.intent != Intent.own_transfer:
                unassign_transaction(db, user_id, t.id)
            if t.status == TxnStatus.pending:
                assign_transaction(db, user_id, t.id, Intent.own_transfer)
        flag_transfer_pots(db, user_id, txn)
        return txn
    txn.related_txn_id = None
    if other is not None and other.related_txn_id == txn.id:
        other.related_txn_id = None
        if other.status == TxnStatus.assigned and other.intent == Intent.own_transfer:
            if other.assignment_entry_id is not None:
                _reverse(db, user_id, other.assignment_entry_id, new_operation_id())
            other.intent, other.pot_id, other.status, other.assignment_entry_id = None, None, TxnStatus.pending, None
    db.flush()
    undo_stray_transfer_pots(db, user_id, [txn.id, other.id if other is not None else None])
    return None


def unpaired_transfers(db: Session, user_id: int) -> list[Transaction]:
    """Transactions sorted as own transfers with no other side: money that left or arrived alone."""
    return list(db.scalars(select(Transaction).where(
        Transaction.user_id == user_id, Transaction.intent == Intent.own_transfer,
        Transaction.status == TxnStatus.assigned, Transaction.related_txn_id.is_(None),
    ).order_by(Transaction.occurred_at.desc())))


def adopt_transfer_leg(db: Session, user_id: int, account_id: int, amount: int, direction: Direction,
                       occurred_at: datetime, *, source: str, external_ref: str | None,
                       counterparty: str | None, counterparty_id: int | None, fee: int = 0) -> Transaction | None:
    """A bank alert that arrives after the user added that side of a transfer by hand is matched to
    the hand-added side instead of being counted twice (REQ-CPY-10). Exactly one candidate, same
    account and direction, same amount without the bank's fee, within a day. A fee is recorded on its
    own, in Review, since the side added by hand never included it."""
    when = occurred_at.replace(tzinfo=None) if occurred_at.tzinfo is None else \
        occurred_at.astimezone(timezone.utc).replace(tzinfo=None)
    cands = [c for c in db.scalars(select(Transaction).where(
        Transaction.user_id == user_id, Transaction.account_id == account_id, Transaction.direction == direction,
        Transaction.source == TRANSFER_LEG_SOURCE, Transaction.amount == amount - (fee or 0),
        Transaction.status != TxnStatus.discarded))
        if abs((_when(c) - when).total_seconds()) <= TRANSFER_MATCH_WINDOW_S]
    if len(cands) != 1:
        return None
    leg = cands[0]
    fp = fingerprint(account_id, amount, direction, occurred_at, counterparty, external_ref)
    if db.scalar(select(Transaction).where(Transaction.user_id == user_id, Transaction.fingerprint == fp)) is not None:
        return None
    with atomic(db):
        leg.source, leg.external_ref, leg.fingerprint = source, external_ref, fp
        leg.counterparty = counterparty or leg.counterparty
        leg.counterparty_id = counterparty_id or leg.counterparty_id
        if fee:
            record_transaction(db, user_id, account_id, fee, Direction.debit, occurred_at,
                               counterparty=f"Bank fee: {counterparty or 'transfer'}", source=source,
                               external_ref=f"{external_ref}:fee" if external_ref else None)
    return leg


def _posting(db: Session, user_id: int, txn: Transaction) -> JournalEntry | None:
    """The live (not reversed) entry that put this transaction's money on its account."""
    entries = list(db.scalars(select(JournalEntry).where(
        JournalEntry.user_id == user_id, JournalEntry.transaction_id == txn.id,
        JournalEntry.kind == EntryKind.transaction).order_by(JournalEntry.id)))
    reversed_ids = set(db.scalars(select(JournalEntry.reverses_id).where(
        JournalEntry.reverses_id.in_([e.id for e in entries])))) if entries else set()
    live = [e for e in entries if e.id not in reversed_ids]
    return live[-1] if live else None


def discard_transaction(db: Session, user_id: int, transaction_id: int) -> Transaction:
    """Remove a transaction from Review that shouldn't be there (a duplicate, a test, an alert that
    wasn't a real payment). Its money is taken back off the account; the row stays, marked discarded,
    so the same alert is recognised and not added again, and so it can be restored."""
    with atomic(db):
        txn = _owned(db, Transaction, transaction_id, user_id)
        if txn.status != TxnStatus.pending:
            raise InvalidOperation("Only transactions still in Review can be discarded. Send it back to Review first")
        if txn.parent_id is not None:
            raise InvalidOperation("This is one part of a split payment")
        entry = _posting(db, user_id, txn)
        if entry is not None:
            accs = [(p.account_id, -p.amount) for p in entry.postings if p.account_id is not None]
            pots = [(p.pot_id, -p.amount) for p in entry.postings if p.pot_id is not None]
            _post(db, user_id, new_operation_id(), EntryKind.reversal, accs, pots, reverses_id=entry.id,
                  transaction_id=txn.id, memo=f"Discarded: reverses entry {entry.id}")
        other = db.get(Transaction, txn.related_txn_id) if txn.related_txn_id is not None else None
        if txn.related_txn_id is not None:
            if other is not None and other.related_txn_id == txn.id:
                other.related_txn_id = None
                other.pot_move_pending = False
            txn.related_txn_id = None
        from app.services import moves
        moves.cancel_for(db, txn.id)
        txn.status, txn.auto_sorted = TxnStatus.discarded, False
        db.flush()
        undo_stray_transfer_pots(db, user_id, [txn.id, other.id if other is not None else None])
    return txn


def restore_transaction(db: Session, user_id: int, transaction_id: int) -> Transaction:
    """Undo a discard: the money goes back on the account and the transaction back to Review."""
    with atomic(db):
        txn = _owned(db, Transaction, transaction_id, user_id)
        if txn.status != TxnStatus.discarded:
            raise InvalidOperation("This transaction isn't discarded")
        signed = txn.amount if txn.direction == Direction.credit else -txn.amount
        pending = system_pot(db, user_id, PotKind.pending)
        _post(db, user_id, new_operation_id(), EntryKind.transaction, [(txn.account_id, signed)],
              [(pending.id, signed)], actor=Actor.user, effective_at=txn.occurred_at, transaction_id=txn.id,
              memo=txn.counterparty)
        txn.status = TxnStatus.pending
    return txn


def flag_transfer_pots(db: Session, user_id: int, txn: Transaction) -> None:
    """When both legs of an own transfer are sorted and either account holds pots, the user is asked
    which pot the money left and which it joined (REQ-CPY-06). Flag lives on the outgoing leg."""
    legs = _transfer_legs(db, txn)
    if legs is None:
        return
    out, inc = legs
    if _transfer_entries(db, user_id, out.id):
        return  # pots already moved for this transfer
    # The user moved the pots first (Pots page, or sorted money into another account's pot) and Tally
    # listed "move the money" as a to-do. This transfer is that move: close the to-do and don't ask
    # about pots again, or the same pots would move twice (REQ-LED-15, REQ-CPY-06).
    if db.scalar(select(AccountMove.id).where(AccountMove.txn_id == out.id, AccountMove.done_at.is_not(None))):
        out.pot_move_pending = False
        return  # already matched to its to-do (this runs once per leg)
    todo = db.scalar(select(AccountMove).where(
        AccountMove.user_id == user_id, AccountMove.done_at.is_(None),
        AccountMove.from_account_id == out.account_id, AccountMove.to_account_id == inc.account_id,
        AccountMove.amount == inc.amount).order_by(AccountMove.id))
    if todo is not None:
        todo.done_at, todo.txn_id = _now(), out.id
        out.pot_move_pending = False
        return
    out.pot_move_pending = _uses_pots(db, user_id) and _pots_homed_in(db, user_id, [out.account_id, inc.account_id])


def _transfer_entries(db: Session, user_id: int, out_txn_id: int) -> list[JournalEntry]:
    """Live (not reversed) pot moves recorded for a transfer."""
    entries = list(db.scalars(select(JournalEntry).where(
        JournalEntry.user_id == user_id, JournalEntry.transaction_id == out_txn_id,
        JournalEntry.kind == EntryKind.reallocation)))
    reversed_ids = set(db.scalars(select(JournalEntry.reverses_id).where(
        JournalEntry.reverses_id.in_([e.id for e in entries])))) if entries else set()
    return [e for e in entries if e.id not in reversed_ids]


def _is_live_transfer_out(db: Session, txn: Transaction | None) -> bool:
    """The sending side of a transfer that is still sorted and linked to its other side."""
    if txn is None or txn.status != TxnStatus.assigned or txn.direction != Direction.debit:
        return False
    return _transfer_legs(db, txn) is not None and db.get(Transaction, txn.related_txn_id).status == TxnStatus.assigned


def undo_stray_transfer_pots(db: Session, user_id: int, txn_ids: list[int] | None = None) -> int:
    """Failsafe: pot moves recorded for a transfer only stand while that transfer does. If a transfer
    was sent back to Review, discarded, unlinked or relinked to another side, its pot moves are
    reversed here, so moving the pots again can never count them twice. Returns how many it reversed.
    With txn_ids, only those transactions are checked; otherwise every transfer pot move is."""
    q = select(JournalEntry).where(JournalEntry.user_id == user_id, JournalEntry.kind == EntryKind.reallocation,
                                   JournalEntry.transaction_id.is_not(None))
    if txn_ids is not None:
        ids = [i for i in txn_ids if i is not None]
        if not ids:
            return 0
        q = q.where(JournalEntry.transaction_id.in_(ids))
    entries = list(db.scalars(q))
    if not entries:
        return 0
    reversed_ids = set(db.scalars(select(JournalEntry.reverses_id).where(
        JournalEntry.reverses_id.in_([e.id for e in entries]))))
    n = 0
    for e in entries:
        if e.id in reversed_ids or _is_live_transfer_out(db, db.get(Transaction, e.transaction_id)):
            continue
        _reverse(db, user_id, e.id, new_operation_id())
        n += 1
    return n


def repair_transfer_pots(db: Session, user_id: int) -> int:
    """Check every transfer pot move and reverse any left behind by a transfer that no longer stands."""
    with atomic(db):
        return undo_stray_transfer_pots(db, user_id)


@dataclass
class PotMove:
    from_pot: int
    to_pot: int
    amount: int


def move_transfer_pots(db: Session, user_id: int, transaction_id: int, moves: list[PotMove], *,
                       confirm_protected: bool = False, operation_id: str | None = None) -> list[JournalEntry]:
    """Record which pots an own transfer moved money between (REQ-CPY-06/07).

    Each move takes money out of a pot kept in the sending account and puts it in a pot kept in the
    receiving account (pots with no home account and Unallocated fit either side). Moves may split the
    amount, and must add up to what arrived. An empty list means "no pot changed" and just clears the
    question. Pot moves change no account balance; the transfer legs already did that.
    """
    op = operation_id or new_operation_id()
    with atomic(db):
        txn = _owned(db, Transaction, transaction_id, user_id)
        legs = _transfer_legs(db, txn)
        if legs is None:
            raise InvalidOperation("This is not a paired transfer between your own accounts")
        out, inc = legs
        if _existing_entry(db, user_id, f"{op}:0") is not None:
            return _transfer_entries(db, user_id, out.id)  # idempotent replay
        # Pot moves left behind by an earlier version of this transfer (sorted, undone, sorted again
        # with the sides the other way round) are reversed before new ones are recorded.
        undo_stray_transfer_pots(db, user_id, [inc.id])
        if _transfer_entries(db, user_id, out.id):
            raise InvalidOperation("Pots were already moved for this transfer; undo that first")
        if moves and sum(m.amount for m in moves) != inc.amount:
            raise InvalidOperation(f"Pot moves must add up to the amount transferred ({inc.amount} paisa)")
        b = balances(db, user_id)
        entries = []
        for i, m in enumerate(moves):
            if m.amount <= 0:
                raise InvalidOperation("Each pot move needs a positive amount")
            src, dst = _owned(db, Pot, m.from_pot, user_id), _owned(db, Pot, m.to_pot, user_id)
            if src.id == dst.id:
                raise InvalidOperation("Choose two different pots")
            if PotKind.pending in (src.kind, dst.kind) or dst.archived:
                raise InvalidOperation("Choose active pots other than Pending")
            if src.account_id not in (None, out.account_id):
                raise InvalidOperation(f"'{src.name}' is kept in another account, not the one the money left")
            if dst.account_id not in (None, inc.account_id):
                raise InvalidOperation(f"'{dst.name}' is kept in another account, not the one the money reached")
            # A pot can't give more than it holds (as on the Pots page), so pots never go below zero.
            held = b.pots.get(src.id, 0) - sum(x.amount for x in moves[:i] if x.from_pot == src.id)
            if m.amount > held:
                raise InvalidOperation(
                    f"{src.name} only has PKR {max(held, 0) / 100:,.0f}, so PKR {m.amount / 100:,.0f} can't have "
                    "left it. Choose the pot the money really came from, or 'No pot changed' if you already "
                    "moved the pots yourself.")
            if src.protected and not confirm_protected:
                raise ProtectedPotError(src, m.amount, b.pots.get(src.id, 0) - m.amount)
            entries.append(_post(db, user_id, f"{op}:{i}", EntryKind.reallocation, [],
                                 [(src.id, -m.amount), (dst.id, m.amount)], transaction_id=out.id,
                                 memo=f"Transfer: {src.name} -> {dst.name}"))
        out.pot_move_pending = False
    return entries


def undo_transfer_pots(db: Session, user_id: int, transaction_id: int) -> None:
    """Reverse the pot moves of a transfer and ask again."""
    with atomic(db):
        txn = _owned(db, Transaction, transaction_id, user_id)
        legs = _transfer_legs(db, txn)
        if legs is None:
            raise InvalidOperation("This is not a paired transfer between your own accounts")
        out, _ = legs
        for e in _transfer_entries(db, user_id, out.id):
            _reverse(db, user_id, e.id, new_operation_id())
        flag_transfer_pots(db, user_id, out)


def suggest_transfer_pots(db: Session, user_id: int, transaction_id: int) -> PotMove | None:
    """Best guess for the Review card: the pots this account pair used last time; otherwise the
    sending account's pot that can cover the amount (largest first) and the receiving account's
    largest pot, falling back to Unallocated."""
    txn = _owned(db, Transaction, transaction_id, user_id)
    legs = _transfer_legs(db, txn)
    if legs is None:
        return None
    out, inc = legs
    pots = [p for p in db.scalars(select(Pot).where(Pot.user_id == user_id, Pot.archived.is_(False)))
            if p.kind != PotKind.pending]
    by_id = {p.id: p for p in pots}
    # 1. same account pair as an earlier transfer
    earlier = db.scalars(select(Transaction).where(
        Transaction.user_id == user_id, Transaction.id != out.id, Transaction.account_id == out.account_id,
        Transaction.intent == Intent.own_transfer, Transaction.direction == Direction.debit,
    ).order_by(Transaction.occurred_at.desc()).limit(20))
    for e in earlier:
        legs_e = _transfer_legs(db, e)
        if legs_e is None or legs_e[1].account_id != inc.account_id:
            continue
        for je in _transfer_entries(db, user_id, e.id):
            neg = [p.pot_id for p in je.postings if p.amount < 0]
            pos = [p.pot_id for p in je.postings if p.amount > 0]
            if neg and pos and neg[0] in by_id and pos[0] in by_id:
                return PotMove(neg[0], pos[0], inc.amount)
    # 2. by home account and balance
    b = balances(db, user_id)
    unalloc = next((p for p in pots if p.kind == PotKind.unallocated), None)
    src_pots = sorted((p for p in pots if p.account_id == out.account_id), key=lambda p: -b.pots.get(p.id, 0))
    dst_pots = sorted((p for p in pots if p.account_id == inc.account_id), key=lambda p: -b.pots.get(p.id, 0))
    covering = [p for p in src_pots if b.pots.get(p.id, 0) >= inc.amount and not p.protected]
    src = (covering or src_pots or [unalloc])[0]
    dst = (dst_pots or [unalloc])[0]
    if src is None or dst is None or src.id == dst.id:
        return None
    return PotMove(src.id, dst.id, inc.amount)


def _unlink_loan(db: Session, txn: Transaction) -> None:
    """Un-sorting a loan transaction undoes what sorting it recorded (REQ-LON-09): its repayment is
    removed, and a loan it started is deleted, unless repayments were recorded against that loan."""
    from app.services import peers
    pays = list(db.scalars(select(LoanPayment).where(LoanPayment.transaction_id == txn.id)))
    pays += db.scalars(select(LoanPayment).where(LoanPayment.settlement_txn_id == txn.id)).all()
    for pay in pays:
        peers.payment_removed(db, pay)
        if pay in pay.loan.payments:
            pay.loan.payments.remove(pay)  # keeps the loan's list in step in this session (delete-orphan)
        else:
            db.delete(pay)
    loan = db.scalar(select(Loan).where(Loan.transaction_id == txn.id))
    if loan is not None:
        if loan.payments:
            raise InvalidOperation(f"The loan with {loan.person} already has repayments; remove them on the Loans page first")
        peers.loan_removed(db, loan)
        db.delete(loan)
    db.flush()


def unassign_transaction(db: Session, user_id: int, transaction_id: int, operation_id: str | None = None) -> Transaction:
    """Undo an assignment with a reversing entry; the transaction returns to Pending (REQ-REV-04)."""
    with atomic(db):
        txn = _owned(db, Transaction, transaction_id, user_id)
        txn.auto_sorted = False
        if txn.status != TxnStatus.assigned:
            raise InvalidOperation("Transaction is not assigned")
        if txn.parent_id is not None:
            raise InvalidOperation("This is one part of a split payment; undo the split on the payment itself")
        from app.services import moves
        moves.cancel_for(db, txn.id)
        for part in db.scalars(select(Transaction).where(Transaction.parent_id == txn.id)):
            if part.intent in (Intent.loan_given, Intent.loan_repayment):
                _unlink_loan(db, part)  # a part's repayment goes with it (REQ-REV-08)
            db.delete(part)
        db.flush()
        if txn.intent in (Intent.loan_given, Intent.loan_repayment):
            _unlink_loan(db, txn)
        other_side = None
        if txn.intent == Intent.own_transfer and (legs := _transfer_legs(db, txn)) is not None:
            for e in _transfer_entries(db, user_id, legs[0].id):  # un-sorting a transfer undoes its pot moves
                _reverse(db, user_id, e.id, new_operation_id())
            legs[0].pot_move_pending = False
            other_side = legs[1] if legs[0].id == txn.id else legs[0]
        if txn.assignment_entry_id is not None:
            _reverse(db, user_id, txn.assignment_entry_id, operation_id or new_operation_id())
        txn.intent, txn.pot_id, txn.status, txn.assignment_entry_id = None, None, TxnStatus.pending, None
        txn.rule_id = None  # a user correction means no rule is responsible any more
        txn.old_loan_hidden = False  # cleared from old loan sorts once; a new sort starts clean
        if other_side is not None:
            # A transfer has two sides: sending one back to Review sends the other too, and unlinks
            # them, so neither stays counted on its own. Sorting either side as a transfer again
            # relinks them (a side Tally added is matched, not added twice).
            txn.related_txn_id = other_side.related_txn_id = None
            if other_side.status == TxnStatus.assigned:
                if other_side.assignment_entry_id is not None:
                    _reverse(db, user_id, other_side.assignment_entry_id, new_operation_id())
                other_side.intent, other_side.pot_id, other_side.status = None, None, TxnStatus.pending
                other_side.assignment_entry_id, other_side.rule_id, other_side.auto_sorted = None, None, False
        db.flush()
        undo_stray_transfer_pots(db, user_id, [txn.id, other_side.id if other_side is not None else None])
    return txn


def unsort_effects(db: Session, user_id: int, txn: Transaction) -> dict[int, int]:
    """What sending a sorted transaction back to Review would do to each pot (Pending left out): its sort
    is reversed and, for a transfer, the pot moves recorded for it are too."""
    out: dict[int, int] = {}
    if txn.status != TxnStatus.assigned:
        return out
    entries: list[JournalEntry] = []
    if txn.assignment_entry_id is not None:
        entries.append(db.get(JournalEntry, txn.assignment_entry_id))
    if txn.intent == Intent.own_transfer and (legs := _transfer_legs(db, txn)) is not None:
        entries += _transfer_entries(db, user_id, legs[0].id)
        other = legs[1] if legs[0].id == txn.id else legs[0]
        if other.status == TxnStatus.assigned and other.assignment_entry_id is not None:
            entries.append(db.get(JournalEntry, other.assignment_entry_id))
    pending = system_pot(db, user_id, PotKind.pending).id
    for e in entries:
        if e is None:
            continue
        for p in e.postings:
            if p.pot_id is not None and p.pot_id != pending:
                out[p.pot_id] = out.get(p.pot_id, 0) - p.amount
    return out


def check_unsort_cover(db: Session, user_id: int, txn: Transaction, keep: dict[int, int] | None = None) -> None:
    """Failsafe for undoing a sort: money that came in and was then moved or spent from its pot can't be
    taken back out of that pot, or the pot goes below zero while the money still sits in other pots, and
    the pots end up holding more than the accounts (counted twice once it is sorted again). `keep` is
    where the re-sort puts the money (pot id to paisa), which counts as given back."""
    effects = unsort_effects(db, user_id, txn)
    for pot_id, amt in (keep or {}).items():
        effects[pot_id] = effects.get(pot_id, 0) + amt
    takes = {pid: -d for pid, d in effects.items() if d < 0}
    if not takes:
        return
    have = balances(db, user_id).pots
    for pot_id, amount in takes.items():
        held = have.get(pot_id, 0)
        if amount > held:
            pot = db.get(Pot, pot_id)
            if pot.kind == PotKind.unallocated and not _uses_pots(db, user_id):
                continue
            name = "Not in a pot" if pot.kind == PotKind.unallocated else pot.name
            raise InvalidOperation(
                f"PKR {amount / 100:,.0f} of this went into {name}, but {name} only has "
                f"PKR {max(held, 0) / 100:,.0f} now: the rest was already moved to other pots or spent. "
                f"Changing it would count that money twice. Move PKR {(amount - max(held, 0)) / 100:,.0f} "
                f"back into {name} first, or leave this sorted as it is.")


def reassign_transaction(db: Session, user_id: int, transaction_id: int, intent: Intent,
                         pot_id: int | None = None) -> Transaction:
    txn = _owned(db, Transaction, transaction_id, user_id)
    if (txn.direction == Direction.debit and pot_id is not None and pot_id != txn.pot_id
            and intent not in NO_POT_INTENTS):
        check_pots_cover(db, user_id, {pot_id: txn.amount}, resorting=txn)  # before undoing anything (REQ-LED-17)
    keep = {pot_id: txn.amount} if (txn.direction == Direction.credit and pot_id is not None
                                    and intent not in NO_POT_INTENTS) else None
    check_unsort_cover(db, user_id, txn, keep)
    with atomic(db):  # undo and re-sort together: a failed re-sort leaves the old sort in place
        unassign_transaction(db, user_id, transaction_id)
        return assign_transaction(db, user_id, transaction_id, intent, pot_id)


# ---------------------------------------------------------------- transfers & reallocations
def transfer(db: Session, user_id: int, from_account: int, to_account: int, amount: int, *,
             operation_id: str | None = None, effective_at: datetime | None = None,
             memo: str | None = None, allow_overdraw: bool = True) -> JournalEntry:
    """Move money between own accounts: pots and total unchanged (REQ-LED-06). A typed-in transfer
    (allow_overdraw=False) can't take an account below zero; bank alerts always post."""
    if amount <= 0:
        raise InvalidOperation("Amount must be positive")
    if from_account == to_account:
        raise InvalidOperation("Choose two different accounts")
    op = operation_id or new_operation_id()
    with atomic(db):
        if (e := _existing_entry(db, user_id, op)) is not None:
            return e
        src = _owned(db, Account, from_account, user_id)
        _owned(db, Account, to_account, user_id)
        if not allow_overdraw:
            held = balances(db, user_id).accounts.get(from_account, 0)
            if amount > held:
                raise InvalidOperation(
                    f"{src.name} only has PKR {max(held, 0) / 100:,.0f} in Tally. If the bank shows more, "
                    "check its balance first (Accounts → Check balance), then move the money.")
        return _post(db, user_id, op, EntryKind.transfer, [(from_account, -amount), (to_account, amount)], [],
                     effective_at=effective_at, memo=memo)


def reallocate(db: Session, user_id: int, from_pot: int, to_pot: int, amount: int, *,
               confirm_protected: bool = False, operation_id: str | None = None) -> JournalEntry:
    """Move money between pots: no account changes (REQ-LED-07); protected pots need confirmation."""
    if amount <= 0:
        raise InvalidOperation("Amount must be positive")
    if from_pot == to_pot:
        raise InvalidOperation("Choose two different pots")
    op = operation_id or new_operation_id()
    with atomic(db):
        if (e := _existing_entry(db, user_id, op)) is not None:
            return e
        src, dst = _owned(db, Pot, from_pot, user_id), _owned(db, Pot, to_pot, user_id)
        if PotKind.pending in (src.kind, dst.kind):
            raise InvalidOperation("Pending changes only by assigning transactions")
        if dst.archived:
            raise InvalidOperation("Target pot is archived")
        have = balances(db, user_id).pots.get(src.id, 0)
        if amount > have:
            raise InvalidOperation(f"{src.name} has only {have / 100:,.2f}; move no more than it holds")
        if src.protected and not confirm_protected:
            after = have - amount
            raise ProtectedPotError(src, amount, after)
        entry = _post(db, user_id, op, EntryKind.reallocation, [], [(from_pot, -amount), (to_pot, amount)],
                      memo=f"{src.name} -> {dst.name}")
        from app.services import moves
        moves.plan_between(db, user_id, src.account_id, dst.account_id, amount)
        return entry


def pending_by_account(db: Session, user_id: int) -> dict[int, int]:
    """Per account: signed paisa of transactions still in Review. Their money sits in Pending, not in a
    pot yet, so an account's pots should hold its balance minus this (money out not sorted yet still
    belongs to the pot it will come from)."""
    rows = db.execute(select(Transaction.account_id, Transaction.direction, func.sum(Transaction.amount)).where(
        Transaction.user_id == user_id, Transaction.status == TxnStatus.pending, Transaction.parent_id.is_(None),
    ).group_by(Transaction.account_id, Transaction.direction))
    out: dict[int, int] = {}
    for account_id, direction, total in rows:
        out[account_id] = out.get(account_id, 0) + (int(total) if direction == Direction.credit else -int(total))
    return out


def set_pot_balances(db: Session, user_id: int, targets: dict[int, int], *,
                     confirm_protected: bool = False) -> JournalEntry | None:
    """Start fresh: set pots to the amounts the user says they really hold. The difference comes from or
    goes to Not in a pot in one entry, so nothing moves at the bank and the totals stay balanced. Pots
    kept in an account can't be set to more than that account has for them (balance, less money still
    in Review)."""
    with atomic(db):
        b = balances(db, user_id)
        unalloc = system_pot(db, user_id, PotKind.unallocated)
        deltas: list[tuple[int, int]] = []
        per_account: dict[int, int] = {}
        for pot_id, target in targets.items():
            pot = _owned(db, Pot, pot_id, user_id)
            if pot.kind != PotKind.user or pot.archived:
                raise InvalidOperation("Only your own active pots can be set")
            if target < 0:
                raise InvalidOperation(f"{pot.name} can't be set below zero")
            d = target - b.pots.get(pot.id, 0)
            if d == 0:
                continue
            if d < 0 and pot.protected and not confirm_protected:
                raise ProtectedPotError(pot, -d, target)
            deltas.append((pot.id, d))
            if pot.account_id is not None:
                per_account[pot.account_id] = per_account.get(pot.account_id, 0) + d
        if not deltas:
            return None
        pend = pending_by_account(db, user_id)
        for account_id, change in per_account.items():
            if change <= 0:
                continue
            acct = _owned(db, Account, account_id, user_id)
            held = sum(b.pots.get(p.id, 0) for p in db.scalars(select(Pot).where(
                Pot.user_id == user_id, Pot.kind == PotKind.user, Pot.account_id == account_id)))
            room = b.accounts.get(account_id, 0) - pend.get(account_id, 0)
            if held + change > room:
                raise InvalidOperation(
                    f"Pots in {acct.name} would hold PKR {(held + change) / 100:,.2f}, but it only has "
                    f"PKR {room / 100:,.2f} for them. Lower a pot there first.")
        total = sum(d for _, d in deltas)
        return _post(db, user_id, new_operation_id(), EntryKind.reallocation, [],
                     deltas + [(unalloc.id, -total)], memo="Pots set to match the accounts")


# ---------------------------------------------------------------- reversal
REVERSIBLE = {EntryKind.transfer, EntryKind.reallocation, EntryKind.adjustment, EntryKind.assignment}


def _reverse(db: Session, user_id: int, entry_id: int, operation_id: str) -> JournalEntry:
    entry = _owned(db, JournalEntry, entry_id, user_id)
    if entry.kind not in REVERSIBLE:
        raise InvalidOperation(f"{entry.kind.value} entries cannot be reversed")
    if db.scalar(select(JournalEntry).where(JournalEntry.reverses_id == entry.id)) is not None:
        raise InvalidOperation("Entry is already reversed")
    accs = [(p.account_id, -p.amount) for p in entry.postings if p.account_id is not None]
    pots = [(p.pot_id, -p.amount) for p in entry.postings if p.pot_id is not None]
    return _post(db, user_id, operation_id, EntryKind.reversal, accs, pots, reverses_id=entry.id,
                 transaction_id=entry.transaction_id, memo=f"Reverses entry {entry.id}")


def reverse_entry(db: Session, user_id: int, entry_id: int, operation_id: str | None = None) -> JournalEntry:
    """Reverse a transfer, reallocation or adjustment. Assignments go through unassign_transaction."""
    op = operation_id or new_operation_id()
    with atomic(db):
        if (e := _existing_entry(db, user_id, op)) is not None:
            return e
        entry = _owned(db, JournalEntry, entry_id, user_id)
        if entry.kind == EntryKind.assignment:
            raise InvalidOperation("Use unassign to reverse a transaction assignment")
        return _reverse(db, user_id, entry_id, op)


# ---------------------------------------------------------------- previews & reconciliation
@dataclass
class SpendPreview:
    pot_id: int
    pot_balance: int
    pot_balance_after: int
    available_total: int  # everything not in protected pots or Pending
    protected: bool


def preview_spend(db: Session, user_id: int, pot_id: int, amount: int) -> SpendPreview:
    """Read-only affordability check: never writes (REQ-AFF-02)."""
    if amount <= 0:
        raise InvalidOperation("Amount must be positive")
    pot = _owned(db, Pot, pot_id, user_id)
    b = balances(db, user_id)
    pots = {p.id: p for p in db.scalars(select(Pot).where(Pot.user_id == user_id))}
    available = sum(v for pid, v in b.pots.items() if not pots[pid].protected and pots[pid].kind != PotKind.pending)
    current = b.pots.get(pot.id, 0)
    if pot.kind == PotKind.unallocated and not _uses_pots(db, user_id):
        current = available = b.total_accounts   # no pots in this Tally: it is all one balance
    return SpendPreview(pot.id, current, current - amount, available, pot.protected)


def reconcile(db: Session, user_id: int, account_id: int, confirmed_balance: int, as_of: datetime | None = None,
              *, adjust: bool = False, operation_id: str | None = None) -> Reconciliation:
    """Compare a real balance with the recorded one; optionally post the difference (REQ-REC-01/02).

    Adjustments land in Unallocated so the user can then move them to the right pot.
    """
    as_of = as_of or _now()
    if as_of.tzinfo is None:
        as_of = as_of.replace(tzinfo=timezone.utc)
    with atomic(db):
        _owned(db, Account, account_id, user_id)
        recorded = balances(db, user_id, as_of).accounts.get(account_id, 0)
        rec = Reconciliation(user_id=user_id, account_id=account_id, as_of=as_of,
                             confirmed_balance=confirmed_balance, recorded_balance=recorded)
        diff = confirmed_balance - recorded
        if adjust and diff != 0:
            unalloc = system_pot(db, user_id, PotKind.unallocated)
            entry = _post(db, user_id, operation_id or new_operation_id(), EntryKind.adjustment,
                          [(account_id, diff)], [(unalloc.id, diff)], effective_at=as_of,
                          memo="Reconciliation adjustment")
            rec.adjustment_entry_id = entry.id
        db.add(rec)
        db.flush()
    return rec
