"""SC-05 routes: the user's forwarding address, and the scheduler hook that polls the inbox."""
import hmac
import logging

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import SessionLocal, get_db
from app.deps import current_user
from app.models import User
from app.schemas import _utc
from app.services import autosort, features, gmail_push, mailbox, notify

router = APIRouter()
log = logging.getLogger("tally.inbox")


def _source_out(s) -> dict:
    from datetime import datetime, timezone
    code, url = s.confirm_code, s.confirm_url
    if s.confirm_expires_at and s.confirm_expires_at.replace(tzinfo=s.confirm_expires_at.tzinfo or timezone.utc) < datetime.now(timezone.utc):
        code = url = None
    return {"id": s.id, "address": s.address, "provider": s.provider, "status": s.status,
            "confirmation_code": code, "confirmation_url": url,
            "last_alert_at": _utc(s.last_alert_at) if s.last_alert_at else None}


def _out(fwd, settings: Settings, db: Session) -> dict:
    srcs = [_source_out(s) for s in mailbox.sources(db, fwd.user_id)]
    # The newest inbox still being confirmed drives the guided setup (step 2).
    pending = next((s for s in reversed(srcs) if s["status"] == "confirming"), None)
    newest = pending or (srcs[-1] if srcs else None)
    return {
        "address": mailbox.address_for(fwd.token, settings.inbox_address),
        "status": fwd.status.value,
        "source": newest["address"] if newest else None,
        "confirmation_code": pending["confirmation_code"] if pending else None,
        "confirmation_url": pending["confirmation_url"] if pending else None,
        "last_alert_at": _utc(fwd.last_alert_at) if fwd.last_alert_at else None,
        "sources": srcs,
    }


@router.get("/settings/forwarding", tags=["settings"])
def get_forwarding(user: User = Depends(current_user), db: Session = Depends(get_db),
                   settings: Settings = Depends(get_settings)):
    """The user's private forwarding address, the inboxes forwarding to it, and setup status."""
    return _out(mailbox.get_or_create(db, user.id), settings, db)


@router.post("/settings/forwarding/sources/{source_id}/approve", tags=["settings"])
def approve_source(source_id: int, user: User = Depends(current_user), db: Session = Depends(get_db),
                   settings: Settings = Depends(get_settings)):
    """The user confirms an inbox (Outlook, iCloud, ...) is theirs: its alerts are used from now on."""
    if mailbox.set_source_status(db, user.id, source_id, "active") is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Inbox not found")
    return _out(mailbox.get_or_create(db, user.id), settings, db)


@router.post("/settings/forwarding/sources/{source_id}/block", tags=["settings"])
def block_source(source_id: int, user: User = Depends(current_user), db: Session = Depends(get_db),
                 settings: Settings = Depends(get_settings)):
    """Not the user's inbox: everything it forwards is refused, without asking again."""
    if mailbox.set_source_status(db, user.id, source_id, "blocked") is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Inbox not found")
    return _out(mailbox.get_or_create(db, user.id), settings, db)


@router.delete("/settings/forwarding/sources/{source_id}", tags=["settings"])
def delete_source(source_id: int, user: User = Depends(current_user), db: Session = Depends(get_db),
                  settings: Settings = Depends(get_settings)):
    """Stop using an inbox. If it still forwards, Tally asks again before using anything from it."""
    if not mailbox.remove_source(db, user.id, source_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Inbox not found")
    return _out(mailbox.get_or_create(db, user.id), settings, db)


@router.get("/settings/forwarding/log", tags=["settings"])
def forwarding_log(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The last 30 emails that reached this user's address: when, from which bank, what Tally did."""
    from app.models import AlertLog
    rows = db.scalars(select(AlertLog).where(AlertLog.user_id == user.id)
                      .order_by(AlertLog.received_at.desc(), AlertLog.id.desc()).limit(30))
    return [{"received_at": _iso(r.received_at), "sender": r.sender, "outcome": r.outcome,
             "transaction_id": r.transaction_id} for r in rows]


def _iso(d):
    from datetime import timezone
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).isoformat()


@router.post("/settings/forwarding/regenerate", tags=["settings"])
def regenerate_forwarding(user: User = Depends(current_user), db: Session = Depends(get_db),
                          settings: Settings = Depends(get_settings)):
    """Issue a new address (e.g. if the old one leaked). The old one stops working at once."""
    return _out(mailbox.regenerate(db, user.id), settings, db)


@router.post("/internal/poll-inbox", tags=["internal"], include_in_schema=False)
def poll_inbox(x_cron_secret: str = Header(default=""), settings: Settings = Depends(get_settings)):
    """Called by the scheduler every minute. Opens the database only if there is mail."""
    if not settings.cron_secret or not hmac.compare_digest(x_cron_secret, settings.cron_secret):
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    if not settings.imap_password:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Inbox polling is not configured")
    res = mailbox.poll(settings, SessionLocal)
    out = {"fetched": res.fetched, "outcomes": dict(res.outcomes)}
    if gmail_push.configured(settings):  # keep Gmail push alive: its watch lapses after 7 days
        db = SessionLocal()
        try:
            out["push_renewed"] = gmail_push.renew_if_due(db, settings)
        except Exception as exc:  # noqa: BLE001 - polling must keep working even if Google is down
            db.rollback()
            log.warning("gmail watch renewal failed: %s", exc)
            out["push_renewed"] = False
        finally:
            db.close()
    db = SessionLocal()  # REQ-SUG-09: apply unanswered suggestions for users who asked for that
    try:
        for u in db.scalars(select(User).where(User.sort_mode.in_(("auto", "unsure")))):
            if features.has(u, features.MONEY):
                autosort.apply_due(db, u)
    except Exception as exc:  # noqa: BLE001 - never let this break mail polling
        db.rollback()
        log.warning("auto-sort failed: %s", exc)
    finally:
        db.close()
    db = SessionLocal()  # REQ-NOT-08: bills and loans due today or tomorrow (each announced once)
    try:
        out["due_notices"] = notify.tick(db)
    except Exception as exc:  # noqa: BLE001 - never let this break mail polling
        db.rollback()
        log.warning("notification tick failed: %s", exc)
    finally:
        db.close()
    return out
