"""Ask Tally: the issues from the November QA report (free to spend, honest draft copy, guardrails)."""
import json
from datetime import date, datetime, timedelta

from app.config import Settings
from app.services import assistant
from tests.test_api import client  # noqa: F401
from tests.test_assistant import _close_sessions, _db, _uid, js, ws  # noqa: F401


def _spy(reply="", *actions):
    seen = {}
    body = json.dumps({"reply": reply, "actions": list(actions)})

    def call(messages):
        seen.setdefault("calls", []).append(messages)
        return {"choices": [{"message": {"content": body}}]}
    return call, seen


def test_free_to_spend_matches_home_once_unsorted_payments_count(ws):
    """Q1/Q10/E2: Home takes unsorted payments off Free to spend; Ask Tally must give the same number."""
    client, h, a, n, savings, everyday = ws
    uid, db = _uid(client, h), _db(client)
    client.post("/transactions", json={"account_id": n["id"], "amount": "40000", "direction": "debit",
                                       "occurred_at": "2026-11-20T06:00:00Z", "counterparty": "Rent"}, headers=h)
    home = client.get("/summary", headers=h).json()["available"]
    call, seen = _spy("")
    reply = assistant.parse(db, Settings(), uid, "x", call=js("", {"type": "ask", "question": "free"})).reply
    assert home.startswith("-")
    assert reply.startswith(f"-PKR {int(float(home[1:])):,}")    # same number, minus in front
    assert "a day" not in reply or "over" in reply                # no per-day amount from a negative number
    assistant.parse(db, Settings(), uid, "x", call=call)
    sys = seen["calls"][0][0]["content"]
    assert "BELOW ZERO" in sys and "paid out but not sorted yet" in sys
    card = assistant._cards(db, uid, assistant._context(db, uid), ["free"])[0]
    assert card["value"].startswith("-PKR") and "over" in card["note"]


def test_days_left_counts_today():
    assert assistant._days_left_in_month(date(2026, 11, 27)) == 4
    assert assistant._days_left_in_month(date(2026, 12, 31)) == 1
    assert assistant._days_left_in_month(date(2026, 2, 1)) == 28


def test_money_puts_the_minus_in_front():
    assert assistant._money(-569500) == "-PKR 5,695" and assistant._money(12050) == "PKR 120.50"


def test_draft_replies_never_claim_it_is_saved(ws):
    """R3/R6/R7/R12/E4/E7/A1/A4: a draft isn't recorded until Save, so the app's own line is used instead."""
    client, h, *_ = ws
    uid, db = _uid(client, h), _db(client)
    spend = {"type": "spend", "amount": 120, "account": "NayaPay", "pot": "Everyday"}
    for claim in ("Recorded PKR 120 chai from NayaPay under Food.", "Got it, PKR 25,000 added to your balance.",
                  "Loan recorded.", "Got it – a PKR 300 payment scheduled for tomorrow."):
        assert assistant.parse(db, Settings(), uid, "chai 120 nayapay", call=js(claim, spend)).reply is None
    ok = "Split three ways: your PKR 800 as Food."
    assert assistant.parse(db, Settings(), uid, "pizza", call=js(ok, spend)).reply == ok


def test_names_the_user_gave_that_tally_lacks_are_flagged(ws):
    """R1/E4/A3: an account or pot that doesn't exist is called out, not silently dropped."""
    client, h, *_ = ws
    uid, db = _uid(client, h), _db(client)
    p = assistant.parse(db, Settings(), uid, "spent 200 from my HBL account, mess", call=js(
        "", {"type": "spend", "amount": 200, "account": "HBL", "pot": "Mess"}))
    d = p.drafts[0]
    assert d.account_id is None and d.pot_id is None
    assert any("no account called HBL" in w and "Meezan" in w for w in d.warnings)
    assert any("no pot called Mess" in w for w in d.warnings)


def test_one_account_is_used_when_the_model_guesses_a_name(ws):
    """R2: with one account, a name the user never said doesn't make Tally ask 'Which account?'."""
    client, h, a, n, *_ = ws
    uid, db = _uid(client, h), _db(client)
    ctx = assistant._context(db, uid)
    ctx.accounts = ctx.accounts[:1]
    ctx.asked = "Paid 450 for an Uber yesterday"
    d = assistant._draft(ctx, "record_spending", {"amount": 450, "account": "Cash"})
    assert d.account_id == ctx.accounts[0].id and "account_id" not in d.missing and not d.warnings
    ctx.asked = "spent 200 from my HBL account"
    d = assistant._draft(ctx, "record_spending", {"amount": 200, "account": "HBL"})
    assert d.account_id is None and d.warnings   # the user named another account: don't quietly swap it


def test_amount_and_date_guardrails(ws):
    """E5/A1/A2/A4: future and ancient dates, minus and sub-rupee amounts get a warning."""
    client, h, *_ = ws
    uid, db = _uid(client, h), _db(client)
    ctx = assistant._context(db, uid)
    tomorrow = (datetime.now(assistant.PKT).date() + timedelta(days=1)).isoformat()
    ctx.asked = "paid 300 tomorrow"
    d = assistant._draft(ctx, "record_spending", {"amount": 300, "date": tomorrow})
    assert d.date is None and any("bill in Plan" in w for w in d.warnings)
    ctx.asked = "I lent Napoleon Bonaparte 250 rupees in 1815"
    d = assistant._draft(ctx, "record_loan", {"amount": 250, "person": "Napoleon", "direction": "lent", "date": "1815-01-01"})
    assert d.date is None and any("1815" in w for w in d.warnings)
    ctx.asked = "I spent -500 rupees on anti-chai"
    d = assistant._draft(ctx, "record_spending", {"amount": 500})
    assert any("-500" in w for w in d.warnings)
    ctx.asked = "paid 0.0001 rupees for a single atom of biryani"
    d = assistant._draft(ctx, "record_spending", {"amount": 0.0001})
    assert d.amount is None and "amount" in d.missing and any("too small" in w for w in d.warnings)


def test_repayment_with_no_open_loan_is_flagged(ws):
    """R6: 'Ali paid me back 500' when Ali owes nothing."""
    client, h, *_ = ws
    uid, db = _uid(client, h), _db(client)
    p = assistant.parse(db, Settings(), uid, "Ali paid me back 500", call=js(
        "", {"type": "repayment", "direction": "they_paid_me", "person": "Ali", "amount": 500, "account": "Meezan"}))
    assert any("Ali doesn't owe you anything" in w for w in p.drafts[0].warnings)


def test_rupee_sign_and_snapshot_jargon_are_cleaned():
    """A5/Q2."""
    assert assistant._clean("You have ₹1,055 free and a ₹ 5,695 gap", False) == "You have PKR 1,055 free and a PKR 5,695 gap"
    assert assistant._clean("I don't see a Mess pot in your current snapshot.", False) == "I don't see a Mess pot in your Tally."
    assert assistant._clean("Your balance is PKR -5,695.", False) == "Your balance is -PKR 5,695."


def test_roman_urdu_messages_get_a_roman_urdu_reply(ws):
    """Q11/A5: English by default; Roman Urdu only when the message is."""
    assert assistant._roman_urdu("food pe is mahine kitna kharcha hua")
    assert assistant._roman_urdu("bhai maine chand pe 3 plot khareede hain 50 crore mein, budget banado")
    assert not assistant._roman_urdu("Paid 450 for an Uber yesterday")
    assert not assistant._roman_urdu("lunch with Hamza kal")
    client, h, *_ = ws
    call, seen = _spy("Theek hai")
    assistant.parse(_db(client), Settings(), _uid(client, h), "food pe is mahine kitna kharcha hua", call=call)
    assert "Language for this answer: Roman Urdu" in seen["calls"][0][0]["content"]


def test_spent_on_a_label_mentions_unlabelled_spending(ws):
    """Q11: 'PKR 0 on Food' while most spending has no label needs the caveat."""
    client, h, a, n, *_ = ws
    uid, db = _uid(client, h), _db(client)
    today = datetime.now(assistant.PKT).date()
    client.post("/transactions", json={"account_id": n["id"], "amount": "650", "direction": "debit",
                                       "occurred_at": f"{today.isoformat()}T05:00:00Z", "counterparty": "Shop"}, headers=h)
    reply = assistant.parse(db, Settings(), uid, "x", call=js("", {"type": "ask", "question": "spent", "label": "Food"})).reply
    assert "PKR 650" in reply and "no label" in reply


def test_history_is_kept_short():
    hist = [{"role": "user", "content": "y" * 2000}] * 12
    out = assistant._history(hist)
    assert len(out) == 6 and all(len(m["content"]) == 600 for m in out)


def test_prompt_has_the_new_rules(ws):
    client, h, *_ = ws
    call, seen = _spy("")
    assistant.parse(_db(client), Settings(), _uid(client, h), "x", call=call)
    sys = seen["calls"][0][0]["content"]
    for rule in ("never use ₹", "spending X never saves X", "only for money", "never say", "crore (=10,000,000",
                 "Only money that has already moved", "Days left in this month"):
        assert rule in sys, rule
