"""Notifications and Web Push (SRS 4.17, REQ-NOT-01..08)."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import get_db
from app.deps import current_user
from app.models import Notification, PushSubscription, User
from app.schemas import (NotificationOut, NotificationsOut, NotifySettingsIn, NotifySettingsOut, PushSubIn,
                         PushUnsubIn, ReadIn)
from app.security import RateLimiter
from app.services import features, notify

router = APIRouter(prefix="/notifications", tags=["notifications"])
_test_limit = RateLimiter(limit=3, window=60)


def _settings_out(user: User, settings: Settings, db: Session) -> NotifySettingsOut:
    off = [k for k in (user.push_off or "").split(",") if k]
    devices = db.scalar(select(func.count()).select_from(PushSubscription).where(PushSubscription.user_id == user.id))
    return NotifySettingsOut(push_key=settings.vapid_public_key or None, devices=devices or 0,
                             kinds=[{"kind": k, "label": v, "push": k not in off} for k, v in notify.kinds_for(user).items()])


@router.get("", response_model=NotificationsOut)
def list_(limit: int = 50, user: User = Depends(current_user), db: Session = Depends(get_db)):
    unread = notify.unread_count(db, user.id)
    rows = db.scalars(select(Notification).where(Notification.user_id == user.id)
                      .order_by(Notification.created_at.desc(), Notification.id.desc()).limit(max(1, min(limit, 100))))
    return NotificationsOut(unread=unread, items=[NotificationOut.model_validate(n, from_attributes=True) for n in rows
                                                  if features.shows(user, n.link)])


@router.get("/unread")
def unread(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Cheap count for the bell and the app icon, after clearing notifications whose job is done."""
    return {"unread": notify.unread_count(db, user.id)}


@router.post("/read")
def mark_read(body: ReadIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Mark notifications read: these ids, or the news (not the to-dos) shown on one screen (`seen`, a path
    such as "/loans", or "*" for the whole list), or everything. Returns the new unread count."""
    q = update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    if body.ids is not None:
        q = q.where(Notification.id.in_(body.ids[:200]))
    elif body.seen is not None:
        rows = db.execute(select(Notification.id, Notification.kind, Notification.link).where(
            Notification.user_id == user.id, Notification.read_at.is_(None))).all()
        path = body.seen.split("?")[0].rstrip("/") or "/"
        ids = [i for i, kind, link in rows if not notify.actionable(kind, link)
               and (body.seen == "*" or ((link or "").split("?")[0].rstrip("/") or "/") == path)]
        q = q.where(Notification.id.in_(ids or [-1]))
    db.execute(q.values(read_at=datetime.now(timezone.utc)))
    db.commit()
    return {"unread": notify.unread_count(db, user.id)}


@router.get("/settings", response_model=NotifySettingsOut)
def get_settings_(user: User = Depends(current_user), db: Session = Depends(get_db),
                  settings: Settings = Depends(get_settings)):
    return _settings_out(user, settings, db)


@router.patch("/settings", response_model=NotifySettingsOut)
def set_settings(body: NotifySettingsIn, user: User = Depends(current_user), db: Session = Depends(get_db),
                 settings: Settings = Depends(get_settings)):
    unknown = set(body.push_off) - set(notify.KINDS)
    if unknown:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Unknown kind: {', '.join(sorted(unknown))}")
    # Settings lists only the kinds in this person's Tally, so an earlier choice about a hidden one is kept.
    hidden = {k for k in (user.push_off or "").split(",") if k} - set(notify.kinds_for(user))
    user.push_off = ",".join(sorted(set(body.push_off) | hidden))
    db.commit()
    return _settings_out(user, settings, db)


@router.post("/subscribe", status_code=201)
def subscribe(body: PushSubIn, user: User = Depends(current_user), db: Session = Depends(get_db),
              settings: Settings = Depends(get_settings)):
    """This browser or installed app agreed to receive push messages (REQ-NOT-03)."""
    if not notify.push_ready(settings):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Push notifications aren't set up on this server")
    sub = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if sub is None:
        n = db.scalar(select(func.count()).select_from(PushSubscription).where(PushSubscription.user_id == user.id)) or 0
        if n >= 10:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Too many devices. Turn notifications off on one first.")
        sub = PushSubscription(endpoint=body.endpoint)
        db.add(sub)
    # The same browser signing in as someone else takes the subscription over: it now belongs to them.
    sub.user_id, sub.p256dh, sub.auth, sub.device = user.id, body.keys.p256dh, body.keys.auth, body.device
    db.commit()
    return {"ok": True}


@router.post("/unsubscribe", status_code=204)
def unsubscribe(body: PushUnsubIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    sub = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint,
                                                   PushSubscription.user_id == user.id))
    if sub is not None:
        db.delete(sub)
        db.commit()


@router.post("/test", status_code=201)
def test_push(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Send a test notification to this user's devices."""
    if not _test_limit.allow(f"u{user.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Wait a minute before sending another test.")
    notify.notify(db, user.id, "review", "Notifications are on", "This is how Tally will reach you.", "/notifications")
    db.commit()
    return {"ok": True}
