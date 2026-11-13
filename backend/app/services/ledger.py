"""Ledger service: the only code allowed to change balances.

Every public function that writes runs inside `atomic()` so it either fully
commits or leaves nothing behind (REQ-LED-09).
"""
import hashlib
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Account, AccountKind, Actor, Counterparty, CounterpartyAlias, Direction, EntryKind, Intent, JournalEntry, Posting, Pot, PotKind,
    Reconciliation, ReviewItem, Transaction, TxnStatus, User, Forwarding, Rule, Commitment, SpendingLimit,
)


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


class InvariantViolation(LedgerError):
    code = "invariant_violation"


# ---------------------------------------------------------------- helpers
@contextmanager
def atomic(db: Session) -> Iterator[None]:
    try:
        yield
        db.commit()
    except Exception:
        db.rollback()
        raise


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
                related_txn_id=None, counterparty_id=None)
        )
        db.execute(Transaction.__table__.update().where(Transaction.user_id == user_id).values(rule_id=None))
        db.execute(delete(Rule).where(Rule.user_id == user_id))
        db.execute(delete(Transaction).where(Transaction.user_id == user_id))
        cp_ids = select(Counterparty.id).where(Counterparty.user_id == user_id)
        db.execute(delete(CounterpartyAlias).where(CounterpartyAlias.counterparty_id.in_(cp_ids)))
        db.execute(delete(Counterparty).where(Counterparty.user_id == user_id))
        db.execute(delete(ReviewItem).where(ReviewItem.user_id == user_id))
        db.execute(delete(Forwarding).where(Forwarding.user_id == user_id))
        db.execute(delete(Commitment).where(Commitment.user_id == user_id))
        db.execute(delete(SpendingLimit).where(SpendingLimit.user_id == user_id))
        db.execute(delete(Account).where(Account.user_id == user_id))
        db.execute(delete(Pot).where(Pot.user_id == user_id))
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


def create_pot(db: Session, user_id: int, name: str, protected: bool = False) -> Pot:
    with atomic(db):
        pot = Pot(user_id=user_id, name=name.strip(), kind=PotKind.user, protected=protected)
        db.add(pot)
        try:
            db.flush()
        except IntegrityError as exc:
            raise InvalidOperation(f"A pot named '{name}' already exists") from exc
    return pot


def update_pot(db: Session, user_id: int, pot_id: int, *, name: str | None = None,
               protected: bool | None = None, archived: bool | None = None) -> Pot:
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


def _signed(txn: Transaction) -> int:
    return txn.amount if txn.direction == Direction.credit else -txn.amount


# These intents leave the money in Pending, where the two legs cancel out.
NO_POT_INTENTS = {Intent.own_transfer, Intent.reversal}


def assign_transaction(
    db: Session, user_id: int, transaction_id: int, intent: Intent, pot_id: int | None = None, *,
    actor: Actor = Actor.user, operation_id: str | None = None,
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
        if intent in NO_POT_INTENTS:
            if pot_id is not None:
                raise InvalidOperation(f"{intent.value} is not assigned to a pot")
            txn.intent, txn.status, txn.pot_id, txn.assignment_entry_id = intent, TxnStatus.assigned, None, None
            return txn
        if pot_id is None:
            raise InvalidOperation("A pot is required for this intent")
        pot = _owned(db, Pot, pot_id, user_id)
        if pot.kind == PotKind.pending or pot.archived:
            raise InvalidOperation("Choose an active pot other than Pending")
        pending = system_pot(db, user_id, PotKind.pending)
        s = _signed(txn)
        entry = _post(
            db, user_id, op, EntryKind.assignment, [], [(pending.id, -s), (pot.id, s)],
            actor=actor, transaction_id=txn.id, memo=f"{intent.value} -> {pot.name}",
        )
        txn.intent, txn.pot_id, txn.status, txn.assignment_entry_id = intent, pot.id, TxnStatus.assigned, entry.id
    return txn


def unassign_transaction(db: Session, user_id: int, transaction_id: int, operation_id: str | None = None) -> Transaction:
    """Undo an assignment with a reversing entry; the transaction returns to Pending (REQ-REV-04)."""
    with atomic(db):
        txn = _owned(db, Transaction, transaction_id, user_id)
        if txn.status != TxnStatus.assigned:
            raise InvalidOperation("Transaction is not assigned")
        if txn.assignment_entry_id is not None:
            _reverse(db, user_id, txn.assignment_entry_id, operation_id or new_operation_id())
        txn.intent, txn.pot_id, txn.status, txn.assignment_entry_id = None, None, TxnStatus.pending, None
        txn.rule_id = None  # a user correction means no rule is responsible any more
    return txn


def reassign_transaction(db: Session, user_id: int, transaction_id: int, intent: Intent,
                         pot_id: int | None = None) -> Transaction:
    unassign_transaction(db, user_id, transaction_id)
    return assign_transaction(db, user_id, transaction_id, intent, pot_id)


# ---------------------------------------------------------------- transfers & reallocations
def transfer(db: Session, user_id: int, from_account: int, to_account: int, amount: int, *,
             operation_id: str | None = None, effective_at: datetime | None = None,
             memo: str | None = None) -> JournalEntry:
    """Move money between own accounts: pots and total unchanged (REQ-LED-06)."""
    if amount <= 0:
        raise InvalidOperation("Amount must be positive")
    if from_account == to_account:
        raise InvalidOperation("Choose two different accounts")
    op = operation_id or new_operation_id()
    with atomic(db):
        if (e := _existing_entry(db, user_id, op)) is not None:
            return e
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
        if src.protected and not confirm_protected:
            after = balances(db, user_id).pots.get(src.id, 0) - amount
            raise ProtectedPotError(src, amount, after)
        return _post(db, user_id, op, EntryKind.reallocation, [], [(from_pot, -amount), (to_pot, amount)],
                     memo=f"{src.name} -> {dst.name}")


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
