"""Spending exports as CSV (SRS 4.20, REQ-REP-07).

Four files, all for a date range the user picks:
  transactions.csv  one row per payment (split payments as their parts)
  by_label.csv      spent per month and label
  by_pot.csv        spent per month and pot
  by_month.csv      spent, came in, saved and fees per month
"all" bundles the four in one zip.

Amounts are plain PKR with two decimals and no thousands separators, so spreadsheets read them as
numbers. Text that starts like a formula is prefixed with ' (CSV injection, OWASP).
"""
import csv
import io
import zipfile
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Account, Direction, Intent, Label, Pot, Transaction, TxnStatus
from app.money import to_pkr as _pkr
from app.services.reports import PKT, _is_in, _is_spend, _rows

KINDS = ("transactions", "by_label", "by_pot", "by_month", "all")
MAX_DAYS = 3700  # about ten years

_KIND_NAMES = {
    Intent.purchase: "spending", Intent.other: "spending", Intent.income: "income",
    Intent.own_transfer: "own transfer", Intent.reversal: "reversed",
    Intent.loan_given: "loan given", Intent.loan_repayment: "loan repaid",
}


def to_pkr(paisa: int) -> Decimal:
    return Decimal(_pkr(paisa))   # a number, so it is never escaped as text


def _safe(v) -> str:
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def _csv(header: list[str], rows: list[list]) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(header)
    for r in rows:
        w.writerow([v if isinstance(v, (int, Decimal)) else _safe(v) for v in r])
    return out.getvalue()


def _names(db: Session, model, user_id: int) -> dict[int, str]:
    return {x.id: x.name for x in db.scalars(select(model).where(model.user_id == user_id))}


def _kind(t: Transaction) -> str:
    return "unsorted" if t.status == TxnStatus.pending else _KIND_NAMES.get(t.intent, "other")


def _counts_as(t: Transaction) -> str:
    return "spent" if _is_spend(t) else "came in" if _is_in(t) else "not counted"


def _local(at: datetime) -> datetime:
    # SQLite (local dev, tests) hands back naive UTC times
    return (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone(PKT)


def _sorted_rows(db, user_id, start, end):
    return sorted(_rows(db, user_id, start, end), key=lambda t: (t.occurred_at, t.id))


def transactions(db: Session, user_id: int, start: date, end: date) -> str:
    accounts, pots, labels = (_names(db, m, user_id) for m in (Account, Pot, Label))
    rows = []
    for t in _sorted_rows(db, user_id, start, end):
        at = _local(t.occurred_at)
        out = t.direction == Direction.debit
        rows.append([
            at.strftime("%Y-%m-%d"), at.strftime("%H:%M"), "out" if out else "in",
            to_pkr(t.amount), to_pkr(-t.amount if out else t.amount), to_pkr(t.fee or 0),
            accounts.get(t.account_id, ""), t.counterparty or "", labels.get(t.label_id, ""),
            pots.get(t.pot_id, ""), _kind(t), _counts_as(t), t.external_ref or "", t.source, t.id,
        ])
    return _csv(["date", "time", "direction", "amount_pkr", "signed_amount_pkr", "fee_pkr", "account",
                 "payee_or_payer", "label", "pot", "kind", "counts_as", "reference", "source", "id"], rows)


def _month(t: Transaction) -> str:
    return _local(t.occurred_at).strftime("%Y-%m")


def _grouped(db, user_id, start, end, key, names, empty) -> str:
    sums: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    for t in _sorted_rows(db, user_id, start, end):
        if _is_spend(t):
            k = (_month(t), names.get(key(t), empty))
            sums[k][0] += t.amount
            sums[k][1] += 1
    rows = [[m, n, to_pkr(a), c] for (m, n), (a, c) in sorted(sums.items(), key=lambda x: (x[0][0], -x[1][0]))]
    return rows


def by_label(db: Session, user_id: int, start: date, end: date) -> str:
    rows = _grouped(db, user_id, start, end, lambda t: t.label_id, _names(db, Label, user_id), "No label")
    return _csv(["month", "label", "spent_pkr", "payments"], rows)


def by_pot(db: Session, user_id: int, start: date, end: date) -> str:
    rows = _grouped(db, user_id, start, end, lambda t: t.pot_id, _names(db, Pot, user_id), "Not sorted yet")
    return _csv(["month", "pot", "spent_pkr", "payments"], rows)


def by_month(db: Session, user_id: int, start: date, end: date) -> str:
    m: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0, 0])  # spent, in, fees, payments, unsorted
    for t in _sorted_rows(db, user_id, start, end):
        row = m[_month(t)]
        if _is_spend(t):
            row[0] += t.amount
            row[3] += 1
            row[2] += t.fee or 0
            if t.status == TxnStatus.pending:
                row[4] += t.amount
        elif _is_in(t):
            row[1] += t.amount
    rows = [[k, to_pkr(s), to_pkr(i), to_pkr(i - s), to_pkr(f), n, to_pkr(u)] for k, (s, i, f, n, u) in sorted(m.items())]
    return _csv(["month", "spent_pkr", "came_in_pkr", "saved_pkr", "fees_pkr", "payments", "not_sorted_pkr"], rows)


BUILDERS = {"transactions": transactions, "by_label": by_label, "by_pot": by_pot, "by_month": by_month}


def filename(kind: str, start: date, last: date) -> str:
    span = start.isoformat() if start == last else f"{start.isoformat()}_to_{last.isoformat()}"
    return f"tally-{kind.replace('_', '-')}-{span}.{'zip' if kind == 'all' else 'csv'}"


def build(db: Session, user_id: int, kind: str, start: date, end: date) -> bytes:
    """`end` is exclusive. CSVs carry a UTF-8 BOM so Excel shows Urdu names and ₨ correctly."""
    if kind != "all":
        return ("﻿" + BUILDERS[kind](db, user_id, start, end)).encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for k, fn in BUILDERS.items():
            z.writestr(f"{k}.csv", "﻿" + fn(db, user_id, start, end))
    return buf.getvalue()
