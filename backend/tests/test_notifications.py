"""Notifications and Web Push (REQ-NOT-01..08). Push sending is faked except in the encryption test."""
import base64
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.config import Settings
from app.models import Notification, PushSubscription
from app.services import notify
from tests.alerts import load
from tests.test_api import client, setup_workspace, signup  # noqa: F401
from tests.test_peers import _pair

KEYS = Settings(vapid_public_key="BPub", vapid_private_key="priv")
SUB = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc123", "keys": {"p256dh": "B" + "x" * 86, "auth": "a" * 22},
       "device": "Pixel"}


@pytest.fixture()
def pushes(monkeypatch):
    """Every push that would have been sent: (endpoint, payload dict)."""
    sent, codes = [], {}
    def fake_send(sub, payload, settings):
        sent.append((sub.endpoint, json.loads(payload)))
        return codes.get(sub.endpoint, 201)
    monkeypatch.setattr(notify, "send", fake_send)
    monkeypatch.setattr(notify, "get_settings", lambda: KEYS)
    from app.config import get_settings
    from app.main import app
    app.dependency_overrides[get_settings] = lambda: KEYS
    yield sent, codes
    app.dependency_overrides.pop(get_settings, None)


_open = []


@pytest.fixture(autouse=True)
def _close_sessions(engine):  # depends on engine: closed before the schema is reset
    """Sessions opened by a test are closed after it, so Postgres can reset the schema for the next one."""
    yield
    while _open:
        _open.pop().close()


def _db(client):
    from app.db import get_db
    from app.main import app
    s = next(app.dependency_overrides[get_db]())
    _open.append(s)
    return s


def _uid(client, h):
    return client.get("/auth/me", headers=h).json()["id"]


def _list(client, h):
    return client.get("/notifications", headers=h).json()


def _askari(client, h):
    client.post("/accounts", json={"name": "Askari", "kind": "bank", "institution": "askari",
                                   "identifier": "6666", "opening_balance": "10000"}, headers=h)
    sender, subject, body = load("askari_internal_transfer")
    return client.post("/imports/email", json={"sender": sender, "subject": subject, "body": body}, headers=h).json()


def test_a_bank_alert_is_listed_and_pushed_once(client, pushes):
    sent, _ = pushes
    h = signup(client)
    assert client.post("/notifications/subscribe", json=SUB, headers=h).status_code == 201
    r = _askari(client, h)
    assert r["outcome"] == "posted"
    out = _list(client, h)
    assert out["unread"] == 1
    n = out["items"][0]
    assert (n["kind"], n["title"], n["link"]) == ("money", "Spent PKR 1,500 · OTHER PERSON", "/review")
    assert n["body"] == "Tap to choose which pot it came from."
    assert sent == [(SUB["endpoint"], {"title": n["title"], "body": n["body"], "url": "/review", "tag": "tally-money", "id": n["id"],
                                            "badge": 1})]
    _askari(client, h)  # the same alert again: a duplicate, no second notification
    assert _list(client, h)["unread"] == 1 and len(sent) == 1


def test_read_one_or_all(client, pushes):
    h = signup(client)
    uid, db = _uid(client, h), _db(client)
    a = notify.notify(db, uid, "review", "One", key="k1")
    notify.notify(db, uid, "review", "Two", key="k2")
    assert notify.notify(db, uid, "review", "Again", key="k1") is None  # same key: ignored
    db.commit()
    assert client.get("/notifications/unread", headers=h).json() == {"unread": 2}
    client.post("/notifications/read", json={"ids": [a.id]}, headers=h)
    assert client.get("/notifications/unread", headers=h).json() == {"unread": 1}
    client.post("/notifications/read", json={}, headers=h)
    assert client.get("/notifications/unread", headers=h).json() == {"unread": 0}
    other = signup(client, "other@example.com")  # someone else's ids are never touched
    assert _list(client, other) == {"unread": 0, "items": []}


def test_nothing_is_pushed_when_the_change_rolls_back(client, pushes):
    sent, _ = pushes
    h = signup(client)
    client.post("/notifications/subscribe", json=SUB, headers=h)
    uid, db = _uid(client, h), _db(client)
    notify.notify(db, uid, "review", "Never happened", key="rb")
    db.rollback()
    notify.notify(db, uid, "review", "Happened", key="ok")
    db.commit()
    assert [p["title"] for _, p in sent] == ["Happened"]
    assert [n["title"] for n in _list(client, h)["items"]] == ["Happened"]


def test_push_settings_and_dead_devices(client, pushes):
    sent, codes = pushes
    h = signup(client)
    s = client.get("/notifications/settings", headers=h).json()
    assert s["push_key"] == "BPub" and s["devices"] == 0 and all(k["push"] for k in s["kinds"])
    client.post("/notifications/subscribe", json=SUB, headers=h)
    client.post("/notifications/subscribe", json=SUB, headers=h)   # same device twice: one subscription
    assert client.get("/notifications/settings", headers=h).json()["devices"] == 1
    assert client.patch("/notifications/settings", json={"push_off": ["nonsense"]}, headers=h).status_code == 422
    s = client.patch("/notifications/settings", json={"push_off": ["money"]}, headers=h).json()
    assert [k["kind"] for k in s["kinds"] if not k["push"]] == ["money"]
    uid, db = _uid(client, h), _db(client)
    notify.notify(db, uid, "money", "Quiet", key="q")
    db.commit()
    assert sent == [] and _list(client, h)["unread"] == 1          # still in the app, just not pushed
    codes[SUB["endpoint"]] = 410                                     # the phone uninstalled the app
    notify.notify(db, uid, "review", "Gone", key="g")
    db.commit()
    assert client.get("/notifications/settings", headers=h).json()["devices"] == 0
    # unsubscribe only removes your own device
    client.post("/notifications/subscribe", json=SUB, headers=h)
    other = signup(client, "other@example.com")
    client.post("/notifications/unsubscribe", json={"endpoint": SUB["endpoint"]}, headers=other)
    assert client.get("/notifications/settings", headers=h).json()["devices"] == 1
    client.post("/notifications/unsubscribe", json={"endpoint": SUB["endpoint"]}, headers=h)
    assert client.get("/notifications/settings", headers=h).json()["devices"] == 0


def test_a_shared_browser_moves_to_whoever_signs_in(client, pushes):
    a, b = signup(client), signup(client, "b@example.com")
    client.post("/notifications/subscribe", json=SUB, headers=a)
    client.post("/notifications/subscribe", json=SUB, headers=b)
    assert client.get("/notifications/settings", headers=a).json()["devices"] == 0
    assert client.get("/notifications/settings", headers=b).json()["devices"] == 1


def test_subscribing_needs_server_keys(client):
    h = signup(client)
    assert client.post("/notifications/subscribe", json=SUB, headers=h).status_code == 503
    assert client.get("/notifications/settings", headers=h).json()["push_key"] is None
    bad = {**SUB, "endpoint": "http://evil.example/x"}
    assert client.post("/notifications/subscribe", json=bad, headers=h).status_code == 422


def test_limits_warn_at_80_percent_and_when_over_once_each(client, pushes):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    client.put("/limits", json={"pot_id": everyday["id"], "period": "month", "amount": "1000"}, headers=h)
    def spend(amount):
        t = client.post("/transactions", json={"account_id": a["id"], "amount": amount, "direction": "debit",
                                               "occurred_at": datetime.now(timezone.utc).isoformat()}, headers=h).json()["transaction"]
        r = client.post(f"/transactions/{t['id']}/assign", json={"intent": "purchase", "pot_id": everyday["id"]}, headers=h)
        assert r.status_code == 200, r.text
    spend("500")
    assert _list(client, h)["items"] == []
    spend("350")
    spend("10")
    titles = [x["title"] for x in _list(client, h)["items"]]
    assert titles == ["Everyday: 85% of your limit"]
    spend("200")
    spend("50")
    titles = [x["title"] for x in _list(client, h)["items"]]
    assert titles == ["Over your Everyday limit", "Everyday: 85% of your limit"]


def test_bills_and_loans_due_are_announced_once(client, pushes):
    h = signup(client)
    a, *_ = setup_workspace(client, h)
    today = datetime.now(timezone(timedelta(hours=5))).date()
    client.post("/commitments", json={"name": "Hostel fee", "amount": "12000", "due_date": (today + timedelta(days=1)).isoformat()}, headers=h)
    client.post("/commitments", json={"name": "Later", "amount": "1", "due_date": (today + timedelta(days=9)).isoformat()}, headers=h)
    due = datetime.combine(today, datetime.min.time(), timezone(timedelta(hours=5))) + timedelta(hours=18)
    client.post("/loans", json={"direction": "lent", "person": "Ali", "amount": "800", "due_at": due.isoformat()}, headers=h)
    paid = client.post("/loans", json={"direction": "borrowed", "person": "Sara", "amount": "100", "due_at": due.isoformat()}, headers=h).json()
    client.post(f"/loans/{paid['id']}/payments", json={"amount": "100"}, headers=h)   # settled: no reminder
    db = _db(client)
    assert notify.tick(db) == 2
    assert notify.tick(db) == 0
    titles = sorted(x["title"] for x in _list(client, h)["items"])
    assert titles == ["Ali should pay you back today", "Hostel fee is due tomorrow"]


def test_old_notifications_are_pruned(client, pushes):
    h = signup(client)
    uid, db = _uid(client, h), _db(client)
    old = notify.notify(db, uid, "review", "Old", key="old")
    db.commit()
    old.created_at = datetime.now(timezone.utc) - timedelta(days=61)
    db.commit()
    notify.tick(db)
    assert _list(client, h)["items"] == []


def test_a_friend_hears_about_a_shared_loan(client, pushes):
    a, b = signup(client, "hamza@example.com"), signup(client, "hassan@example.com")
    _pair(client, a, b)   # Hamza lent Hassan 5,000 and linked him
    titles = [x["title"] for x in _list(client, b)["items"]]
    assert titles == ["hamza added a loan: you owe them PKR 5,000"]
    client.post("/loans", json={"direction": "lent", "person": "hamza", "amount": "1000"}, headers=b)
    assert [x["title"] for x in _list(client, a)["items"]] == ["Hassan added a loan: you owe them PKR 1,000"]


def test_an_unreadable_alert_asks_for_a_look(client, pushes):
    h = signup(client)
    client.post("/accounts", json={"name": "NP", "kind": "wallet", "institution": "nayapay"}, headers=h)
    r = client.post("/imports/email", json={"sender": "service@nayapay.com", "subject": "Something new",
                                            "body": "A brand new kind of NayaPay email with no amount"}, headers=h).json()
    items = _list(client, h)["items"]
    if r["outcome"] == "review":
        assert items[0]["kind"] == "review" and items[0]["link"] == "/review"
    else:
        assert items == []   # ignored emails stay quiet


def test_deleting_the_account_removes_notifications_and_devices(client, pushes):
    h = signup(client)
    client.post("/notifications/subscribe", json=SUB, headers=h)
    uid, db = _uid(client, h), _db(client)
    notify.notify(db, uid, "review", "x", key="x")
    db.commit()
    assert client.request("DELETE", "/auth/me", json={"confirm": "DELETE"}, headers=h).status_code == 204
    db.expire_all()
    assert db.query(Notification).count() == 0 and db.query(PushSubscription).count() == 0


def test_real_web_push_is_encrypted_for_the_device():
    """pywebpush with a real VAPID key and a real browser key pair: the push service can't read it,
    the browser can (RFC 8291 aes128gcm)."""
    import http_ece
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()
    vapid = ec.generate_private_key(ec.SECP256R1())
    browser = ec.generate_private_key(ec.SECP256R1())
    auth = b"0123456789abcdef"
    got = {}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            got["body"] = self.rfile.read(int(self.headers["Content-Length"]))
            got["headers"] = {k.lower(): v for k, v in self.headers.items()}
            self.send_response(201)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        settings = Settings(vapid_private_key=b64(vapid.private_numbers().private_value.to_bytes(32, "big")),
                            vapid_public_key="x", inbox_address="tally@example.com")
        sub = PushSubscription(endpoint=f"http://127.0.0.1:{srv.server_port}/push/abc",
                               p256dh=b64(browser.public_key().public_bytes(serialization.Encoding.X962,
                                                                            serialization.PublicFormat.UncompressedPoint)),
                               auth=b64(auth))
        payload = json.dumps({"title": "Spent PKR 350", "url": "/review"}).encode()
        assert notify.send(sub, payload, settings) == 201
    finally:
        srv.shutdown()
    assert b"Spent" not in got["body"]
    assert got["headers"]["content-encoding"] == "aes128gcm" and got["headers"]["authorization"].startswith("vapid t=")
    plain = http_ece.decrypt(got["body"], private_key=browser, auth_secret=auth, version="aes128gcm")
    assert json.loads(plain) == {"title": "Spent PKR 350", "url": "/review"}


def test_a_to_do_clears_itself_once_it_is_done(client, pushes):
    """Sorting the payment is enough: nobody has to come back and mark the notification read."""
    h = signup(client)
    r = _askari(client, h)
    assert _list(client, h)["unread"] == 1
    pots = client.get("/pots", headers=h).json()
    res = client.post(f"/transactions/{r['transaction_id']}/assign", json={"intent": "purchase", "pot_id": pots[1]["id"]},
                      headers=h)
    assert res.status_code == 200, (res.json(), pots)
    assert client.get("/notifications/unread", headers=h).json() == {"unread": 0}
    assert client.get("/home", headers=h).json()["unread"] == 0
    assert _list(client, h)["items"][0]["read_at"] is not None


def test_bills_and_review_items_clear_when_done(client, pushes):
    h = signup(client)
    uid, db = _uid(client, h), _db(client)
    today = datetime.now(timezone(timedelta(hours=5))).date()
    bill = client.post("/commitments", json={"name": "Mess", "amount": "500", "due_date": today.isoformat()}, headers=h).json()
    notify.tick(db)
    from app.models import ReviewItem, ReviewReason
    item = ReviewItem(user_id=uid, reason=ReviewReason.unknown_format, detail="?")
    db.add(item)
    db.flush()
    notify.notify(db, uid, "review", "A bank alert needs a look", None, "/review", key=f"review:item:{item.id}")
    db.commit()
    assert client.get("/notifications/unread", headers=h).json() == {"unread": 2}
    client.patch(f"/commitments/{bill['id']}", json={"done": True}, headers=h)
    assert client.get("/notifications/unread", headers=h).json() == {"unread": 1}
    item.resolved = True
    db.commit()
    assert client.get("/notifications/unread", headers=h).json() == {"unread": 0}


def test_news_is_read_once_its_screen_is_seen(client, pushes):
    h = signup(client)
    uid, db = _uid(client, h), _db(client)
    notify.notify(db, uid, "friend", "Ali added a loan", None, "/loans", key="f1")
    notify.notify(db, uid, "limit", "Food: 80%", None, "/plan", key="l1")
    from app.models import ReviewItem, ReviewReason
    item = ReviewItem(user_id=uid, reason=ReviewReason.unknown_format, detail="?")
    db.add(item)
    db.flush()
    notify.notify(db, uid, "review", "Sort this", None, "/review", key=f"review:item:{item.id}")
    db.commit()
    assert client.post("/notifications/read", json={"seen": "/loans"}, headers=h).json() == {"unread": 2}
    # the whole list seen: the news is read, the to-do stays until it's done
    assert client.post("/notifications/read", json={"seen": "*"}, headers=h).json() == {"unread": 1}
    assert client.post("/notifications/read", json={"seen": "/review"}, headers=h).json() == {"unread": 1}
