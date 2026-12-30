"""Spending reviews (SRS 4.20, REQ-REP-01..06): where money went in a day, week or month.

What counts:
- Spent: money out sorted as a purchase or other, plus money out not sorted yet (it was still spent).
  Parts of a split payment count separately; the payment they came from does not count twice.
- Came in: money in sorted as income, plus money in not sorted yet.
- Left out of both: transfers between the user's own accounts, reversed payments, and loans, which are
  shown on their own line (lent, paid back to you, borrowed, you paid back).
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import Direction, Intent, Label, Pot, Transaction, TxnStatus

PKT = ZoneInfo("Asia/Karachi")
SPEND = (Intent.purchase, Intent.other)
PERIODS = ("day", "week", "month")


def today() -> date:
    return datetime.now(PKT).date()


def bounds(period: str, on: date) -> tuple[date, date]:
    """First day and the day after the last day of the period holding `on` (weeks run Monday to Sunday)."""
    if period == "day":
        return on, on + timedelta(days=1)
    if period == "week":
        start = on - timedelta(days=on.weekday())
        return start, start + timedelta(days=7)
    if period == "month":
        start = on.replace(day=1)
        return start, (start + timedelta(days=32)).replace(day=1)
    raise ValueError("period must be day, week or month")


def title(period: str, start: date, end: date) -> str:
    t = today()
    if period == "day":
        return "Today" if start == t else "Yesterday" if start == t - timedelta(days=1) else start.strftime("%a %d %b")
    if period == "week":
        if start <= t < end:
            return "This week"
        if start <= t - timedelta(days=7) < end:
            return "Last week"
        last = end - timedelta(days=1)
        return f"{start.strftime('%d %b')} – {last.strftime('%d %b')}"
    return start.strftime("%B %Y") if start.year != t.year else start.strftime("%B")


def _utc(d: date) -> datetime:
    return datetime.combine(d, time(0), PKT).astimezone(timezone.utc)


@dataclass
class Report:
    period: str
    start: date
    end: date            # exclusive
    title: str
    spent: int = 0
    money_in: int = 0
    unsorted: int = 0    # part of `spent` not sorted into a pot yet
    fees: int = 0
    count: int = 0
    by_label: list[dict] = field(default_factory=list)
    by_pot: list[dict] = field(default_factory=list)
    top_payees: list[dict] = field(default_factory=list)
    days: list[dict] = field(default_factory=list)
    biggest: dict | None = None
    loans: dict = field(default_factory=dict)
    previous: dict = field(default_factory=dict)

    @property
    def net(self) -> int:
        return self.money_in - self.spent


def _rows(db: Session, user_id: int, start: date, end: date) -> list[Transaction]:
    return list(db.scalars(select(Transaction).where(
        Transaction.user_id == user_id, Transaction.occurred_at >= _utc(start), Transaction.occurred_at < _utc(end),
        or_(Transaction.intent.is_not(None), Transaction.status == TxnStatus.pending),  # not a split parent
    )))


def _is_spend(t: Transaction) -> bool:
    return t.direction == Direction.debit and (t.status == TxnStatus.pending or t.intent in SPEND)


def _is_in(t: Transaction) -> bool:
    return t.direction == Direction.credit and (t.status == TxnStatus.pending or t.intent == Intent.income)


def totals(db: Session, user_id: int, start: date, end: date, label_id: int | None = None,
           pot_id: int | None = None) -> tuple[int, int]:
    """(spent, came in) between two dates, optionally for one label or pot."""
    spent = came = 0
    for t in _rows(db, user_id, start, end):
        if label_id is not None and t.label_id != label_id or pot_id is not None and t.pot_id != pot_id:
            continue
        if _is_spend(t):
            spent += t.amount
        elif _is_in(t):
            came += t.amount
    return spent, came


def build(db: Session, user_id: int, period: str, on: date | None = None) -> Report:
    start, end = bounds(period, on or today())
    r = Report(period, start, end, title(period, start, end))
    labels = {x.id: x for x in db.scalars(select(Label).where(Label.user_id == user_id))}
    pots = {x.id: x for x in db.scalars(select(Pot).where(Pot.user_id == user_id))}
    by_label: dict[int | None, list[int]] = defaultdict(lambda: [0, 0])
    by_pot: dict[int | None, int] = defaultdict(int)
    by_who: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    per_day: dict[date, int] = defaultdict(int)
    loans = defaultdict(int)
    whole: dict[int, int] = defaultdict(int)      # a payment several pots or parts paid for is one payment
    counted: set[tuple[int, int | None]] = set()
    for t in _rows(db, user_id, start, end):
        if _is_spend(t):
            r.spent += t.amount
            key = t.parent_id or t.id
            first = key not in whole
            whole[key] += t.amount
            r.count += first
            r.fees += t.fee or 0
            if t.status == TxnStatus.pending:
                r.unsorted += t.amount
            by_label[t.label_id][0] += t.amount
            by_label[t.label_id][1] += (key, t.label_id) not in counted
            counted.add((key, t.label_id))
            by_pot[t.pot_id if t.status != TxnStatus.pending else None] += t.amount
            who = (t.counterparty or "").strip() or "Cash or unknown"
            by_who[who][0] += t.amount
            by_who[who][1] += first
            per_day[t.occurred_at.astimezone(PKT).date()] += t.amount
            if r.biggest is None or whole[key] > r.biggest["amount"]:
                r.biggest = {"amount": whole[key], "payee": t.counterparty, "on": t.occurred_at.astimezone(PKT).date(),
                             "transaction_id": key}
        elif _is_in(t):
            r.money_in += t.amount
        elif t.intent == Intent.loan_given:
            loans["lent" if t.direction == Direction.debit else "borrowed"] += t.amount
        elif t.intent == Intent.loan_repayment:
            loans["paid_back_to_you" if t.direction == Direction.credit else "you_paid_back"] += t.amount
    for lid, (amount, n) in sorted(by_label.items(), key=lambda kv: -kv[1][0]):
        lab = labels.get(lid)
        r.by_label.append({"label_id": lid, "name": lab.name if lab else "No label", "color": lab.color if lab else "#C9CCC7",
                           "amount": amount, "count": n})
    for pid, amount in sorted(by_pot.items(), key=lambda kv: -kv[1]):
        r.by_pot.append({"pot_id": pid, "name": pots[pid].name if pid in pots else "Not sorted yet", "amount": amount})
    r.top_payees = [{"name": k, "amount": v[0], "count": v[1]} for k, v in sorted(by_who.items(), key=lambda kv: -kv[1][0])[:5]]
    if period != "day":
        d = start
        while d < end and d <= today():
            r.days.append({"date": d, "spent": per_day.get(d, 0)})
            d += timedelta(days=1)
    r.loans = dict(loans)
    # The same stretch of time before, to compare with. A month compares with the whole previous month.
    p_start, p_end = bounds(period, start - timedelta(days=1))
    p_spent, p_in = totals(db, user_id, p_start, p_end)
    prev_by_label: dict[int | None, int] = defaultdict(int)
    for t in _rows(db, user_id, p_start, p_end):
        if _is_spend(t):
            prev_by_label[t.label_id] += t.amount
    for row in r.by_label:
        row["previous"] = prev_by_label.get(row["label_id"], 0)
    r.previous = {"title": title(period, p_start, p_end), "start": p_start, "spent": p_spent, "money_in": p_in}
    return r


def spent_by_pot(db: Session, user_id: int, on: date | None = None) -> dict[int, int]:
    """Per pot: what was spent from it in the month holding `on`, counted as `build` counts it (sorted
    purchases and other money out, split parts on their own). One summing query, so the Pots page does
    not need to download the month's transactions to add them up."""
    from sqlalchemy import func
    start, end = bounds("month", on or today())
    q = select(Transaction.pot_id, func.sum(Transaction.amount)).where(
        Transaction.user_id == user_id, Transaction.occurred_at >= _utc(start), Transaction.occurred_at < _utc(end),
        Transaction.status == TxnStatus.assigned, Transaction.direction == Direction.debit,
        Transaction.intent.in_(SPEND), Transaction.pot_id.is_not(None),
    ).group_by(Transaction.pot_id)
    return {pid: int(total) for pid, total in db.execute(q)}


def month_bounds(ym: str) -> tuple[date, date]:
    y, m = (int(x) for x in ym.split("-"))
    start = date(y, m, 1)
    return start, (start + timedelta(days=32)).replace(day=1)


def free_to_spend(db: Session, user_id: int) -> int:
    """The same figure as Home's "Free to spend": everything in pots, minus protected pots, Pending and
    spending not sorted yet."""
    from app.models import PotKind
    from app.services import ledger
    b = ledger.balances(db, user_id)
    pots = {p.id: p for p in db.scalars(select(Pot).where(Pot.user_id == user_id))}
    return sum(v for pid, v in b.pots.items() if pid in pots and not pots[pid].protected and pots[pid].kind != PotKind.pending) \
        - ledger.unsorted_spending(db, user_id)


def money(paisa: int) -> str:
    return f"PKR {paisa / 100:,.0f}" if paisa % 100 == 0 else f"PKR {paisa / 100:,.2f}"


def headline(r: Report, free: int | None = None) -> tuple[str, str]:
    """Title and one line for a spending-review notification (REQ-REP-05)."""
    who = {"day": "Today", "week": "This week", "month": r.start.strftime("%B")}[r.period]
    head = f"{who}: spent {money(r.spent)}" if r.spent else f"{who}: nothing spent"
    if r.money_in:
        head += f", {money(r.money_in)} came in"
    parts = [f"{x['name']} {money(x['amount'])}" for x in r.by_label[:3] if x["amount"]]
    line = " · ".join(parts)
    p = r.previous.get("spent") or 0
    if r.period != "day" and p and r.spent:
        change = round((r.spent - p) / p * 100)
        if abs(change) >= 5:
            line += f"{'. ' if line else ''}{abs(change)}% {'more' if change > 0 else 'less'} than {r.previous['title'].lower()}"
    if free is not None:
        line += f"{'. ' if line else ''}{money(free)} free to spend."
    elif line:
        line += "."
    return head, line
