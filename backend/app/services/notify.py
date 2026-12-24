"""Notifications (SRS 4.17, REQ-NOT-01..08).

Every notification is a row the app lists (the bell). If the user allowed it on a device, it is also
sent there as a Web Push message, but only once the database transaction that created it has
committed, so a rolled-back change never buzzes anyone's phone. Each event has a `key`; the same key
twice is ignored, so the 5-minute scheduler can look for due loans and bills as often as it likes.

What a push message carries: the title, one line and the link inside Tally. Push services (Google,
Apple, Mozilla) see only an encrypted blob.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import delete, event, func, select, update
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models import (Commitment, Loan, LoanDirection, Notification, PushSubscription, ReviewItem, Transaction,
                        TxnStatus, User)
from app.services import features

log = logging.getLogger(__name__)
PKT = timezone(timedelta(hours=5))
KEEP = timedelta(days=60)

# kind → what the user sees in Settings → Notifications
KINDS = {
    "money": "Bank alerts recorded",
    "review": "Something needs a look",
    "limit": "Spending limits",
    "friend": "Loans with friends",
    "due": "Bills and loans due",
    "digest": "Spending reviews",
}
_KIND_PART = {"money": features.BANK, "review": features.BANK, "limit": features.PLAN, "friend": features.LOANS,
              "digest": features.MONEY}
DIGEST_HOUR = 21  # 9 pm Pakistan time: the day is mostly over


def kinds_for(user: User) -> dict[str, str]:
    """The kinds this person can get, so Settings doesn't list switches for parts they don't use."""
    on = features.of(user)
    out = {k: v for k, v in KINDS.items() if k not in _KIND_PART or _KIND_PART[k] in on}
    if features.PLAN not in on:
        out["due"] = "Loans due"
        if features.LOANS not in on:
            del out["due"]
    elif features.LOANS not in on:
        out["due"] = "Bills due"
    return out


def _money(paisa: int) -> str:
    return f"PKR {paisa / 100:,.0f}" if paisa % 100 == 0 else f"PKR {paisa / 100:,.2f}"


@dataclass
class _Out:
    user_id: int
    kind: str
    title: str
    body: str | None
    link: str | None
    id: int


def notify(db: Session, user_id: int, kind: str, title: str, body: str | None = None,
           link: str | None = None, key: str | None = None) -> Notification | None:
    """Record one notification (and queue its push). Returns None when this key was already used, or when it
    is about a part of Tally this person has turned off: a loans-only Tally never talks about bills."""
    if not features.shows(db.get(User, user_id), link):
        return None
    key = (key or f"{kind}:{datetime.now(timezone.utc).timestamp()}")[:100]
    if db.scalar(select(Notification.id).where(Notification.user_id == user_id, Notification.key == key)):
        return None
    n = Notification(user_id=user_id, kind=kind, title=title[:120], body=(body or None) and body[:300],
                     link=link, key=key)
    db.add(n)
    db.flush()
    _queue(db, _Out(user_id, kind, n.title, n.body, n.link, n.id))
    return n


# ---------------------------------------------------------------- clearing itself
def actionable(kind: str, link: str | None) -> bool:
    """A notification that asks the user to do something: it stays unread until that thing is done.
    Everything else is news, read once the user has seen it (opened the list or the screen it points to)."""
    return kind == "due" or (link or "").split("?")[0] == "/review"


def settle(db: Session, user_id: int) -> int:
    """Mark read every unread notification whose job is already done, however it got done: the payment
    was sorted (here, by a rule, on another device), the alert's review item was resolved, the bill was
    paid, the loan was paid back. So nobody has to come back and "mark as read" (REQ-NOT-02).
    One query per kind over the unread rows only. Returns how many were cleared."""
    rows = db.execute(select(Notification.id, Notification.key, Notification.kind, Notification.link).where(
        Notification.user_id == user_id, Notification.read_at.is_(None))).all()
    txns, items, bills, loans_, legacy_review = {}, {}, {}, {}, []
    for nid, key, kind, link in rows:
        if not actionable(kind, link):
            continue
        parts = key.split(":")
        try:
            if parts[0] == "txn":
                txns[int(parts[1])] = nid
            elif parts[0] == "review" and len(parts) == 3 and parts[1] == "item":
                items[int(parts[2])] = nid
            elif parts[0] == "review":
                legacy_review.append(nid)
            elif parts[0] == "bill":
                bills[int(parts[1])] = (nid, parts[2])
            elif parts[0] == "loan":
                loans_[int(parts[1])] = nid
        except (IndexError, ValueError):
            continue
    done: list[int] = []
    if txns:
        still = set(db.scalars(select(Transaction.id).where(Transaction.id.in_(txns),
                                                            Transaction.status == TxnStatus.pending)))
        done += [nid for tid, nid in txns.items() if tid not in still]
    if items:
        still = set(db.scalars(select(ReviewItem.id).where(ReviewItem.id.in_(items), ReviewItem.resolved.is_(False))))
        done += [nid for rid, nid in items.items() if rid not in still]
    if legacy_review and not db.scalar(select(func.count()).select_from(ReviewItem).where(
            ReviewItem.user_id == user_id, ReviewItem.resolved.is_(False))):
        done += legacy_review   # older alerts didn't record which item they were: clear once nothing is left
    if bills:
        open_ = {c.id: c for c in db.scalars(select(Commitment).where(Commitment.id.in_(bills)))}
        for cid, (nid, due) in bills.items():
            c = open_.get(cid)
            if c is None or c.done or c.due_date.isoformat() != due:
                done.append(nid)
    if loans_:
        alive = {loan.id: loan for loan in db.scalars(select(Loan).where(Loan.id.in_(loans_)))}
        for lid, nid in loans_.items():
            loan = alive.get(lid)
            if loan is None or loan.principal - sum(p.amount for p in loan.payments) <= 0:
                done.append(nid)
    if done:
        db.execute(update(Notification).where(Notification.id.in_(done)).values(read_at=datetime.now(timezone.utc)))
        db.commit()
    return len(done)


def unread_count(db: Session, user_id: int) -> int:
    """The bell and the app icon number: unread notifications, after clearing the ones already done."""
    settle(db, user_id)
    return _unread(db, db.get(User, user_id))


def _unread(db: Session, user: User) -> int:
    """Unread notifications this person can act on: ones about a part they turned off since don't count."""
    links = db.execute(select(Notification.link).where(Notification.user_id == user.id, Notification.read_at.is_(None)))
    return sum(features.shows(user, link) for (link,) in links)


# ---------------------------------------------------------------- push, after commit
def _queue(db: Session, out: _Out) -> None:
    pending: list[_Out] = db.info.setdefault("tally_push", [])
    pending.append(out)
    if not db.info.get("tally_push_hooked"):
        db.info["tally_push_hooked"] = True
        event.listen(db, "after_commit", _after_commit)
        event.listen(db, "after_soft_rollback", _after_rollback)


def _after_rollback(db: Session, previous_transaction) -> None:
    if previous_transaction.parent is None:  # the outer transaction: nothing it queued exists any more
        db.info["tally_push"] = []


def _after_commit(db: Session) -> None:
    pending: list[_Out] = db.info.get("tally_push") or []
    db.info["tally_push"] = []
    if pending:
        try:
            deliver(db.get_bind(), pending)
        except Exception:  # noqa: BLE001 - a push problem must never break the request that caused it
            log.exception("push delivery failed")


def send(sub: PushSubscription, payload: bytes, settings: Settings) -> int:
    """Send one encrypted Web Push message. Returns the push service's status code. Replaced in tests."""
    from pywebpush import WebPushException, webpush
    try:
        r = webpush({"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}}, payload.decode(),
                    vapid_private_key=settings.vapid_private_key,
                    vapid_claims={"sub": settings.vapid_subject or f"mailto:{settings.inbox_address}"},
                    ttl=24 * 3600, timeout=5)
        return r.status_code
    except WebPushException as exc:
        return exc.response.status_code if exc.response is not None else 0


def push_ready(settings: Settings) -> bool:
    return bool(settings.vapid_public_key and settings.vapid_private_key)


def deliver(bind, pending: list[_Out], settings: Settings | None = None) -> int:
    """Push committed notifications to every device of each user that allows that kind. Returns sends."""
    settings = settings or get_settings()
    if not push_ready(settings):
        return 0
    sent = 0
    with Session(bind=bind) as s:
        for out in pending:
            user = s.get(User, out.user_id)
            if user is None or out.kind in (user.push_off or "").split(","):
                continue
            # The number for the app icon, so it changes the moment the push lands, not when the app is next opened.
            badge = _unread(s, user)
            payload = json.dumps({"title": out.title, "body": out.body or "", "url": out.link or "/notifications",
                                  "tag": f"tally-{out.kind}", "id": out.id, "badge": badge}).encode()
            for sub in s.scalars(select(PushSubscription).where(PushSubscription.user_id == out.user_id)):
                code = send(sub, payload, settings)
                if code in (404, 410):      # the browser unsubscribed or the app was removed
                    s.delete(sub)
                elif 200 <= code < 300:
                    sent += 1
                else:
                    log.warning("push: %s answered %s", sub.endpoint.split("/")[2], code)
        s.commit()
    return sent


# ---------------------------------------------------------------- what triggers a notification
def after_alert(db: Session, user_id: int, result) -> None:
    """A bank alert was processed (REQ-NOT-05): tell the user what was added, or that it needs a look."""
    from app.services.ingest import Outcome
    if result.outcome == Outcome.posted and result.transaction_id:
        t = db.get(Transaction, result.transaction_id)
        if t is None:
            return
        if t.status == TxnStatus.pending and not result.paired_with:
            from app.models import User
            from app.services import autosort
            u = db.get(User, user_id)
            if u is not None and u.sort_mode == "unsure":   # REQ-SUG-10: sorted at once when Tally is sure
                autosort.apply_due(db, u, only=t.id)
                db.refresh(t)
        out = t.direction.value == "debit"
        who = (t.counterparty or "").strip()
        pots = features.POTS in features.of_id(db, user_id)
        title = f"{'Spent' if out else 'Received'} {_money(t.amount)}" + (f" · {who[:40]}" if who else "")
        if result.paired_with:
            title, body, link = f"Moved {_money(t.amount)} between your accounts", "Matched both sides of the transfer.", "/transactions"
        elif t.status == TxnStatus.pending:
            body, link = ("Tap to say what it was." if not pots else "Tap to choose which pot it came from." if out
                          else "Tap to choose where it goes."), "/review"
        else:
            from app.models import Pot
            pot = db.get(Pot, t.pot_id) if t.pot_id and pots else None
            body, link = (f"Sorted into {pot.name}." if pot else "Sorted by your rule."), "/transactions"
            if t.auto_sorted:
                body = f"Sorted into {pot.name} like last time. Tap to change." if pot else body
        notify(db, user_id, "money", title, body, link, key=f"txn:{t.id}")
        if out:
            check_limits(db, user_id)
    elif result.outcome.value == "review":
        key = (f"review:item:{result.review_id}" if getattr(result, "review_id", None)
               else f"review:{datetime.now(timezone.utc).isoformat()}")
        notify(db, user_id, "review", "A bank alert needs a look", result.detail, "/review", key=key)


def check_limits(db: Session, user_id: int) -> None:
    """Once per limit, period and level: at 80% and when it's gone over (REQ-NOT-06)."""
    from app.models import Pot
    from app.services import budget
    for st in budget.shown_limits(db, user_id):
        level = st.level
        if level not in ("warn", "over"):
            continue
        start = budget.period_start(st.period, budget.today()).date().isoformat()
        from app.models import Label
        name = (db.get(Label, st.label_id).name if st.label_id else db.get(Pot, st.pot_id).name if st.pot_id
                else "Everything")
        per = {"day": "today", "week": "this week"}.get(st.period.value, "this month")
        if level == "over":
            title, body = f"Over your {name} limit", f"{_money(st.spent)} spent {per}, limit {_money(st.limit)}."
        else:
            title, body = f"{name}: {round(st.ratio * 100)}% of your limit", f"{_money(st.limit - st.spent)} left {per}."
        notify(db, user_id, "limit", title, body, "/plan", key=f"limit:{st.id}:{start}:{level}")


def friend(db: Session, user_id: int, title: str, body: str | None, key: str) -> None:
    """A linked friend added or changed a loan with this user (REQ-NOT-07)."""
    notify(db, user_id, "friend", title, body, "/loans", key=key)


def tick(db: Session, now: datetime | None = None) -> int:
    """Run by the scheduler: loans and bills due today or tomorrow, once each (REQ-NOT-08). Prunes old rows."""
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(PKT).date()
    made = 0
    for c in db.scalars(select(Commitment).where(Commitment.done.is_(False), Commitment.due_date >= today,
                                                 Commitment.due_date <= today + timedelta(days=1))):
        when = "today" if c.due_date == today else "tomorrow"
        made += notify(db, c.user_id, "due", f"{c.name} is due {when}", f"{_money(c.amount)}.", "/plan",
                       key=f"bill:{c.id}:{c.due_date.isoformat()}") is not None
    for loan in db.scalars(select(Loan).where(Loan.due_at.is_not(None))):
        due: date = loan.due_at.astimezone(PKT).date() if loan.due_at.tzinfo else loan.due_at.date()
        left = loan.principal - sum(p.amount for p in loan.payments)
        if left <= 0 or not (today <= due <= today + timedelta(days=1)):
            continue
        when = "today" if due == today else "tomorrow"
        if loan.direction == LoanDirection.lent:
            title = f"{loan.person} should pay you back {when}"
        else:
            title = f"Pay {loan.person} back {when}"
        made += notify(db, loan.user_id, "due", title, f"{_money(left)} left.", "/loans",
                       key=f"loan:{loan.id}:{due.isoformat()}") is not None
    made += digests(db, now)
    db.execute(delete(Notification).where(Notification.created_at < now - KEEP))
    db.commit()
    return made


def digests(db: Session, now: datetime | None = None) -> int:
    """Daily, weekly (Sunday) and monthly (last day) spending reviews at 9 pm, for users who want them."""
    from app.services import reports
    now = now or datetime.now(timezone.utc)
    local = now.astimezone(PKT)
    if local.hour < DIGEST_HOUR:
        return 0
    day = local.date()
    due = ["day"]
    if day.weekday() == 6:
        due.append("week")
    if (day + timedelta(days=1)).month != day.month:
        due.append("month")
    made = 0
    for user in db.scalars(select(User).where(User.digests != "")):
        wanted = set((user.digests or "").split(","))
        for period in due:
            if period not in wanted:
                continue
            start, _ = reports.bounds(period, day)
            key = f"digest:{period}:{start.isoformat()}"
            if db.scalar(select(Notification.id).where(Notification.user_id == user.id, Notification.key == key)):
                continue
            r = reports.build(db, user.id, period, day)
            if period == "day" and not (r.spent or r.money_in):
                continue  # a quiet day needs no message
            title, body = reports.headline(r, reports.free_to_spend(db, user.id))
            made += notify(db, user.id, "digest", title, body, f"/summaries?period={period}&date={start.isoformat()}",
                           key=key) is not None
    return made
