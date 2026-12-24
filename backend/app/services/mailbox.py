"""The shared inbox poller (SC-05): IMAP -> checks -> existing ingestion pipeline -> delete.

Called by POST /internal/poll-inbox, which a free external scheduler hits every minute.
Security layers, in order (nothing about a rejected email is stored):
  1. Token: the +token in the address must belong to a user.
  2. Forwarder: only inboxes on the user's list (ForwardingSource) may forward. A Gmail inbox joins
     the list through Gmail's signed confirmation email; any other inbox (Outlook, iCloud) joins
     as "approval" the first time it forwards, and nothing from it is used until the user confirms
     in the app that it is theirs. A leaked address alone is not enough.
  3. Sender allow-list: exact bank sender addresses only (REQ-ING-03).
  4. DKIM: the bank's own signature must still pass, so a forged "From: bank" is rejected (TBD-3).
  5. Then the existing pipeline: OTP/password screening, parsing, posting, DB storage guard.
Every processed email is deleted from the inbox, whatever the outcome. The only things ever logged are about
Gmail's own confirmation email: its Authentication-Results header, or its wording with addresses
and digits masked when it cannot be parsed. Bank email content is never logged.

The database is not touched when the inbox is empty, so Neon can stay suspended between alerts.
"""
import hashlib
import imaplib
import logging
import re
import secrets
import traceback
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import forwarding as filters
from app import inbox
from app.config import Settings
from app import sensitive
from app.parsers.base import html_to_text
from app.models import AlertLog, Forwarding, ForwardingSource, ForwardingStatus, ProcessedMail, ReviewReason, User
from app.services import features, ingest, notify

log = logging.getLogger("tally.mailbox")

BANK_SENDERS = {f["from"] for f in filters.FILTERS.values()}
CONFIRM_TTL = timedelta(hours=24)
CLAIM_STALE = timedelta(minutes=2)  # a run finishes in seconds; an older claim is from a failed run
CLAIM_DAYS = 3  # how long an email's digest is kept to block a second run from processing it
_TOKEN_ALPHABET = "abcdefghijkmnpqrstuvwxyz23456789"  # no 0/o/1/l, easy to read aloud
TOKEN_LEN = 26  # 32 symbols ** 26 = 130 bits of randomness (REQ-ING-01 asks for at least 128)


def new_token() -> str:
    return "".join(secrets.choice(_TOKEN_ALPHABET) for _ in range(TOKEN_LEN))


def address_for(token: str, inbox_address: str) -> str:
    local, _, domain = inbox_address.partition("@")
    return f"{local}+{token}@{domain}"


def get_or_create(db: Session, user_id: int) -> Forwarding:
    fwd = db.get(Forwarding, user_id)
    if fwd is None:
        fwd = Forwarding(user_id=user_id, token=new_token())
        db.add(fwd)
        db.commit()
    return fwd


def regenerate(db: Session, user_id: int) -> Forwarding:
    """New address; the old one stops working immediately and every inbox must be set up again."""
    fwd = get_or_create(db, user_id)
    fwd.token, fwd.source, fwd.status = new_token(), None, ForwardingStatus.not_set
    fwd.confirm_code = fwd.confirm_url = fwd.confirm_expires_at = None
    db.execute(delete(ForwardingSource).where(ForwardingSource.user_id == user_id))
    db.commit()
    return fwd


def sources(db: Session, user_id: int) -> list[ForwardingSource]:
    return list(db.scalars(select(ForwardingSource).where(ForwardingSource.user_id == user_id)
                           .order_by(ForwardingSource.created_at, ForwardingSource.id)))


def _source(db: Session, user_id: int, address: str) -> ForwardingSource | None:
    return db.scalar(select(ForwardingSource).where(ForwardingSource.user_id == user_id,
                                                    ForwardingSource.address == address.lower()))


def set_source_status(db: Session, user_id: int, source_id: int, status: str) -> ForwardingSource | None:
    """The user approves (`active`) or blocks an inbox. Returns None if it isn't theirs."""
    src = db.get(ForwardingSource, source_id)
    if src is None or src.user_id != user_id:
        return None
    src.status = status
    db.commit()
    return src


def remove_source(db: Session, user_id: int, source_id: int) -> bool:
    """Forget an inbox. If it keeps forwarding, Tally asks again before using anything from it."""
    src = db.get(ForwardingSource, source_id)
    if src is None or src.user_id != user_id:
        return False
    db.delete(src)
    fwd = db.get(Forwarding, user_id)
    if fwd and not any(s.status == "active" for s in sources(db, user_id) if s.id != source_id):
        fwd.status = ForwardingStatus.not_set
    db.commit()
    return True


def _now() -> datetime:
    return datetime.now(timezone.utc)


def handle(db: Session, raw: bytes, settings: Settings) -> str:
    """Process one raw email. Returns an outcome key; never raises for bad input."""
    mail = inbox.parse(raw, settings.inbox_address)
    if mail.token is None:
        return "unknown_token"
    fwd = db.scalar(select(Forwarding).where(Forwarding.token == mail.token))
    if fwd is None:
        return "unknown_token"
    if not features.has(db.get(User, fwd.user_id), features.BANK):
        # They turned bank alerts off but their inbox still forwards: nothing is read or recorded.
        return _logged(db, fwd, mail.sender, "paused")

    if mail.sender == inbox.GMAIL_CONFIRM_SENDER:
        if not mail.is_gmail_confirmation or not mail.confirm_source:
            text = " ".join(re.sub(r"<[^>]+>", " ", mail.body).split())
            log.warning("forwarding confirmation not parsed; subject=%r body=%r",
                        inbox.redacted_shape(mail.subject), inbox.redacted_shape(text))
            return "confirm_unparsed"
        if not inbox.dkim_aligned(mail.sender, mail.dkim_domains):
            # Header only: it names the checks Gmail ran, never message content.
            log.warning("forwarding confirmation not verified; auth-results=%s", mail.auth_results[:600])
            return "confirm_unverified"
        src = _source(db, fwd.user_id, mail.confirm_source)
        if src is None:
            src = ForwardingSource(user_id=fwd.user_id, address=mail.confirm_source.lower(),
                                   provider=inbox.provider_of(mail.confirm_source), status="confirming")
            db.add(src)
        elif src.status == "blocked":
            return "confirm_blocked"
        src.provider = "gmail"  # only Gmail sends this confirmation, whatever the domain (Workspace too)
        src.confirm_code, src.confirm_url = mail.confirm_code, mail.confirm_url
        src.confirm_expires_at = _now() + CONFIRM_TTL
        if src.status != "active":
            src.status = "confirming"
        if fwd.status != ForwardingStatus.active:
            fwd.status = ForwardingStatus.awaiting_confirmation
        db.commit()
        return "confirmation"

    if not mail.forwarded_for:
        return _logged(db, fwd, mail.sender, "rejected_forwarder")
    src = _source(db, fwd.user_id, mail.forwarded_for)
    if src is None:
        # A new inbox (Outlook, iCloud, ...): remember it and ask the user. Its email is not used.
        src = ForwardingSource(user_id=fwd.user_id, address=mail.forwarded_for,
                               provider=inbox.provider_of(mail.forwarded_for), status="approval")
        db.add(src)
        db.flush()
        notify.notify(db, fwd.user_id, "review", f"Is {src.address} yours?",
                      "An inbox started forwarding to Tally. Approve it to add its bank alerts.",
                      link="/settings/forwarding", key=f"fwd-approval:{src.id}")
        db.commit()
        return _logged(db, fwd, mail.sender, "needs_approval")
    if src.status == "blocked":
        return _logged(db, fwd, mail.sender, "rejected_forwarder")
    if src.status == "approval":
        return _logged(db, fwd, mail.sender, "needs_approval")
    if mail.sender not in BANK_SENDERS:
        return _logged(db, fwd, mail.sender, "unsupported")
    if settings.require_dkim and not inbox.dkim_aligned(mail.sender, mail.dkim_domains):
        # Header only: which checks failed, never content. Without this a bank changing its email
        # signing would look exactly like "no alerts arrived".
        log.warning("mailbox: alert from %s failed sender check; auth-results=%s", mail.sender, mail.auth_results[:300])
        return _logged(db, fwd, mail.sender, "rejected_unverified")

    user = db.get(User, fwd.user_id)
    try:
        result = ingest.ingest_email(db, user, mail.sender, mail.subject, mail.body)
    except OperationalError:
        raise  # database down: the poller leaves the email for the next run
    except Exception as exc:  # noqa: BLE001 - never lose an alert silently: tell the user instead
        db.rollback()
        # Where it failed, never what the email said.
        frames = [f"{f.f_code.co_filename.rsplit('/', 1)[-1]}:{ln}" for f, ln in traceback.walk_tb(exc.__traceback__)]
        log.warning("mailbox: alert from %s failed: %s at %s", mail.sender, type(exc).__name__, " < ".join(frames[-4:]))
        user = db.get(User, fwd.user_id)
        result = ingest._review(db, user.id, ReviewReason.unknown_format,
                                f"An alert from {mail.sender} couldn't be added. Please add it by hand.",
                                readable_copy(mail.sender, mail.subject, mail.body))
    try:
        notify.after_alert(db, user.id, result)  # REQ-NOT-05
    except Exception:  # noqa: BLE001 - a notification must never cost the alert itself
        log.exception("mailbox: notification failed")
    fwd.status, fwd.last_alert_at = ForwardingStatus.active, _now()
    src.status, src.last_alert_at = "active", fwd.last_alert_at
    src.confirm_code = src.confirm_url = src.confirm_expires_at = None  # forwarding works, the code is no longer needed
    db.commit()
    return _logged(db, fwd, mail.sender, result.outcome.value, result.transaction_id)


def readable_copy(sender: str, subject: str, body: str) -> str | None:
    """Plain-text copy of an alert Tally couldn't read, so the user can read it in Review instead of
    opening Gmail (REQ-ING-15). Never kept when it may hold a code or password (REQ-SEC-01); numbers
    that look like account or card numbers are masked; deleted when the item is dismissed."""
    if sensitive.looks_sensitive(subject or "", body or ""):
        return None
    text = html_to_text(body) if "<" in (body or "") else (body or "")
    text = "\n".join(line.strip() for line in text.splitlines())
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return f"From: {sender}\nSubject: {subject}\n\n{text}"


LOG_KEEP = timedelta(days=30)


def _logged(db: Session, fwd: Forwarding, sender: str, outcome: str, txn_id: int | None = None) -> str:
    """Note what happened to an email that reached this user (REQ-ING-14): sender and outcome only."""
    try:
        db.add(AlertLog(user_id=fwd.user_id, sender=(sender or "")[:120], outcome=outcome, transaction_id=txn_id))
        db.execute(delete(AlertLog).where(AlertLog.user_id == fwd.user_id, AlertLog.received_at < _now() - LOG_KEEP))
        db.commit()
    except Exception:  # noqa: BLE001 - the log is a convenience; never let it lose the alert itself
        db.rollback()
    return outcome


@dataclass
class PollResult:
    fetched: int = 0
    outcomes: Counter = field(default_factory=Counter)
    db_used: bool = False


def poll(settings: Settings, session_factory, imap_factory=None) -> PollResult:
    """Read up to settings.poll_batch emails, process and delete each one."""
    res = PollResult()
    conn = imap_factory() if imap_factory else imaplib.IMAP4_SSL(settings.imap_host)
    try:
        conn.login(settings.inbox_address, settings.imap_password)
        conn.select("INBOX")
        _, data = conn.uid("SEARCH", None, "ALL")
        uids = (data[0] or b"").split()[: settings.poll_batch]
        if not uids:
            return res  # empty inbox: the database is never opened
        db = session_factory()
        res.db_used = True
        processed = []
        try:
            for uid in uids:
                _, msg = conn.uid("FETCH", uid, "(BODY.PEEK[])")
                raw = msg[0][1] if msg and isinstance(msg[0], tuple) else b""
                if not raw:
                    continue  # already moved away by a run that started a moment earlier
                res.fetched += 1
                try:
                    if not _claim(db, raw):
                        res.outcomes["already_processed"] += 1
                        processed.append(uid)
                        continue
                    outcome = handle(db, raw, settings)
                except OperationalError:
                    db.rollback()
                    res.outcomes["db_unavailable"] += 1
                    break  # database down: leave this and the rest in the inbox for the next run
                except Exception:  # noqa: BLE001 - fail closed: drop the email, keep nothing
                    db.rollback()
                    log.warning("mailbox: email could not be processed and was discarded")
                    outcome = "error"
                res.outcomes[outcome] += 1
                processed.append(uid)
            if not res.outcomes["db_unavailable"]:
                _prune_claims(db)
        finally:
            db.close()
        _delete(conn, processed)
        return res
    finally:
        try:
            conn.logout()
        except Exception:  # noqa: BLE001
            pass


def _claim(db, raw: bytes) -> bool:
    """A push and the scheduler can poll at the same moment and both see the same email. Each run
    first records the email's SHA-256 (not its content) under a unique key; only the run whose insert
    succeeds processes it. Works through transaction poolers, unlike advisory locks.
    A claim older than CLAIM_STALE belongs to a run that failed before deleting the email (e.g. the
    database dropped mid-run), so it is taken over instead of blocking the email for good."""
    from sqlalchemy import update
    from sqlalchemy.exc import IntegrityError
    digest = hashlib.sha256(raw).hexdigest()
    db.add(ProcessedMail(digest=digest))
    try:
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
    now = _now()
    taken = db.execute(update(ProcessedMail)
                       .where(ProcessedMail.digest == digest, ProcessedMail.created_at < now - CLAIM_STALE)
                       .values(created_at=now))
    db.commit()
    return taken.rowcount == 1


def _prune_claims(db) -> None:
    from sqlalchemy import delete
    db.execute(delete(ProcessedMail).where(ProcessedMail.created_at < _now() - timedelta(days=CLAIM_DAYS)))
    db.commit()


def _delete(conn, uids) -> None:
    """Move to Gmail's Trash, then empty those messages from Trash (permanent delete)."""
    if not uids:
        return
    uid_set = b",".join(uids)
    conn.uid("MOVE", uid_set, "[Gmail]/Trash")
    conn.select("[Gmail]/Trash")
    _, data = conn.uid("SEARCH", None, "ALL")
    trash = (data[0] or b"").split()
    if trash:
        conn.uid("STORE", b",".join(trash), "+FLAGS", r"(\Deleted)")
        conn.expunge()
