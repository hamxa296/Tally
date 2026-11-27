"""Email ingestion: classify -> match account -> counterparty -> post -> link pairs (SRS 4.3, 4.4).

Used by POST /imports/email (paste an alert) now, and by the Cloudflare worker endpoint later.
"""
import enum
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Account, Actor, Counterparty, Direction, Intent, ReviewItem, ReviewReason, Transaction, TxnStatus, User,
)
from app.parsers import Ignored, ParsedAlert, ParseError, Sensitive, normalize, parse_alert
from app import db_guard  # noqa: F401  (registers the storage guard)
from app.sensitive import redact
from app.services import counterparties, ledger, rules

PAIR_WINDOW = timedelta(minutes=30)


class Outcome(str, enum.Enum):
    posted = "posted"
    duplicate = "duplicate"
    ignored = "ignored"            # login alerts, card frozen, failed payments...
    discarded = "discarded"        # contained an OTP/password: nothing stored
    review = "review"              # couldn't be posted safely
    unsupported = "unsupported"    # not from a bank Tally can read (Meezan, NayaPay, Askari, HBL, Easypaisa)


@dataclass
class IngestResult:
    outcome: Outcome
    detail: str | None = None
    transaction_id: int | None = None
    paired_with: int | None = None
    review_id: int | None = None   # the review item this alert became, so its notification clears once it's resolved


def _review(db: Session, user_id: int, reason: ReviewReason, detail: str, raw: str | None) -> IngestResult:
    item = ReviewItem(user_id=user_id, reason=reason, detail=redact(detail)[:500],
                      raw_text=redact(raw or "")[:10000] or None)
    with ledger.atomic(db):
        db.add(item)
        db.flush()
    return IngestResult(Outcome.review, detail, review_id=item.id)


def match_account(db: Session, user_id: int, alert: ParsedAlert) -> Account | None:
    """Same institution, and the same last digits when the alert shows them (REQ-IMP-02).

    If the user has exactly one account at that bank and hasn't set its digits yet,
    we match it and remember the digits, so it keeps matching later.
    """
    accounts = list(db.scalars(select(Account).where(
        Account.user_id == user_id, Account.archived.is_(False), Account.institution == alert.institution)))
    if alert.account_last_digits:
        exact = [a for a in accounts if a.identifier and a.identifier[-4:] == alert.account_last_digits]
        if len(exact) == 1:
            return exact[0]
        unset = [a for a in accounts if not a.identifier]
        if not exact and len(accounts) == 1 and len(unset) == 1:
            unset[0].identifier = alert.account_last_digits
            return unset[0]
        return None
    return accounts[0] if len(accounts) == 1 else None


def ingest_email(db: Session, user: User, sender: str, subject: str, body: str) -> IngestResult:
    try:
        parsed = parse_alert(sender, subject, body)
    except ParseError as exc:
        return _review(db, user.id, ReviewReason.unknown_format, f"{sender}: {exc}", normalize(body))
    if parsed is None:
        return IngestResult(Outcome.unsupported, "Sender is not a supported bank")
    if isinstance(parsed, Sensitive):
        # Nothing about the email is kept: not the body, subject, or even which bank sent it.
        with ledger.atomic(db):
            user.security_discards = (user.security_discards or 0) + 1
        return IngestResult(Outcome.discarded, "Discarded for your safety: it may contain a one-time code "
                                               "or password. Nothing from it was stored.")
    if isinstance(parsed, Ignored):
        return IngestResult(Outcome.ignored, parsed.reason)
    return post_alert(db, user, parsed, raw=normalize(body))


def post_alert(db: Session, user: User, alert: ParsedAlert, raw: str | None = None) -> IngestResult:
    acct = match_account(db, user.id, alert)
    if acct is None:
        return _review(db, user.id, ReviewReason.unmatched_account,
                       f"No single {alert.institution} account matches"
                       + (f" ...{alert.account_last_digits}" if alert.account_last_digits else ""), raw)
    cp = counterparties.resolve(db, user, alert.counterparty) if alert.counterparty else None
    db.flush()

    # The user may already have added this side of an own transfer by hand because the alert was late.
    adopted = ledger.adopt_transfer_leg(
        db, user.id, acct.id, alert.amount, alert.direction, alert.occurred_at, source=alert.source,
        external_ref=alert.reference, counterparty=alert.counterparty.name if alert.counterparty else None,
        counterparty_id=cp.id if cp else None, fee=alert.fee or 0)
    if adopted is not None:
        return IngestResult(Outcome.duplicate, transaction_id=adopted.id, paired_with=adopted.related_txn_id)

    # Meezan gives no ID and minute-level times: an identical alert in the same minute might be a
    # genuine second payment, so flag it for review instead of silently dropping it.
    txn, created = ledger.record_transaction(
        db, user.id, acct.id, alert.amount, alert.direction, alert.occurred_at,
        counterparty=alert.counterparty.name if alert.counterparty else None, source=alert.source,
        external_ref=alert.reference, fee=alert.fee, category=alert.category,
        counterparty_id=cp.id if cp else None,
    )
    if not created:
        if alert.reference is None:
            _review(db, user.id, ReviewReason.possible_duplicate,
                    f"Same {alert.institution} amount and minute as transaction {txn.id}; check if it was paid twice",
                    raw)
        return IngestResult(Outcome.duplicate, transaction_id=txn.id)

    paired = None
    if alert.kind == "reversal" and alert.related_reference:
        paired = _link_reversal(db, user.id, txn, alert.related_reference)
    elif cp is not None and cp.is_self:
        paired = pair_own_transfer(db, user.id, txn)
    if paired is None:
        rules.apply(db, user.id, txn)  # approved rules run before any model suggestion (REQ-RUL-03)
    return IngestResult(Outcome.posted, transaction_id=txn.id, paired_with=paired)


def _principal(t: Transaction) -> int:
    return t.amount - (t.fee or 0)


def pair_own_transfer(db: Session, user_id: int, txn: Transaction) -> int | None:
    """Find the other leg of a transfer between the user's own accounts (BR-01).

    Opposite direction, different account, same amount (ignoring fees), within 30 minutes,
    still pending. Both legs are marked own_transfer and cancel out in Pending.
    """
    opposite = Direction.credit if txn.direction == Direction.debit else Direction.debit
    cands = list(db.scalars(select(Transaction).where(
        Transaction.user_id == user_id, Transaction.id != txn.id, Transaction.account_id != txn.account_id,
        Transaction.direction == opposite, Transaction.status == TxnStatus.pending,
        Transaction.related_txn_id.is_(None),
    )))
    cands = [c for c in cands if _principal(c) == _principal(txn)
             and abs(_utc_naive(c.occurred_at) - _utc_naive(txn.occurred_at)) <= PAIR_WINDOW]
    if len(cands) != 1:
        return None  # none, or ambiguous: leave for the user
    other = cands[0]
    if other.counterparty_id:
        other_cp = db.get(Counterparty, other.counterparty_id)
        if other_cp and not other_cp.is_self:
            return None  # the other leg went to/came from someone else
    with ledger.atomic(db):
        txn.related_txn_id, other.related_txn_id = other.id, txn.id
    for t in (txn, other):
        ledger.assign_transaction(db, user_id, t.id, Intent.own_transfer, actor=Actor.system)
    return other.id


def _link_reversal(db: Session, user_id: int, reversal: Transaction, original_ref: str) -> int | None:
    """A reversal cancels its original payment: both end up neutral (REQ-REV-04)."""
    original = db.scalar(select(Transaction).where(
        Transaction.user_id == user_id, Transaction.external_ref == original_ref))
    if original is None:
        return None
    with ledger.atomic(db):
        reversal.related_txn_id, original.related_txn_id = original.id, reversal.id
    if original.status == TxnStatus.pending:
        for t in (original, reversal):
            ledger.assign_transaction(db, user_id, t.id, Intent.reversal, actor=Actor.system)
    else:
        # original already in a pot: put the money back into that same pot
        ledger.assign_transaction(db, user_id, reversal.id, original.intent or Intent.other, original.pot_id,
                                  actor=Actor.system)
    return original.id


def _utc_naive(dt: datetime) -> datetime:
    return dt.astimezone(timezone.utc).replace(tzinfo=None) if dt.tzinfo else dt
