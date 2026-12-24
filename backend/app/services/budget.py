"""Commitments and spending limits (SRS 4.8, REQ-PRT-03..05) and their part in the affordability
preview (REQ-AFF-01). Limits warn at 80% and 100%; they never block, because payments happen
outside Tally (SCP X2).

"Spending" = money out that is a real purchase: pending (not yet sorted) debits and debits sorted as
purchase or other. Own transfers, reversals and loans are not spending. Days and months follow
Pakistan time.
"""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import (
    Commitment, Direction, Intent, Label, LimitPeriod, Pot, PotKind, SpendingLimit, Transaction, TxnStatus,
)
from app.services import features, ledger
from app.services.ledger import InvalidOperation, NotFound

PKT = ZoneInfo("Asia/Karachi")
WARN_AT, OVER_AT = 0.8, 1.0
SPEND_INTENTS = (Intent.purchase, Intent.other)


def today() -> date:
    return datetime.now(PKT).date()


def next_income(user, on: date | None = None) -> date | None:
    """When money next arrives (REQ-AFF-05, -06): the date the user gave, while it is still ahead,
    else the next payday of the month (a day the month lacks means its last day)."""
    on = on or today()
    if user.next_income_on is not None and user.next_income_on > on:
        return user.next_income_on
    if not user.income_day:
        return None
    import calendar

    def at(y, m):
        return date(y, m, min(user.income_day, calendar.monthrange(y, m)[1]))
    d = at(on.year, on.month)
    if d <= on:
        d = at(on.year + on.month // 12, on.month % 12 + 1)
    return d


def period_start(period: LimitPeriod, on: date) -> datetime:
    if period == LimitPeriod.day:
        start = on
    elif period == LimitPeriod.week:
        start = on - timedelta(days=on.weekday())   # Monday
    else:
        start = on.replace(day=1)
    return datetime.combine(start, time(0), PKT).astimezone(timezone.utc)


def spent(db: Session, user_id: int, period: LimitPeriod, pot_id: int | None, on: date | None = None,
          label_id: int | None = None) -> int:
    on = on or today()
    q = select(func.coalesce(func.sum(Transaction.amount), 0)).where(
        Transaction.user_id == user_id, Transaction.direction == Direction.debit,
        Transaction.occurred_at >= period_start(period, on),
    )
    if label_id is not None:   # REQ-PRT-06: what was spent on one label, sorted or not
        q = q.where(Transaction.label_id == label_id,
                    or_(Transaction.status == TxnStatus.pending, Transaction.intent.in_(SPEND_INTENTS)))
    elif pot_id is None:
        q = q.where(or_(Transaction.status == TxnStatus.pending, Transaction.intent.in_(SPEND_INTENTS)))
    else:
        q = q.where(Transaction.pot_id == pot_id, Transaction.intent.in_(SPEND_INTENTS))
    return int(db.scalar(q) or 0)


@dataclass
class LimitStatus:
    id: int
    pot_id: int | None
    period: LimitPeriod
    limit: int
    spent: int
    label_id: int | None = None

    @property
    def ratio(self) -> float:
        return self.spent / self.limit if self.limit else 0.0

    @property
    def level(self) -> str:
        return "over" if self.ratio >= OVER_AT else "warn" if self.ratio >= WARN_AT else "ok"


def limit_statuses(db: Session, user_id: int, extra: int = 0, extra_pot: int | None = None,
                   extra_label: int | None = None) -> list[LimitStatus]:
    """Every limit with this period's spending. `extra` adds a hypothetical purchase from `extra_pot`
    (with label `extra_label`, when known)."""
    out = []
    for lim in db.scalars(select(SpendingLimit).where(SpendingLimit.user_id == user_id).order_by(SpendingLimit.id)):
        s = spent(db, user_id, lim.period, lim.pot_id, label_id=lim.label_id)
        if extra and (lim.label_id == extra_label if lim.label_id is not None
                      else lim.pot_id is None or lim.pot_id == extra_pot):
            s += extra
        out.append(LimitStatus(lim.id, lim.pot_id, lim.period, lim.amount, s, lim.label_id))
    return out


def shown_limits(db: Session, user_id: int) -> list[LimitStatus]:
    """The limits this person can see and be warned about: none on a pot while their Tally has no pots."""
    pots = features.POTS in features.of_id(db, user_id)
    return [x for x in limit_statuses(db, user_id) if pots or x.pot_id is None]


def _check_pot(db: Session, user_id: int, pot_id: int | None) -> None:
    if pot_id is None:
        return
    pot = db.get(Pot, pot_id)
    if pot is None or pot.user_id != user_id:
        raise NotFound("Pot not found")
    if pot.kind == PotKind.pending:
        raise InvalidOperation("Choose a pot other than Pending")


def set_limit(db: Session, user_id: int, period: LimitPeriod, amount: int, pot_id: int | None,
              label_id: int | None = None) -> SpendingLimit:
    if amount <= 0:
        raise InvalidOperation("Limit must be more than zero")
    if pot_id is not None and label_id is not None:
        raise InvalidOperation("A limit is for a pot or for a label, not both")
    _check_pot(db, user_id, pot_id)
    if label_id is not None:
        lab = db.get(Label, label_id)
        if lab is None or lab.user_id != user_id:
            raise NotFound("Label not found")
    with ledger.atomic(db):
        lim = db.scalar(select(SpendingLimit).where(
            SpendingLimit.user_id == user_id, SpendingLimit.period == period,
            SpendingLimit.pot_id.is_(None) if pot_id is None else SpendingLimit.pot_id == pot_id,
            SpendingLimit.label_id.is_(None) if label_id is None else SpendingLimit.label_id == label_id))
        if lim is None:
            lim = SpendingLimit(user_id=user_id, pot_id=pot_id, label_id=label_id, period=period, amount=amount)
            db.add(lim)
        else:
            lim.amount = amount
    return lim


def delete_limit(db: Session, user_id: int, limit_id: int) -> None:
    lim = db.get(SpendingLimit, limit_id)
    if lim is None or lim.user_id != user_id:
        raise NotFound("Limit not found")
    with ledger.atomic(db):
        db.delete(lim)


def add_commitment(db: Session, user_id: int, name: str, amount: int, due: date, pot_id: int | None) -> Commitment:
    if amount <= 0:
        raise InvalidOperation("Amount must be more than zero")
    _check_pot(db, user_id, pot_id)
    with ledger.atomic(db):
        c = Commitment(user_id=user_id, name=name.strip(), amount=amount, due_date=due, pot_id=pot_id)
        db.add(c)
    return c


def owned_commitment(db: Session, user_id: int, cid: int) -> Commitment:
    c = db.get(Commitment, cid)
    if c is None or c.user_id != user_id:
        raise NotFound("Commitment not found")
    return c


def upcoming(db: Session, user_id: int, days: int = 30, pot_id: int | None = None) -> list[Commitment]:
    """Open commitments due within `days` (overdue ones included, so they aren't forgotten)."""
    q = select(Commitment).where(Commitment.user_id == user_id, Commitment.done.is_(False),
                                 Commitment.due_date <= today() + timedelta(days=days))
    if pot_id is not None:
        q = q.where(Commitment.pot_id == pot_id)
    return list(db.scalars(q.order_by(Commitment.due_date)))
