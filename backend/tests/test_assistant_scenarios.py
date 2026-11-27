"""Ask Tally and Review dictation, whole scenarios: the model's answer is scripted (as the real model is
asked to answer), everything after it is real: matching, drafts, confirming, ledger, loans, people."""
import json

from app.config import Settings
from app.services import assistant, describe
from tests.test_api import client  # noqa: F401
from tests.test_assistant import _close_sessions, _db, _uid, js, ws  # noqa: F401


def _balances(client, h):
    return {a["name"]: a["balance"] for a in client.get("/accounts", headers=h).json()}


def _loans(client, h):
    return sorted((l["person"], l["amount"], l["direction"]) for l in client.get("/loans", headers=h).json()["loans"])


def _apply(client, h, drafts, op="op-scenario-1"):
    body = {"drafts": [assistant.draft_dict(d) for d in drafts], "operation_id": op}
    return client.post("/assistant/apply", json=body, headers=h).json()


def test_1500_for_four_people_two_pay_back_one_is_a_treat(ws):
    """'1500 cheezious meezan se, 4 log the, usman aur bilal denge, zain meri treat'"""
    client, h, a, n, savings, everyday = ws
    before = _balances(client, h)["Meezan"]
    model = js("PKR 375 each.",
               {"type": "spend", "amount": 750, "account": "Meezan", "payee": "Cheezious", "label": "Food", "pot": "Everyday"},
               {"type": "loan", "direction": "lent", "person": "Usman", "amount": 375, "account": "Meezan", "pot": "Everyday"},
               {"type": "loan", "direction": "lent", "person": "Bilal", "amount": 375, "account": "Meezan", "pot": "Everyday"})
    p = assistant.parse(_db(client), Settings(), _uid(client, h), "1500 cheezious ...", call=model)
    assert [d.kind for d in p.drafts] == ["spend", "loan", "loan"] and all(not d.missing for d in p.drafts)
    r = _apply(client, h, p.drafts)
    assert r["failed"] == [] and len(r["done"]) == 3
    assert float(_balances(client, h)["Meezan"]) == float(before) - 1500   # the whole bill left the account
    assert _loans(client, h) == [("Bilal", "375.00", "lent"), ("Usman", "375.00", "lent")]
    people = {x["name"] for x in client.get("/people", headers=h).json()}
    assert {"Usman", "Bilal"} <= people   # new people, created on the spot (one-sided: not on Tally)


def test_a_known_friend_keeps_their_saved_spelling(ws):
    client, h, a, n, savings, everyday = ws
    first = assistant.parse(_db(client), Settings(), _uid(client, h), "x", call=js("",
        {"type": "loan", "direction": "lent", "person": "Muhammad Usman", "amount": 200}))
    _apply(client, h, first.drafts, "op-scenario-2")
    again = assistant.parse(_db(client), Settings(), _uid(client, h), "x", call=js("",
        {"type": "loan", "direction": "lent", "person": "usman", "amount": 100}))
    assert again.drafts[0].person == "Muhammad Usman"


def test_review_dictation_splits_1500_four_ways_with_new_people(ws):
    client, h, a, n, savings, everyday = ws
    t = client.post("/transactions", json={"account_id": a["id"], "amount": "1500", "direction": "debit",
                                           "occurred_at": "2026-11-21T06:00:00Z", "counterparty": "Cheezious"},
                    headers=h).json()["transaction"]
    p = describe.plan(_db(client), Settings(), _uid(client, h), t["id"],
                      "4 of us, usman and bilal will pay me back, zain was my treat, food",
                      default_pot_id=everyday["id"],
                      call=lambda m: {"choices": [{"message": {"content": json.dumps({"reply": "", "parts": [
                          {"type": "spend", "share": 0.5, "label": "Food"},
                          {"type": "lent", "share": 0.25, "person": "Usman"},
                          {"type": "lent", "share": 0.25, "person": "Bilal"}]})}}]})
    assert p.missing == [] and [x.amount for x in p.parts] == ["750.00", "375.00", "375.00"]
    r = client.post(f"/assistant/describe/{t['id']}/apply", json={"parts": [vars(x) for x in p.parts]}, headers=h)
    assert r.status_code == 200, r.text
    assert _loans(client, h) == [("Bilal", "375.00", "lent"), ("Usman", "375.00", "lent")]


def test_afford_edge_cases(ws):
    client, h, a, n, savings, everyday = ws
    db, uid = _db(client), _uid(client, h)
    ask = lambda **q: assistant.parse(db, Settings(), uid, "x", call=js("", {"type": "ask", "question": "afford", **q})).reply
    assert ask(amount=0) == "How much is it?" and ask(amount=-50) == "How much is it?" and ask() == "How much is it?"
    free = assistant._free(db, uid, assistant._context(db, uid), assistant.ledger.balances(db, uid)) / 100
    assert ask(amount=free).startswith("Yes.") and "after this, PKR 0" in ask(amount=free)
    assert ask(amount=free + 1).startswith("Only by using protected money")
    assert ask(amount=10**12).startswith("How much is it?") or ask(amount=10**9).startswith("No. Even with")
    assert ask(amount=100, pot="Everyday").startswith("Yes. Everyday has")
    assert ask(amount=10**6, pot="Everyday").startswith("Not from Everyday")


def test_transfers_are_not_spending_in_what_the_model_sees(ws):
    client, h, a, n, savings, everyday = ws
    t = client.post("/transactions", json={"account_id": a["id"], "amount": "5000", "direction": "debit",
                                           "occurred_at": "2026-11-21T06:00:00Z", "counterparty": "To NayaPay"},
                    headers=h).json()["transaction"]
    client.post(f"/transactions/{t['id']}/transfer", json={"other_account_id": n["id"]}, headers=h)
    seen = {}
    def spy(m):
        seen.setdefault("sys", m[0]["content"])
        return {"choices": [{"message": {"content": json.dumps({"reply": "", "actions": [
            {"type": "ask", "question": "find", "amount": 5000, "direction": "out"}]})}}]}
    p = assistant.parse(_db(client), Settings(), _uid(client, h), "where did 5000 go", call=spy)
    assert "transfer between own accounts, NOT spending" in seen["sys"]
    assert "spending PKR 0" in p.reply and "transfers/loans out (not spending) PKR 5,000" in p.reply


def test_a_correction_replaces_the_whole_list(ws):
    client, h, *_ = ws
    db, uid = _db(client), _uid(client, h)
    p1 = assistant.parse(db, Settings(), uid, "chai 120 meezan", call=js("",
        {"type": "spend", "amount": 120, "account": "Meezan", "pot": "Everyday"}))
    hist = [{"role": "user", "content": "chai 120 meezan"}, {"role": "assistant", "content": "Drafted: Spent PKR 120"}]
    p2 = assistant.parse(db, Settings(), uid, "actually nayapay", history=hist, call=js("",
        {"type": "spend", "amount": 120, "account": "NayaPay", "pot": "Everyday"}))
    assert p1.drafts[0].account_id != p2.drafts[0].account_id and len(p2.drafts) == 1


def test_small_talk_and_nonsense_get_a_reply_not_an_error(ws):
    client, h, *_ = ws
    db, uid = _db(client), _uid(client, h)
    p = assistant.parse(db, Settings(), uid, "hi", call=js("Hi! Ask me about your money or tell me what you spent."))
    assert p.drafts == [] and p.reply.startswith("Hi!")
    empty = assistant.parse(db, Settings(), uid, "asdf", call=lambda m: {"choices": [{"message": {"content": ""}}]})
    assert empty.reply.startswith("I didn't catch")


def test_whole_bill_as_spend_plus_loans_is_not_charged_twice(ws):
    """The real model once drafted spend 1500 + two loans of 375 for a 1500 bill."""
    client, h, a, n, savings, everyday = ws
    before = _balances(client, h)["Meezan"]
    p = assistant.parse(_db(client), Settings(), _uid(client, h),
                        "paid 1500 at cheezious from meezan for 4 of us, usman and bilal will pay me back, zain was my treat",
                        call=js("",
        {"type": "spend", "amount": 1500, "account": "Meezan", "payee": "Cheezious", "pot": "Everyday"},
        {"type": "loan", "direction": "lent", "person": "Usman", "amount": 375, "account": "Meezan"},
        {"type": "loan", "direction": "lent", "person": "Bilal", "amount": 375, "account": "Meezan"}))
    assert [d.amount for d in p.drafts] == ["750.00", "375.00", "375.00"]
    assert all(d.pot_id == everyday["id"] and not d.missing for d in p.drafts)
    assert _apply(client, h, p.drafts, "op-scenario-twice")["failed"] == []
    assert float(_balances(client, h)["Meezan"]) == float(before) - 1500


def test_review_dictation_treat_share_goes_to_the_users_spend(ws):
    client, h, a, n, savings, everyday = ws
    t = client.post("/transactions", json={"account_id": a["id"], "amount": "1500", "direction": "debit",
                                           "occurred_at": "2026-11-21T06:00:00Z", "counterparty": "Cheezious"},
                    headers=h).json()["transaction"]
    for spend in ({"share": 0.25}, {"amount": 1500}):   # forgot the treat / gave the whole bill
        p = describe.plan(_db(client), Settings(), _uid(client, h), t["id"], "four of us, usman and bilal owe me, zain my treat",
                          default_pot_id=everyday["id"],
                          call=lambda m: {"choices": [{"message": {"content": json.dumps({"reply": "", "parts": [
                              {"type": "spend", **spend},
                              {"type": "lent", "share": 0.25, "person": "Usman"},
                              {"type": "lent", "share": 0.25, "person": "Bilal"}]})}}]})
        assert p.missing == [] and [x.amount for x in p.parts] == ["750.00", "375.00", "375.00"], spend


def test_paying_from_another_account_than_the_pot_is_kept_in_reminds_to_move_cash(ws):
    """'120 nayapay se, mess se': Everyday is kept in Meezan, so Meezan owes NayaPay 120."""
    client, h, a, n, savings, everyday = ws
    p = assistant.parse(_db(client), Settings(), _uid(client, h), "chai 120 from nayapay, everyday", call=js("",
        {"type": "spend", "amount": 120, "account": "NayaPay", "payee": "Chai", "pot": "Everyday"}))
    assert p.drafts[0].warnings == ["Everyday is kept in Meezan, so move PKR 120 from Meezan to NayaPay to match. "
                                    "Tally will add it to your to-dos."]
    assert _apply(client, h, p.drafts, "op-cash-follows")["failed"] == []
    moves = client.get("/moves", headers=h).json()
    assert [(m["from_account_id"], m["to_account_id"], m["amount"]) for m in moves] == [(a["id"], n["id"], "120.00")]
    same = assistant.parse(_db(client), Settings(), _uid(client, h), "x", call=js("",
        {"type": "spend", "amount": 120, "account": "Meezan", "pot": "Everyday"}))
    assert same.drafts[0].warnings == []


def test_stat_cards_come_from_the_records_not_the_model(ws):
    client, h, a, n, savings, everyday = ws
    body = json.dumps({"reply": "You're doing fine.", "actions": [], "show": ["month", "pots", "bogus", "pots", "loans"]})
    p = assistant.parse(_db(client), Settings(), _uid(client, h), "how am i doing",
                        call=lambda m: {"choices": [{"message": {"content": body}}]})
    assert [c["title"] for c in p.cards][:1] and [c["kind"] for c in p.cards] == ["bars", "bars", "list"]
    pots = p.cards[1]
    assert pots["link"] == "/pots" and {r["label"]: r["amount"] for r in pots["rows"]}["Savings"] == "PKR 20,000"
    assert p.cards[2]["note"] == "Nobody owes anybody."
    r = client.post("/assistant/parse", json={"text": "how am i doing"}, headers=h)
    assert r.status_code in (200, 503)   # no key in tests: the route is still shaped right
    none = assistant.parse(_db(client), Settings(), _uid(client, h), "hi", call=js("Hi!"))
    assert none.cards == []
