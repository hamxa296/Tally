"""Counterparties: people and merchants you pay or get paid by.

Once someone is identified (by bank + last digits, or by name), later transactions
attach to the same record, so labels such as "friend" or "this is me" persist.
"""
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Account, Counterparty, CounterpartyAlias, CounterpartyKind, Transaction, User
from app.parsers import CounterpartyInfo
from app.services import ledger

_BANK_WORDS = r"\b(bank|limited|ltd|mfb|microfinance|mobilink|pakistan)\b"


def norm_name(name: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", name.lower()).split())


def norm_institution(name: str | None) -> str | None:
    if not name:
        return None
    n = re.sub(_BANK_WORDS, " ", name.lower())
    n = " ".join(re.sub(r"[^a-z0-9 ]", " ", n).split())
    return n.split(" ")[0] if n else None  # "jazzcash - mobilink microfinance bank" -> "jazzcash"


def name_matches_user(name: str, full_name: str | None) -> bool:
    """'Test User', 'TEST USER', 'T.USER' all match full name 'Test User'."""
    if not full_name:
        return False
    a, b = norm_name(name), norm_name(full_name)
    if not a or not b:
        return False
    if a == b:
        return True
    parts, given = a.split(), b.split()
    # initial + surname, e.g. "t user" vs "test user"
    return len(parts) == 2 and len(parts[0]) == 1 and parts[1] == given[-1] and given[0].startswith(parts[0])


def _own_digits(db: Session, user_id: int) -> set[tuple[str | None, str]]:
    rows = db.scalars(select(Account).where(Account.user_id == user_id, Account.identifier.is_not(None)))
    return {(norm_institution(a.institution), a.identifier[-4:]) for a in rows}


def resolve(db: Session, user: User, info: CounterpartyInfo) -> Counterparty:
    """Find or create the counterparty for an alert. Caller commits."""
    inst = norm_institution(info.institution)
    q = select(Counterparty).where(Counterparty.user_id == user.id)
    cp = None
    acct_key = f"acct:{inst}:{info.last_digits}" if info.last_digits else None
    if acct_key:
        cp = db.scalar(q.join(CounterpartyAlias).where(CounterpartyAlias.normalized == acct_key))
    if cp is None:
        alias = norm_name(info.name)
        cands = list(db.scalars(q.join(CounterpartyAlias).where(CounterpartyAlias.normalized == alias)))
        # a name match only counts if it doesn't contradict known account digits
        cands = [c for c in cands if not (acct_key and any(a.normalized.startswith("acct:") for a in c.aliases))]
        cp = cands[0] if len(cands) == 1 else None
    if cp is None:
        is_self = name_matches_user(info.name, user.full_name) or (
            info.last_digits is not None and (inst, info.last_digits) in _own_digits(db, user.id))
        cp = Counterparty(user_id=user.id, display_name=info.name, kind=info.kind, institution=inst,
                          account_last_digits=info.last_digits, is_self=is_self)
        db.add(cp)
        db.flush()
    elif info.last_digits and not cp.account_last_digits:
        cp.account_last_digits, cp.institution = info.last_digits, cp.institution or inst
    _add_alias(db, cp, info.name)
    if acct_key:
        _add_alias(db, cp, acct_key, raw=True)
    return cp


def _add_alias(db: Session, cp: Counterparty, name: str, raw: bool = False) -> None:
    n = name if raw else norm_name(name)
    if n and not db.scalar(select(CounterpartyAlias).where(CounterpartyAlias.counterparty_id == cp.id,
                                                           CounterpartyAlias.normalized == n)):
        db.add(CounterpartyAlias(counterparty_id=cp.id, normalized=n))
        db.flush()


def update(db: Session, user_id: int, cp_id: int, *, display_name: str | None = None, is_self: bool | None = None,
           kind: CounterpartyKind | None = None, notes: str | None = None) -> Counterparty:
    with ledger.atomic(db):
        cp = ledger._owned(db, Counterparty, cp_id, user_id)
        if display_name is not None:
            cp.display_name = display_name.strip()
            _add_alias(db, cp, display_name)
        if is_self is not None:
            cp.is_self = is_self
        if kind is not None:
            cp.kind = kind
        if notes is not None:
            cp.notes = notes.strip() or None
    return cp


def merge(db: Session, user_id: int, keep_id: int, merge_id: int) -> Counterparty:
    """Merge two records for the same person (e.g. 'Bilal Ahmed' and 'Bilal Ahmed Khan')."""
    if keep_id == merge_id:
        raise ledger.InvalidOperation("Choose two different counterparties")
    with ledger.atomic(db):
        keep = ledger._owned(db, Counterparty, keep_id, user_id)
        other = ledger._owned(db, Counterparty, merge_id, user_id)
        for txn in db.scalars(select(Transaction).where(Transaction.counterparty_id == other.id)):
            txn.counterparty_id = keep.id
        for a in list(other.aliases):  # names and account keys, so both accounts map to one person
            _add_alias(db, keep, a.normalized, raw=True)
        keep.is_self = keep.is_self or other.is_self
        keep.account_last_digits = keep.account_last_digits or other.account_last_digits
        db.delete(other)
    return keep
