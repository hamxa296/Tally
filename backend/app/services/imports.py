"""Import pipeline shared by JSON import, CSV upload and (later) email ingestion.

validate -> match account -> record_transaction (dedupe + post to Pending) or review item.
"""
import csv
import io
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Account, Direction, ReviewItem, ReviewReason
from app.money import MoneyError, to_paisa
from app.schemas import ImportRecord
from app.services import ledger, rules

# Times without a timezone are treated as Pakistan time.
LOCAL_TZ = ZoneInfo("Asia/Karachi")

# Documented CSV format for manual import (TBD-7). Header row required.
CSV_COLUMNS = ["date", "amount", "direction", "account", "counterparty", "reference"]


@dataclass
class ImportSummary:
    posted: int = 0
    duplicates: int = 0
    sent_to_review: int = 0
    transaction_ids: list[int] = field(default_factory=list)


def _review(db: Session, user_id: int, reason: ReviewReason, detail: str, raw: str | None) -> None:
    with ledger.atomic(db):
        db.add(ReviewItem(user_id=user_id, reason=reason, detail=detail[:500], raw_text=(raw or "")[:10000] or None))


def match_account(db: Session, user_id: int, ref: str) -> Account | None:
    """Exactly one active account must match by identifier or name (REQ-IMP-02)."""
    ref = ref.strip()
    accounts = list(db.scalars(select(Account).where(Account.user_id == user_id, Account.archived.is_(False))))
    hits = [a for a in accounts if a.identifier and a.identifier == ref] or [
        a for a in accounts if a.name.lower() == ref.lower()
    ]
    return hits[0] if len(hits) == 1 else None


def import_records(db: Session, user_id: int, records: list[ImportRecord], source: str) -> ImportSummary:
    out = ImportSummary()
    for i, r in enumerate(records):
        raw = r.model_dump_json()
        missing = [f for f in ("amount", "direction", "account", "occurred_at") if getattr(r, f) in (None, "")]
        if missing:
            _review(db, user_id, ReviewReason.missing_fields, f"Record {i + 1}: missing {', '.join(missing)}", raw)
            out.sent_to_review += 1
            continue
        try:
            amount = to_paisa(r.amount)
            if amount <= 0:
                raise MoneyError("Amount must be positive")
        except MoneyError as exc:
            _review(db, user_id, ReviewReason.missing_fields, f"Record {i + 1}: {exc}", raw)
            out.sent_to_review += 1
            continue
        acct = match_account(db, user_id, r.account)
        if acct is None:
            _review(db, user_id, ReviewReason.unmatched_account, f"Record {i + 1}: no single account matches '{r.account}'", raw)
            out.sent_to_review += 1
            continue
        txn, created = ledger.record_transaction(
            db, user_id, acct.id, amount, r.direction, r.occurred_at,
            counterparty=r.counterparty, source=source, external_ref=r.reference,
        )
        if created:
            rules.apply(db, user_id, txn)
            out.posted += 1
            out.transaction_ids.append(txn.id)
        else:
            out.duplicates += 1
    return out


def parse_csv(text: str) -> list[ImportRecord]:
    """Parse the documented CSV format. Bad rows become records with missing fields (-> review)."""
    reader = csv.DictReader(io.StringIO(text.strip()))
    if reader.fieldnames is None or [c.strip().lower() for c in reader.fieldnames] != CSV_COLUMNS:
        raise ValueError(f"CSV header must be exactly: {','.join(CSV_COLUMNS)}")
    records = []
    for row in reader:
        row = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        direction = {"debit": Direction.debit, "out": Direction.debit, "credit": Direction.credit,
                     "in": Direction.credit}.get(row["direction"].lower())
        try:
            when = datetime.fromisoformat(row["date"]) if row["date"] else None
            if when and when.tzinfo is None:
                when = when.replace(tzinfo=LOCAL_TZ)
        except ValueError:
            when = None
        records.append(ImportRecord(
            amount=row["amount"] or None, direction=direction, account=row["account"] or None, occurred_at=when,
            counterparty=row["counterparty"] or None, reference=row["reference"] or None,
        ))
    return records
