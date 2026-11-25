"""Talk to the REAL model (Groq) and check the answers. Skipped unless you ask for it:

    cd backend
    TALLY_LIVE_AI=1 TALLY_GROQ_API_KEY=gsk_... pytest tests/test_assistant_live.py -s

Each case prints the question, the reply and the drafts, then checks the parts that must hold."""
import os
import re
from datetime import datetime, timedelta, timezone

import pytest

from app.config import Settings
from app.services import assistant, describe
from tests.test_api import client  # noqa: F401
from tests.test_assistant import _close_sessions, _db, _uid, ws  # noqa: F401

pytestmark = pytest.mark.skipif(not (os.environ.get("TALLY_LIVE_AI") and os.environ.get("TALLY_GROQ_API_KEY")),
                                reason="live model test: set TALLY_LIVE_AI=1 and TALLY_GROQ_API_KEY")
URDU = re.compile(r"\b(aap|ne|kiye|hai|hain|mein|kal|kharch)\b", re.I)


def _settings():
    return Settings(groq_api_key=os.environ["TALLY_GROQ_API_KEY"])


def _say(client, h, text, history=None):
    p = assistant.parse(_db(client), _settings(), _uid(client, h), text, history=history)
    print(f"\n> {text}\n< {p.reply}\n  drafts: {[ (d.kind, d.amount, d.person, d.account_id, d.missing) for d in p.drafts]}")
    return p


def _yesterday(client, h, account, amount, who):
    when = (datetime.now(timezone.utc) - timedelta(days=1)).replace(hour=8).isoformat()
    return client.post("/transactions", json={"account_id": account["id"], "amount": amount, "direction": "debit",
                                              "occurred_at": when, "counterparty": who}, headers=h).json()["transaction"]


def test_live_conversation(ws):
    client, h, a, n, savings, everyday = ws   # Meezan, NayaPay; Savings 20,000 protected; Everyday 15,000.50
    for amt, who in (("900", "Imtiaz"), ("130", "Chai dhaba")):
        t = _yesterday(client, h, a, amt, who)
        client.post(f"/transactions/{t['id']}/assign", json={"intent": "purchase", "pot_id": everyday["id"]}, headers=h)
    tr = _yesterday(client, h, a, "5000", "To NayaPay")
    client.post(f"/transactions/{tr['id']}/transfer", json={"other_account_id": n["id"]}, headers=h)

    r = _say(client, h, "Hello, can you tell me where did I spend the money I had yesterday?").reply
    assert not URDU.search(r), "English question got a Roman Urdu answer"
    assert "6,030" not in r and "5,900" not in r and "5,130" not in r, "a transfer was counted as spending"

    r = _say(client, h, "can I afford a phone for 30000").reply
    assert "Savings" in r, "should say protected Savings would cover the gap"

    r = _say(client, h, "Can I afford $5 billion things?")
    assert r.drafts == [] and r.reply

    p = _say(client, h, "paid 1500 at cheezious from meezan for 4 of us, usman and bilal will pay me back, zain was my treat")
    loans = [d for d in p.drafts if d.kind == "loan"]
    assert sorted(d.person for d in loans) == ["Bilal", "Usman"] and all(d.amount == "375.00" for d in loans)
    assert all(d.account_id == a["id"] for d in p.drafts), "every share left Meezan"
    assert sum(float(d.amount) for d in p.drafts) == 1500

    hist = [{"role": "user", "content": "paid 1500 at cheezious ..."},
            {"role": "assistant", "content": "Drafted: " + "; ".join(f"{d.kind} {d.amount} {d.person or ''}" for d in p.drafts)}]
    p2 = _say(client, h, "actually it was from nayapay", history=hist)
    assert p2.drafts and all(d.account_id == n["id"] for d in p2.drafts)

    r = _say(client, h, "kal kitna kharcha hua").reply
    assert r and "PKR" in r

    r = _say(client, h, "how am i doing this month?").reply
    assert r and "PKR" in r

    r = _say(client, h, "where did the 900 go?").reply
    assert "Imtiaz" in r or "Meezan" in r


def test_live_review_dictation(ws):
    client, h, a, n, savings, everyday = ws
    t = client.post("/transactions", json={"account_id": a["id"], "amount": "1500", "direction": "debit",
                                           "occurred_at": datetime.now(timezone.utc).isoformat(), "counterparty": "Cheezious"},
                    headers=h).json()["transaction"]
    p = describe.plan(_db(client), _settings(), _uid(client, h), t["id"],
                      "four of us ate, usman and bilal owe me their share, zain was my treat, food",
                      default_pot_id=everyday["id"])
    print("\n", p.reply, [(x.kind, x.amount, x.person) for x in p.parts])
    lent = sorted((x.person, x.amount) for x in p.parts if x.kind == "lent")
    assert lent == [("Bilal", "375.00"), ("Usman", "375.00")] and p.missing == []
