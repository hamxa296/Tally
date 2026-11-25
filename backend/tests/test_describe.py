"""Review: describe one payment in your own words and Tally sorts it. A fake model stands in for Groq."""
import json

from app.config import Settings
from app.services import describe
from tests.test_assistant import _close_sessions, _db, _uid, ws  # noqa: F401
from tests.test_api import client  # noqa: F401


def says(*parts, reply=""):
    return lambda messages: {"choices": [{"message": {"content": json.dumps({"reply": reply, "parts": list(parts)})}}]}


def _pending(client, h, account, amount="2000", direction="debit", who="Cheezious"):
    return client.post("/transactions", json={"account_id": account["id"], "amount": amount, "direction": direction,
                                              "occurred_at": "2026-11-21T06:00:00Z", "counterparty": who},
                       headers=h).json()["transaction"]


def _labels(client, h):
    return {x["name"]: x["id"] for x in client.get("/labels", headers=h).json()}


def test_amounts_always_add_up():
    f = describe._split_amounts
    assert f(200000, [{"share": 0.5}, {"share": 0.5}]) == [100000, 100000]
    assert f(200000, [{"share": 0.3333}, {"share": 0.3333}, {"share": 0.3333}]) == [66660, 66660, 66680]
    assert f(200000, [{"amount": 1500}, {}]) == [150000, 50000]
    assert f(200000, [{}, {}, {}]) == [66666, 66666, 66668]
    assert f(200000, [{"amount": 5000}]) == [200000]               # one part is always the whole payment
    assert f(200000, [{"amount": 1500}, {"amount": 900}]) is None   # the user's numbers don't fit


def test_lunch_split_with_a_friend_is_planned_and_applied_in_one_go(ws):
    client, h, a, n, savings, everyday = ws
    t = _pending(client, h, a)
    db = _db(client)
    p = describe.plan(db, Settings(), _uid(client, h), t["id"], "lunch with ali, 50/50, he owes me, food",
                      call=says({"type": "spend", "share": 0.5, "label": "food", "pot": "everyday"},
                                {"type": "lent", "share": 0.5, "person": "ali"}))
    assert p.missing == []
    mine, ali = p.parts
    assert (mine.kind, mine.amount, mine.pot_id, mine.label_id) == ("spend", "1000.00", everyday["id"], _labels(client, h)["Food"])
    assert (ali.kind, ali.amount, ali.person, ali.pot_id) == ("lent", "1000.00", "ali", everyday["id"])  # same pot paid
    assert "lent to ali" in ali.text and "owes you" in ali.text
    r = client.post(f"/assistant/describe/{t['id']}/apply",
                    json={"parts": [vars(x) for x in p.parts], "operation_id": "op-describe-1"}, headers=h)
    assert r.status_code == 200, r.text
    loans = client.get("/loans", headers=h).json()["loans"]
    assert [(l["person"], l["amount"]) for l in loans] == [("ali", "1000.00")]
    parent = next(x for x in client.get("/transactions", headers=h).json() if x["id"] == t["id"])
    assert parent["status"] == "assigned" and len(parent["parts"]) == 2


def test_a_single_spend_takes_the_card_pot_when_the_words_name_none(ws):
    client, h, a, n, savings, everyday = ws
    t = _pending(client, h, a, amount="300", who="Laundry man")
    p = describe.plan(_db(client), Settings(), _uid(client, h), t["id"], "laundry", default_pot_id=everyday["id"],
                      call=says({"type": "spend", "label": "Laundry"}))
    assert p.parts[0].pot_id == everyday["id"] and p.parts[0].label_id == _labels(client, h)["Laundry"]
    r = client.post(f"/assistant/describe/{t['id']}/apply", json={"parts": [vars(x) for x in p.parts]}, headers=h)
    assert r.status_code == 200
    got = next(x for x in client.get("/transactions", headers=h).json() if x["id"] == t["id"])
    assert got["pot_id"] == everyday["id"] and got["intent"] == "purchase" and got["label_id"] == _labels(client, h)["Laundry"]


def test_missing_pot_is_flagged_and_filled_at_confirm(ws):
    client, h, a, n, savings, everyday = ws
    t = _pending(client, h, a, amount="250")
    p = describe.plan(_db(client), Settings(), _uid(client, h), t["id"], "snacks",
                      call=says({"type": "spend", "pot": "nowhere"}))
    assert p.missing == ["pot"] and p.parts[0].pot_id is None
    body = {"parts": [vars(x) for x in p.parts]}
    assert client.post(f"/assistant/describe/{t['id']}/apply", json=body, headers=h).status_code == 400
    body["pot_id"] = everyday["id"]
    assert client.post(f"/assistant/describe/{t['id']}/apply", json=body, headers=h).status_code == 200


def test_wrong_direction_and_nonsense_are_dropped(ws):
    client, h, a, *_ = ws
    t = _pending(client, h, a)
    p = describe.plan(_db(client), Settings(), _uid(client, h), t["id"], "x",
                      call=says({"type": "income"}, {"type": "delete_all"}))   # money out can't be income
    assert p.parts == [] and p.missing == ["parts"] and p.reply
    broken = lambda m: {"choices": [{"message": {"content": "{nope"}}]}
    assert describe.plan(_db(client), Settings(), _uid(client, h), t["id"], "x", call=broken).parts == []


def test_a_repayment_finds_the_open_loan(ws):
    client, h, a, n, savings, everyday = ws
    lent = _pending(client, h, a, amount="1000", who="Usman")
    client.post(f"/transactions/{lent['id']}/loan", json={"action": "lend", "pot_id": everyday["id"], "person": "Usman"}, headers=h)
    back = _pending(client, h, a, amount="600", direction="credit", who="USMAN KHAN")
    p = describe.plan(_db(client), Settings(), _uid(client, h), back["id"], "usman paid me back",
                      call=says({"type": "repayment", "person": "usman"}))
    assert p.missing == [] and p.parts[0].loan_id is not None and "paid you back" in p.parts[0].text
    r = client.post(f"/assistant/describe/{back['id']}/apply", json={"parts": [vars(x) for x in p.parts]}, headers=h)
    assert r.status_code == 200, r.text
    loan = client.get("/loans", headers=h).json()["loans"][0]
    assert loan["outstanding"] == "400.00"


def test_parts_must_add_up_when_confirmed(ws):
    client, h, a, n, savings, everyday = ws
    t = _pending(client, h, a)
    bad = [{"kind": "spend", "amount": "500.00", "pot_id": everyday["id"]}]
    r = client.post(f"/assistant/describe/{t['id']}/apply", json={"parts": bad}, headers=h)
    assert r.status_code == 400 and "add up" in r.text


def test_describe_needs_ai_help_turned_on(client):
    from tests.test_api import signup
    h = signup(client, "nobot@example.com")
    r = client.post("/assistant/describe/1", json={"text": "lunch"}, headers=h)
    assert r.status_code == 403
