"""Second interview round and the survey (SC-22): only ask when unsure (REQ-SUG-10), weekly and per-label
limits (REQ-PRT-06), repeating bills (REQ-PRT-07) and spotted ones (REQ-RCP-01 to -04), a next income date (REQ-AFF-06),
claims (REQ-LON-15) and splitting a bill with friends (REQ-REV-12)."""
from datetime import date, datetime, timedelta, timezone

import pytest

from app.models import Commitment, Counterparty, Intent, TxnStatus
from app.services import bills, budget
from tests.test_api import client, setup_workspace, signup  # noqa: F401
from tests.test_labels_reports import _close_sessions, _db, _labels, _spend  # noqa: F401
from tests.test_notifications import _askari, _list, pushes  # noqa: F401

NOW = datetime.now(timezone.utc)


# ---------------------------------------------------------------- only ask when unsure (REQ-SUG-10)
def test_unsure_mode_sorts_a_payee_the_way_you_always_do_at_once(client, pushes):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    for d in (3, 2):
        _spend(client, h, a["id"], everyday["id"], "200", "OTHER PERSON", NOW - timedelta(days=d))
    assert client.patch("/auth/me", json={"sort_mode": "unsure"}, headers=h).json()["sort_mode"] == "unsure"
    r = _askari(client, h)   # PKR 1,500 to OTHER PERSON arrives by email
    t = client.get("/transactions", headers=h).json()
    t = next(x for x in t if x["id"] == r["transaction_id"])
    assert t["status"] == "assigned" and t["pot_id"] == everyday["id"] and t["auto_sorted"] is True
    note = _list(client, h)["items"][0]
    assert note["body"] == "Sorted into Everyday like last time. Tap to change."


def test_unsure_mode_asks_when_the_payee_went_different_ways_or_once(client, pushes):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    _spend(client, h, a["id"], everyday["id"], "200", "OTHER PERSON", NOW - timedelta(days=3))   # only once
    client.patch("/auth/me", json={"sort_mode": "unsure"}, headers=h)
    r = _askari(client, h)
    t = next(x for x in client.get("/transactions", headers=h).json() if x["id"] == r["transaction_id"])
    assert t["status"] == "pending"
    assert _list(client, h)["items"][0]["body"] == "Tap to choose which pot it came from."


def test_ask_mode_still_never_sorts(client, pushes):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    for d in (3, 2):
        _spend(client, h, a["id"], everyday["id"], "200", "OTHER PERSON", NOW - timedelta(days=d))
    r = _askari(client, h)
    t = next(x for x in client.get("/transactions", headers=h).json() if x["id"] == r["transaction_id"])
    assert t["status"] == "pending"


# ---------------------------------------------------------------- limits per label and per week (REQ-PRT-06)
def test_a_weekly_limit_on_a_label(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    food = _labels(client, h)["Food"]["id"]
    r = client.put("/limits", json={"label_id": food, "period": "week", "amount": "1000"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["label_id"] == food and r.json()["spent"] == "0.00"
    monday = budget.today() - timedelta(days=budget.today().weekday())
    at = datetime.combine(monday, datetime.min.time()).replace(hour=12, tzinfo=timezone(timedelta(hours=5)))
    _spend(client, h, a["id"], everyday["id"], "450", "FOODPANDA PK", at)          # Food, this week
    _spend(client, h, a["id"], everyday["id"], "300", "Careem Rides", at)          # Transport: not counted
    _spend(client, h, a["id"], everyday["id"], "700", "Foodpanda", at - timedelta(days=7))   # last week
    lim = next(x for x in client.get("/limits", headers=h).json() if x["label_id"] == food)
    assert lim["spent"] == "450.00" and lim["level"] == "ok"
    p = client.get(f"/preview/spend?pot_id={everyday['id']}&amount=400&label_id={food}", headers=h).json()
    assert [x["level"] for x in p["limits_after"] if x["label_id"] == food] == ["warn"]
    p = client.get(f"/preview/spend?pot_id={everyday['id']}&amount=400", headers=h).json()
    assert all(x["label_id"] is None for x in p["limits_after"])   # no label: label limits not shown


def test_a_limit_is_for_a_pot_or_a_label_and_labels_are_private(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    food = _labels(client, h)["Food"]["id"]
    both = client.put("/limits", json={"label_id": food, "pot_id": everyday["id"], "period": "month", "amount": "10"}, headers=h)
    assert both.status_code == 400
    other = signup(client, "o@example.com")
    assert client.put("/limits", json={"label_id": food, "period": "month", "amount": "10"}, headers=other).status_code == 404
    # one limit per label and period: setting it again changes it
    client.put("/limits", json={"label_id": food, "period": "week", "amount": "100"}, headers=h)
    client.put("/limits", json={"label_id": food, "period": "week", "amount": "200"}, headers=h)
    assert [x["limit"] for x in client.get("/limits", headers=h).json() if x["label_id"] == food] == ["200.00"]


def test_week_starts_on_monday():
    from app.models import LimitPeriod
    from app.services.budget import PKT
    wed = date(2026, 11, 18)
    assert budget.period_start(LimitPeriod.week, wed).astimezone(PKT).date() == date(2026, 11, 16)


# ---------------------------------------------------------------- next income date (REQ-AFF-06)
def test_next_income_date_wins_over_payday_until_it_passes(client):
    h = signup(client)
    soon = budget.today() + timedelta(days=40)
    me = client.patch("/auth/me", json={"income_day": 5, "next_income_on": soon.isoformat()}, headers=h).json()
    assert me["next_income_on"] == soon.isoformat() and me["income_day"] == 5
    u = type("U", (), {"income_day": 5, "next_income_on": soon})
    assert budget.next_income(u) == soon
    assert budget.next_income(u, on=soon) .day == 5                 # once it has come, back to payday
    assert client.patch("/auth/me", json={"next_income_on": None}, headers=h).json()["next_income_on"] is None
    assert client.patch("/auth/me", json={"income_day": 7}, headers=h).json()["next_income_on"] is None
    bad = client.patch("/auth/me", json={"next_income_on": budget.today().isoformat()}, headers=h)
    assert bad.status_code == 400


def test_payday_on_the_31st_falls_on_the_last_day():
    u = type("U", (), {"income_day": 31, "next_income_on": None})
    assert budget.next_income(u, on=date(2026, 2, 3)) == date(2026, 2, 28)
    assert budget.next_income(u, on=date(2026, 12, 31)) == date(2027, 1, 31)


# ---------------------------------------------------------------- claims (REQ-LON-15)
def test_a_payment_for_the_society_is_a_claim_not_spending(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    t = client.post("/transactions", json={"account_id": a["id"], "amount": "3000", "direction": "debit",
                                           "occurred_at": NOW.isoformat(), "counterparty": "Print Shop"}, headers=h).json()["transaction"]
    r = client.post(f"/transactions/{t['id']}/loan", json={"action": "lend", "pot_id": everyday["id"],
                                                           "person": "Tech Society", "kind": "claim"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["loan"]["kind"] == "claim" and r.json()["loan"]["person"] == "Tech Society"
    rep = client.get("/reports?period=week", headers=h).json()
    assert rep["spent"] == "0.00"
    loans = client.get("/loans", headers=h).json()["loans"]
    assert [x["kind"] for x in loans] == ["claim"]
    # and directly on the Loans page
    c = client.post("/loans", json={"direction": "lent", "person": "Dept", "amount": "500", "kind": "claim"}, headers=h).json()
    assert c["kind"] == "claim"
    b = client.post("/loans", json={"direction": "borrowed", "person": "Dept", "amount": "500", "kind": "claim"}, headers=h).json()
    assert b["kind"] == "loan"    # only money you paid out can be claimed back


# ---------------------------------------------------------------- split with friends (REQ-REV-12)
def test_split_a_bill_with_friends_lends_their_shares(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    t = client.post("/transactions", json={"account_id": a["id"], "amount": "3000", "direction": "debit",
                                           "occurred_at": NOW.isoformat(), "counterparty": "Savour Foods"}, headers=h).json()["transaction"]
    parts = [{"amount": "1000", "intent": "purchase", "pot_id": everyday["id"]},
             {"amount": "1000", "intent": "loan_given", "pot_id": everyday["id"], "person": "Ali"},
             {"amount": "1000", "intent": "loan_given", "pot_id": everyday["id"], "person": "sara "}]
    r = client.post(f"/transactions/{t['id']}/split", json={"parts": parts}, headers=h)
    assert r.status_code == 200, r.text
    loans = client.get("/loans", headers=h).json()["loans"]
    assert sorted((x["person"], x["amount"], x["direction"]) for x in loans) == [("Ali", "1000.00", "lent"), ("sara", "1000.00", "lent")]
    assert all(x["note"] == "Share of Savour Foods" for x in loans)
    assert client.get("/reports?period=week", headers=h).json()["spent"] == "1000.00"
    # undoing the split removes the friends' loans
    assert client.post(f"/transactions/{t['id']}/unassign", headers=h).status_code == 200
    assert client.get("/loans", headers=h).json()["loans"] == []


def test_money_in_cant_be_lent_in_a_part(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    t = client.post("/transactions", json={"account_id": a["id"], "amount": "3000", "direction": "credit",
                                           "occurred_at": NOW.isoformat()}, headers=h).json()["transaction"]
    parts = [{"amount": "1000", "intent": "income", "pot_id": everyday["id"]},
             {"amount": "2000", "intent": "loan_repayment", "pot_id": everyday["id"], "person": "Ali"}]
    assert client.post(f"/transactions/{t['id']}/split", json={"parts": parts}, headers=h).status_code == 400


# ---------------------------------------------------------------- bills (REQ-PRT-07, REQ-RCP-01 to -04)
def test_a_repeating_bill_adds_the_next_one_when_paid(client):
    h = signup(client)
    c = client.post("/commitments", json={"name": "Netflix", "amount": "1100", "due_date": "2026-01-31", "repeat": "month"},
                    headers=h).json()
    assert c["repeat"] == "month"
    client.patch(f"/commitments/{c['id']}", json={"done": True}, headers=h)
    client.patch(f"/commitments/{c['id']}", json={"done": False}, headers=h)
    client.patch(f"/commitments/{c['id']}", json={"done": True}, headers=h)      # ticked twice: still one next bill
    open_ = client.get("/commitments", headers=h).json()
    assert [(x["name"], x["due_date"], x["repeat"]) for x in open_] == [("Netflix", "2026-02-28", "month")]
    y = client.post("/commitments", json={"name": "Domain", "amount": "3000", "due_date": "2026-03-10", "repeat": "year"}, headers=h).json()
    client.patch(f"/commitments/{y['id']}", json={"done": True}, headers=h)
    assert any(x["name"] == "Domain" and x["due_date"] == "2027-03-10" for x in client.get("/commitments", headers=h).json())
    once = client.post("/commitments", json={"name": "Trip", "amount": "3000", "due_date": "2026-03-10"}, headers=h).json()
    client.patch(f"/commitments/{once['id']}", json={"done": True}, headers=h)
    assert not any(x["name"] == "Trip" for x in client.get("/commitments", headers=h).json())


def _months_ago(n, day=10):
    t = budget.today()
    d = bills.add_months(t.replace(day=1), -n, day)
    return datetime.combine(d, datetime.min.time()).replace(hour=12, tzinfo=timezone(timedelta(hours=5)))


def test_monthly_payments_to_the_same_payee_are_spotted_as_a_bill(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    for m, amt in ((3, "1100"), (2, "1100"), (1, "1150")):
        _spend(client, h, a["id"], everyday["id"], amt, "Netflix.com", _months_ago(m))
    for m, amt in ((3, "450"), (2, "2600"), (1, "900")):          # same payee, amounts all over: not a bill
        _spend(client, h, a["id"], everyday["id"], amt, "Foodpanda", _months_ago(m))
    _spend(client, h, a["id"], everyday["id"], "500", "Once Only", _months_ago(1))
    spotted = client.get("/commitments/spotted", headers=h).json()
    assert [(x["name"], x["amount"], x["months"]) for x in spotted] == [("Netflix.com", "1150.00", 3)]
    assert spotted[0]["next_due"] >= budget.today().isoformat() and spotted[0]["pot_id"] == everyday["id"]
    # added as a bill: no longer offered
    client.post("/commitments", json={"name": "Netflix.com", "amount": "1150", "due_date": spotted[0]["next_due"], "repeat": "month"}, headers=h)
    assert client.get("/commitments/spotted", headers=h).json() == []


def test_not_a_bill_stops_it_being_offered_and_is_private(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    for m in (2, 1):
        _spend(client, h, a["id"], everyday["id"], "800", "Gym", _months_ago(m))
    [s] = client.get("/commitments/spotted", headers=h).json()
    other = signup(client, "o@example.com")
    assert client.post("/commitments/spotted/dismiss", json={"key": s["key"]}, headers=other).status_code == 404
    assert client.post("/commitments/spotted/dismiss", json={"key": s["key"]}, headers=h).status_code == 204
    assert client.get("/commitments/spotted", headers=h).json() == []


def test_add_months_keeps_the_end_of_month():
    assert bills.add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert bills.add_months(date(2026, 12, 15), 1) == date(2027, 1, 15)
    assert bills.add_months(date(2024, 2, 29), 12) == date(2025, 2, 28)
