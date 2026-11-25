"""Labels (REQ-LBL-01..06), spending reviews and digests (REQ-REP-01..06), the Home bundle (NFR-PRF-04),
and Ask Tally's money questions (REQ-AI-11, -12)."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from app.config import Settings
from app.services import assistant, notify, reports
from tests.alerts import load
from tests.test_api import client, setup_workspace, signup  # noqa: F401

PKT = timezone(timedelta(hours=5))
_open = []


@pytest.fixture(autouse=True)
def _close_sessions(engine):  # closed before the schema is reset (Postgres)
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


def _labels(client, h, archived=False):
    return {x["name"]: x for x in client.get(f"/labels{'?include_archived=true' if archived else ''}", headers=h).json()}


def _spend(client, h, acct, pot, amount, who=None, when=None, label_id=None):
    when = when or datetime.now(timezone.utc)
    body = {"account_id": acct, "amount": amount, "direction": "debit", "occurred_at": when.isoformat()}
    if who:
        body["counterparty"] = who
    if label_id:
        body["label_id"] = label_id
    t = client.post("/transactions", json=body, headers=h).json()["transaction"]
    if pot:
        r = client.post(f"/transactions/{t['id']}/assign", json={"intent": "purchase", "pot_id": pot}, headers=h)
        assert r.status_code == 200, r.text
        t = r.json()
    return t


# ---------------------------------------------------------------- labels
def test_everyone_starts_with_ready_made_labels(client):
    h = signup(client)
    names = list(_labels(client, h))
    assert names[:4] == ["Food", "Groceries", "Transport", "Laundry"] and "Other" in names and len(names) == 14


def test_payee_words_give_a_label_and_a_choice_is_remembered(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    labs = _labels(client, h)
    assert _spend(client, h, a["id"], None, "450", "FOODPANDA PK")["label_id"] == labs["Food"]["id"]
    assert _spend(client, h, a["id"], None, "300", "Careem Rides")["label_id"] == labs["Transport"]["id"]
    assert _spend(client, h, a["id"], None, "80", "Ali Dhobi Wala")["label_id"] == labs["Laundry"]["id"]
    assert _spend(client, h, a["id"], None, "999", "Zed Traders")["label_id"] is None  # no clue: left for the user
    # a label chosen for an alert's payee is remembered and given to their other payments
    client.post("/accounts", json={"name": "NP", "kind": "wallet", "institution": "nayapay", "opening_balance": "5000"}, headers=h)
    sender, subject, body = load("nayapay_sent")
    client.post("/imports/email", json={"sender": sender, "subject": subject, "body": body}, headers=h)
    alert = next(x for x in client.get("/transactions?status=pending", headers=h).json() if x["source"].startswith("email"))
    r = client.put(f"/transactions/{alert['id']}/label", json={"label_id": labs["Gifts & charity"]["id"]}, headers=h)
    assert r.status_code == 200 and r.json()["label_id"] == labs["Gifts & charity"]["id"]
    db = _db(client)
    from app.models import Counterparty, Transaction
    cp = db.get(Counterparty, alert["counterparty_id"])
    assert cp.label_id == labs["Gifts & charity"]["id"]
    from app.services import labels as svc
    assert svc.guess(db, _uid(client, h), "anything", cp.id) == labs["Gifts & charity"]["id"]
    assert db.get(Transaction, alert["id"]).label_id == labs["Gifts & charity"]["id"]


def test_label_on_typed_in_payment_and_when_sorting(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    labs = _labels(client, h)
    t = _spend(client, h, a["id"], everyday["id"], "120", "Zed", label_id=labs["Studies"]["id"])
    assert t["label_id"] == labs["Studies"]["id"]
    raw = client.post("/transactions", json={"account_id": a["id"], "amount": "50", "direction": "debit",
                                             "occurred_at": datetime.now(timezone.utc).isoformat()}, headers=h).json()["transaction"]
    r = client.post(f"/transactions/{raw['id']}/assign", json={"intent": "purchase", "pot_id": everyday["id"],
                                                               "label_id": labs["Fun"]["id"]}, headers=h)
    assert r.json()["label_id"] == labs["Fun"]["id"]
    # a refused sort leaves the label alone
    big = client.post("/transactions", json={"account_id": a["id"], "amount": "99999", "direction": "debit",
                                             "occurred_at": datetime.now(timezone.utc).isoformat()}, headers=h).json()["transaction"]
    r = client.post(f"/transactions/{big['id']}/assign", json={"intent": "purchase", "pot_id": everyday["id"],
                                                               "label_id": labs["Fun"]["id"]}, headers=h)
    assert r.status_code == 400
    assert next(x for x in client.get("/transactions?status=pending", headers=h).json() if x["id"] == big["id"])["label_id"] is None


def test_make_rename_archive_and_restore_labels(client):
    h = signup(client)
    labs = _labels(client, h)
    gym = client.post("/labels", json={"name": "  Gym  "}, headers=h)
    assert gym.status_code == 201 and gym.json()["name"] == "Gym" and gym.json()["color"].startswith("#")
    assert client.post("/labels", json={"name": "gym"}, headers=h).status_code == 400          # same name, any case
    assert client.patch(f"/labels/{labs['Fun']['id']}", json={"name": "food"}, headers=h).status_code == 400
    r = client.patch(f"/labels/{labs['Fun']['id']}", json={"name": "Going out", "color": "#112233"}, headers=h).json()
    assert (r["name"], r["color"]) == ("Going out", "#112233")
    client.patch(f"/labels/{gym.json()['id']}", json={"archived": True}, headers=h)
    assert "Gym" not in _labels(client, h) and _labels(client, h, archived=True)["Gym"]["archived"]
    a, *_ = setup_workspace(client, h)
    t = _spend(client, h, a["id"], None, "10", "x")
    assert client.put(f"/transactions/{t['id']}/label", json={"label_id": gym.json()["id"]}, headers=h).status_code == 400
    assert client.post("/labels", json={"name": "GYM"}, headers=h).json()["archived"] is False   # making it again restores it
    other = signup(client, "other@example.com")
    assert client.put(f"/transactions/{t['id']}/label", json={"label_id": gym.json()["id"]}, headers=other).status_code == 404
    assert client.patch(f"/labels/{gym.json()['id']}", json={"name": "Mine"}, headers=other).status_code == 404


# ---------------------------------------------------------------- reports
def test_a_week_in_review(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    labs = _labels(client, h)
    now = datetime.now(PKT).replace(hour=12)
    monday = now - timedelta(days=now.weekday())
    _spend(client, h, a["id"], everyday["id"], "500", "Foodpanda", when=monday)
    _spend(client, h, a["id"], everyday["id"], "300", "Foodpanda", when=monday)
    _spend(client, h, a["id"], everyday["id"], "200", "Careem", when=monday)
    _spend(client, h, a["id"], None, "100", "Mystery", when=monday)                         # not sorted yet: still spent
    _spend(client, h, a["id"], everyday["id"], "400", "Foodpanda", when=monday - timedelta(days=7))   # last week
    client.post("/transactions", json={"account_id": a["id"], "amount": "1000", "direction": "credit",
                                       "occurred_at": monday.isoformat(), "counterparty": "Abu"}, headers=h)
    r = client.get(f"/reports?period=week&date={monday.date().isoformat()}", headers=h).json()
    assert (r["spent"], r["money_in"], r["unsorted"], r["count"]) == ("1100.00", "1000.00", "100.00", 4)
    assert r["net"] == "-100.00" and r["title"] == "This week" and r["start"] == monday.date().isoformat()
    by = {x["name"]: x for x in r["by_label"]}
    assert by["Food"]["amount"] == "800.00" and by["Food"]["count"] == 2 and by["Food"]["previous"] == "400.00"
    assert by["Transport"]["amount"] == "200.00" and by["No label"]["amount"] == "100.00"
    assert r["by_label"][0]["name"] == "Food" and r["by_label"][0]["color"] == labs["Food"]["color"]
    assert r["top_payees"][0] == {"name": "Foodpanda", "amount": "800.00", "count": 2}
    assert {x["name"] for x in r["by_pot"]} == {"Everyday", "Not sorted yet"}
    assert r["previous"]["spent"] == "400.00" and r["previous"]["title"] == "Last week"
    assert len(r["days"]) >= 1 and r["days"][0]["spent"] == "1100.00"
    assert r["biggest"]["amount"] == "500.00" and r["free_now"] is not None
    last = client.get(f"/reports?period=week&date={(monday - timedelta(days=3)).date().isoformat()}", headers=h).json()
    assert last["spent"] == "400.00" and last["free_now"] is None
    assert client.get("/reports?period=year", headers=h).status_code == 422
    assert client.get("/reports?period=day&date=2999-01-01", headers=h).status_code == 400


def test_transfers_reversals_and_loans_are_not_spending(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    client.post("/transfers", json={"from_account": a["id"], "to_account": n["id"], "amount": "1000"}, headers=h)
    client.post("/loans", json={"direction": "lent", "person": "Ali", "amount": "700", "account_id": a["id"],
                                "pot_id": everyday["id"]}, headers=h)
    r = client.get("/reports?period=month", headers=h).json()
    assert r["spent"] == "0.00"


def test_split_parts_count_once(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    t = client.post("/transactions", json={"account_id": a["id"], "amount": "1000", "direction": "debit",
                                           "occurred_at": datetime.now(timezone.utc).isoformat(), "counterparty": "Imtiaz"}, headers=h).json()["transaction"]
    r = client.post(f"/transactions/{t['id']}/split", json={"parts": [
        {"amount": "600", "intent": "purchase", "pot_id": everyday["id"]},
        {"amount": "400", "intent": "purchase", "pot_id": savings["id"]}], "operation_id": "split-test-1"}, headers=h)
    assert r.status_code in (200, 201), r.text
    assert client.get("/reports?period=day", headers=h).json()["spent"] == "1000.00"


# ---------------------------------------------------------------- digests
def test_digests_at_nine_pm_once_and_only_the_ones_chosen(client, monkeypatch):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    assert client.get("/auth/me", headers=h).json()["digests"] == ["week", "month"]
    assert client.patch("/auth/me", json={"digests": ["day", "week"]}, headers=h).json()["digests"] == ["day", "week"]
    assert client.patch("/auth/me", json={"digests": ["year"]}, headers=h).status_code == 422
    _spend(client, h, a["id"], everyday["id"], "350", "Foodpanda")
    db = _db(client)
    today = datetime.now(PKT).date()
    monkeypatch.setattr(reports, "today", lambda: today)
    at = lambda hour, d=today: datetime(d.year, d.month, d.day, hour, 5, tzinfo=PKT).astimezone(timezone.utc)
    assert notify.digests(db, at(20)) == 0
    sent = notify.digests(db, at(21))
    db.commit()
    assert sent == (2 if today.weekday() == 6 else 1)
    assert notify.digests(db, at(22)) == 0          # once per day
    items = client.get("/notifications", headers=h).json()["items"]
    day = next(x for x in items if x["link"].startswith("/summaries?period=day"))
    assert day["title"] == "Today: spent PKR 350" and day["body"].startswith("Food PKR 350.") and "free to spend" in day["body"]
    client.patch("/auth/me", json={"digests": []}, headers=h)
    assert notify.digests(db, at(21, today + timedelta(days=1))) == 0


def test_a_quiet_day_sends_no_daily_review(client):
    h = signup(client)
    client.patch("/auth/me", json={"digests": ["day"]}, headers=h)
    db = _db(client)
    d = datetime.now(PKT).date()
    assert notify.digests(db, datetime(d.year, d.month, d.day, 21, 30, tzinfo=PKT)) == 0


def test_headline_compares_with_the_period_before():
    r = reports.Report("week", datetime(2026, 11, 16).date(), datetime(2026, 11, 23).date(), "This week", spent=120000,
                       by_label=[{"name": "Food", "amount": 80000}, {"name": "Laundry", "amount": 40000}],
                       previous={"spent": 100000, "title": "Last week"})
    title, line = reports.headline(r, 500000)
    assert title == "This week: spent PKR 1,200"
    assert line == "Food PKR 800 · Laundry PKR 400. 20% more than last week. PKR 5,000 free to spend."


# ---------------------------------------------------------------- Home in one request
def test_home_bundle_has_everything_home_and_the_menu_need(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    _spend(client, h, a["id"], None, "100", "Foodpanda")
    r = client.get("/home", headers=h)
    assert r.status_code == 200
    d = r.json()
    assert d["user"]["email"] == "me@example.com" and d["summary"]["available"]
    assert {x["name"] for x in d["accounts"]} == {"Meezan", "NayaPay"} and len(d["pots"]) >= 4
    assert d["to_review"] == 1 and d["unread"] == 0 and d["forwarding_status"] == "not_set_up"
    assert d["week"]["spent"] == "100.00" and d["week"]["by_label"][0]["name"] == "Food"
    assert d["loans"] == {"owed_to_me": "0.00", "i_owe": "0.00"} and d["assistant"] == {"available": False, "allowed": False}
    assert len(d["labels"]) == 14
    assert client.get("/home").status_code == 401


# ---------------------------------------------------------------- Ask Tally
def js(*actions):
    body = json.dumps({"reply": "", "actions": list(actions)})
    return lambda messages: {"choices": [{"message": {"content": body}}]}


def test_ask_how_money_was_spent_and_for_the_last_ten(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    labs = _labels(client, h)
    for i in range(12):
        _spend(client, h, a["id"], everyday["id"], str(100 + i), "Foodpanda" if i % 2 else "Careem")
    db, uid = _db(client), _uid(client, h)
    ask = lambda **q: assistant.parse(db, Settings(), uid, "x", call=js({"type": "ask", **q})).reply
    out = ask(question="breakdown", period="month")
    assert out.startswith("You spent PKR 1,266 this month.") and "\nFood: PKR 636 (50%)" in out and "Transport: PKR 630" in out
    assert ask(question="spent", label="food", period="month") == "You spent PKR 636 on Food this month."
    ten = ask(question="recent", count=10).split("\n")
    assert ten[0] == "Your last 10:" and len(ten) == 11
    assert "Foodpanda · Food" in ten[1] or "Careem · Transport" in ten[1]   # then the account
    assert len(ask(question="recent", count=500).split("\n")) == 13      # at most 20; only 12 exist
    assert all("Food" in x for x in ask(question="recent", label="Food").split("\n")[1:])
    month = datetime.now(PKT).strftime("%Y-%m")
    assert ask(question="spent", period=month).startswith("You spent PKR 1,266 in")
    assert ask(question="breakdown", period="2001-01") == "Nothing spent in January 2001."
    assert ask(question="spent", period="2999-01").endswith("this month.")    # the future: falls back
    assert labs  # labels exist for the prompt


def test_a_spend_draft_carries_its_label_and_saves_it(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    labs = _labels(client, h)
    db, uid = _db(client), _uid(client, h)
    seen = {}
    def model(messages):
        seen["sys"] = messages[0]["content"]
        return js({"type": "spend", "amount": 300, "account": "meezan", "payee": "Dhobi", "pot": "everyday", "label": "laundry"})(messages)
    p = assistant.parse(db, Settings(), uid, "laundry 300", call=model)
    assert "Labels: Food, Groceries" in seen["sys"]
    d = p.drafts[0]
    assert d.label_id == labs["Laundry"]["id"] and d.missing == []
    assistant.apply(db, uid, d, "op-lbl-1")
    t = client.get("/transactions", headers=h).json()[0]
    assert t["label_id"] == labs["Laundry"]["id"] and t["counterparty"] == "Dhobi"
