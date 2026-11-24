"""Bills that repeat, and spotting the ones the user hasn't added (REQ-PRT-07; REQ-RCP-01 to -04, SRS 4.13).

A repeating bill is an ordinary commitment with `repeat` set: marking it paid adds the next one, so
reminders, the afford check and Home keep working unchanged.

Spotting looks at the last six months of money out. A payee paid in at least three different months
(or two months in a row with nearly the same amount), about a month apart, for amounts within 15% of
each other, looks like a monthly bill. Tally only offers it; the user adds it or says it isn't a bill.
"""
import calendar
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Commitment, Counterparty, CounterpartyAlias, Direction, Intent, Transaction, TxnStatus, User
from app.services.counterparties import norm_name
from app.services import ledger
from app.services.budget import today
from app.services.reports import PKT

REPEATS = ("month", "year")
LOOKBACK_DAYS = 190
SPREAD = 0.15


def add_months(d: date, n: int, day: int | None = None) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    return date(y, m, min(day or d.day, calendar.monthrange(y, m)[1]))


def next_due(c: Commitment) -> date:
    return add_months(c.due_date, 12 if c.repeat == "year" else 1)


def paid(db: Session, c: Commitment) -> Commitment | None:
    """Called when a bill is marked paid: a repeating bill gets its next one (once)."""
    if c.repeat not in REPEATS:
        return None
    nxt = next_due(c)
    exists = db.scalar(select(Commitment).where(Commitment.user_id == c.user_id, Commitment.name == c.name,
                                                Commitment.due_date == nxt))
    if exists is not None:
        return exists
    n = Commitment(user_id=c.user_id, name=c.name, amount=c.amount, due_date=nxt, pot_id=c.pot_id, repeat=c.repeat)
    db.add(n)
    db.flush()
    return n


@dataclass
class Spotted:
    key: str             # "c<counterparty id>" or "n<payee name, normalised>" (typed-in payments have no counterparty)
    name: str
    amount: int          # the latest payment, paisa
    months: int          # how many months it was paid in
    last_paid: date
    next_due: date
    pot_id: int | None


def _local(t: Transaction) -> date:
    at = t.occurred_at
    from datetime import timezone
    return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone(PKT).date()


def spot(db: Session, user_id: int) -> list[Spotted]:
    since = today() - timedelta(days=LOOKBACK_DAYS)
    from app.services.reports import _utc
    rows = db.scalars(select(Transaction).where(
        Transaction.user_id == user_id, Transaction.direction == Direction.debit,
        Transaction.occurred_at >= _utc(since), Transaction.parent_id.is_(None),
        Transaction.status != TxnStatus.discarded,
    ))
    aliases = {a.normalized: a.counterparty_id for a in db.scalars(
        select(CounterpartyAlias).join(Counterparty).where(Counterparty.user_id == user_id))}
    by: dict[str, list[Transaction]] = defaultdict(list)
    names: dict[str, str] = {}
    for t in rows:
        if not (t.status == TxnStatus.pending or t.intent in (Intent.purchase, Intent.other)):
            continue
        cid = t.counterparty_id or aliases.get(norm_name(t.counterparty or ""))
        key = f"c{cid}" if cid else (f"n{norm_name(t.counterparty)}" if (t.counterparty or "").strip() else None)
        if key:
            by[key].append(t)
            names.setdefault(key, (t.counterparty or "").strip())
    open_names = {norm_name(c.name) for c in db.scalars(select(Commitment).where(
        Commitment.user_id == user_id, Commitment.done.is_(False)))}
    out = []
    for key, ts in by.items():
        cp = db.get(Counterparty, int(key[1:])) if key[0] == "c" else None
        if cp is not None and (cp.not_bill or cp.is_self or cp.user_id != user_id):
            continue
        name = cp.display_name if cp is not None else names[key]
        if norm_name(name) in open_names:
            continue
        per_month: dict[tuple[int, int], Transaction] = {}
        for t in sorted(ts, key=_local):
            d = _local(t)
            per_month[(d.year, d.month)] = t        # the latest payment of each month
        if len(per_month) < 2:
            continue
        pays = sorted(per_month.values(), key=_local)
        amounts = [t.amount for t in pays]
        if max(amounts) > min(amounts) * (1 + SPREAD):
            continue
        days = [_local(t) for t in pays]
        gaps = [(b - a).days for a, b in zip(days, days[1:])]
        if not all(24 <= g <= 38 for g in gaps):
            continue
        if len(pays) == 2 and max(amounts) > min(amounts) * 1.02:
            continue      # two months only: the amount must be the same, or it's probably chance
        last = pays[-1]
        nd = add_months(days[-1], 1)
        while nd < today():
            nd = add_months(nd, 1)
        out.append(Spotted(key, name, last.amount, len(pays), days[-1], nd, last.pot_id))
    return sorted(out, key=lambda s: s.next_due)


def dismiss(db: Session, user_id: int, key: str) -> None:
    """Not a bill. A typed-in payee gets a counterparty so the answer is remembered."""
    from app.parsers.base import CounterpartyInfo
    from app.services import counterparties
    with ledger.atomic(db):
        if key[:1] == "c" and key[1:].isdigit():
            cp = ledger._owned(db, Counterparty, int(key[1:]), user_id)
        elif key[:1] == "n" and key[1:].strip():
            match = [x for x in spot(db, user_id) if x.key == key]
            if not match:
                raise ledger.NotFound("Nothing like that to dismiss")
            cp = counterparties.resolve(db, db.get(User, user_id), CounterpartyInfo(name=match[0].name))
        else:
            raise ledger.NotFound("Nothing like that to dismiss")
        cp.not_bill = True
