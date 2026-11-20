"""Ask Tally (REQ-AI-01..06). A fake model stands in for Groq; everything after the model is real."""
import json
import urllib.error

import pytest

from app.config import Settings
from app.models import Loan
from app.services import assistant
from tests.test_api import client, setup_workspace, signup  # noqa: F401


def fake(*calls, content=None):
    """A model response that makes these tool calls."""
    tcs = [{"id": f"c{i}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
           for i, (n, a) in enumerate(calls)]
    return lambda messages: {"choices": [{"message": {"content": content, "tool_calls": tcs}}]}


@pytest.fixture()
def ws(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)   # Meezan, NayaPay; Savings (protected), Everyday
    client.patch("/auth/me", json={"llm_opt_in": True}, headers=h)
    return client, h, a, n, savings, everyday


def _db(client):
    from app.db import get_db
    from app.main import app
    return next(app.dependency_overrides[get_db]())


def _uid(client, h):
    return client.get("/auth/me", headers=h).json()["id"]


def test_names_are_matched_loosely_and_gaps_are_flagged(ws):
    client, h, a, n, savings, everyday = ws
    db = _db(client)
    p = assistant.parse(db, Settings(), _uid(client, h), "x", call=fake(
        ("record_spending", {"amount": 300, "account": "nayapay", "payee": "Chai dhaba", "pot": "everyday"}),
        ("record_spending", {"amount": 120, "account": "naya", "pot": "Snacks"}),
    ))
    d1, d2 = p.drafts
    assert (d1.kind, d1.amount, d1.account_id, d1.pot_id, d1.missing) == ("spend", "300.00", n["id"], everyday["id"], [])
    assert d2.account_id == n["id"] and d2.pot_id is None and d2.missing == ["pot_id"]  # no such pot: user picks


def test_invented_or_malformed_calls_are_dropped(ws):
    client, h, *_ = ws
    db = _db(client)
    bad = lambda m: {"choices": [{"message": {"tool_calls": [
        {"function": {"name": "sort_pending", "arguments": json.dumps({"transaction_id": 999, "pot": "Everyday"})}},
        {"function": {"name": "delete_everything", "arguments": "{}"}},
        {"function": {"name": "record_spending", "arguments": "not json"}},
        {"function": {"name": "record_spending", "arguments": json.dumps({"amount": -5})}},
    ]}}]}
    p = assistant.parse(db, Settings(), _uid(client, h), "x", call=bad)
    assert len(p.drafts) == 1 and p.drafts[0].amount is None and "amount" in p.drafts[0].missing


def test_prompt_carries_names_only(ws):
    client, h, a, *_ = ws
    seen = {}
    def spy(messages):
        seen["sys"] = messages[0]["content"]
        return {"choices": [{"message": {"content": "ok"}}]}
    client.patch(f"/accounts/{a['id']}", json={"identifier": "4321"}, headers=h)
    assistant.parse(_db(client), Settings(), _uid(client, h), "hi", call=spy)
    assert "Meezan" in seen["sys"] and "Everyday" in seen["sys"]
    assert "4321" not in seen["sys"] and "20000" not in seen["sys"] and "20,000" not in seen["sys"]


def test_afford_is_answered_without_a_second_call(ws):
    client, h, *_ = ws
    p = assistant.parse(_db(client), Settings(), _uid(client, h), "x", call=fake(("check_afford", {"amount": 500, "pot": "Everyday"})))
    assert p.drafts == [] and p.reply.startswith("Yes.")


def test_confirming_a_spend_posts_and_sorts_it_once(ws):
    client, h, a, n, savings, everyday = ws
    d = {"kind": "spend", "amount": "300.00", "account_id": n["id"], "pot_id": everyday["id"], "payee": "Chai"}
    r = client.post("/assistant/apply", json={"drafts": [d], "operation_id": "op-abc-123"}, headers=h).json()
    again = client.post("/assistant/apply", json={"drafts": [d], "operation_id": "op-abc-123"}, headers=h).json()
    assert r["done"] == ["Spent PKR 300.00"] and again["failed"] == [] 
    txns = [t for t in client.get("/transactions", headers=h).json() if t["counterparty"] == "Chai"]
    assert len(txns) == 1 and txns[0]["status"] == "assigned" and txns[0]["pot_id"] == everyday["id"]


def test_confirm_respects_the_normal_checks(ws):
    client, h, a, n, savings, everyday = ws
    d = {"kind": "spend", "amount": "999999", "account_id": n["id"], "pot_id": everyday["id"]}
    r = client.post("/assistant/apply", json={"drafts": [d], "operation_id": "op-big-0001"}, headers=h).json()
    assert r["done"] == [] and "only has" in r["failed"][0]       # REQ-LED-17
    r = client.post("/assistant/apply", json={"drafts": [{"kind": "spend", "amount": "10", "account_id": n["id"]}],
                                              "operation_id": "op-nopot-01"}, headers=h).json()
    assert "Choose a pot" in r["failed"][0]


def test_loan_then_repayment_through_the_assistant(ws):
    client, h, a, n, savings, everyday = ws
    lend = {"kind": "loan", "direction": "lent", "person": "Hassan", "amount": "500", "account_id": n["id"],
            "pot_id": everyday["id"]}
    assert client.post("/assistant/apply", json={"drafts": [lend], "operation_id": "op-loan-001"}, headers=h).json()["done"]
    back = {"kind": "repayment", "direction": "they_paid_me", "person": "hassan", "amount": "200", "account_id": a["id"]}
    r = client.post("/assistant/apply", json={"drafts": [back], "operation_id": "op-back-001"}, headers=h).json()
    assert r["failed"] == [], r
    loan = [l for l in client.get("/loans", headers=h).json()["loans"] if l["person"] == "Hassan"][0]
    assert loan["outstanding"] == "300.00"


def test_register_only_loan_and_moves(ws):
    client, h, a, n, savings, everyday = ws
    drafts = [{"kind": "loan", "direction": "borrowed", "person": "Ali", "amount": "1000"},
              {"kind": "move", "amount": "100", "pot_id": everyday["id"], "to_pot_id": savings["id"]},
              {"kind": "transfer", "amount": "100", "account_id": n["id"], "to_account_id": a["id"]}]
    r = client.post("/assistant/apply", json={"drafts": drafts, "operation_id": "op-multi-01"}, headers=h).json()
    assert len(r["done"]) == 3 and r["failed"] == []


def test_endpoint_needs_opt_in_and_a_key(client):
    h = signup(client)
    setup_workspace(client, h)
    assert client.post("/assistant/parse", json={"text": "spent 300"}, headers=h).status_code == 403
    client.patch("/auth/me", json={"llm_opt_in": True}, headers=h)
    assert client.post("/assistant/parse", json={"text": "spent 300"}, headers=h).status_code == 503
    assert client.get("/assistant/status", headers=h).json() == {"available": False, "allowed": True}


def test_falls_back_to_the_second_model(monkeypatch):
    tried = []
    def call(settings, model, messages, timeout):
        tried.append(model)
        if model == "first":
            raise urllib.error.HTTPError("u", 429, "busy", {}, None)
        return {"choices": [{"message": {"content": "hi"}}]}
    monkeypatch.setattr(assistant, "_call", call)
    _, model = assistant._complete(Settings(groq_api_key="k", assistant_model="first", assistant_fallback_model="second"), [])
    assert tried == ["first", "second"] and model == "second"


def test_an_account_named_after_its_bank_still_matches(ws):
    client, h, a, *_ = ws
    client.patch(f"/accounts/{a['id']}", json={"name": "Meezan"}, headers=h)   # name == institution
    p = assistant.parse(_db(client), Settings(), _uid(client, h), "x",
                        call=fake(("record_loan", {"direction": "lent", "person": "Hassan", "amount": 500, "account": "meezan"})))
    assert p.drafts[0].account_id == a["id"] and p.drafts[0].missing == ["pot_id"]


def test_real_http_round_trip_reuses_one_connection():
    """The keep-alive path against a local server: two messages, one TCP connection."""
    import threading
    import time
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    conns = set()

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            conns.add(self.client_address)
            out = json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    s = Settings(groq_api_key="k", groq_base_url=f"http://127.0.0.1:{srv.server_port}")
    assistant._conn = None
    t0 = time.perf_counter()
    for _ in range(2):
        resp, _ = assistant._complete(s, [{"role": "user", "content": "hi"}])
        assert resp["choices"][0]["message"]["content"] == "ok"
    assert len(conns) == 1 and time.perf_counter() - t0 < 2
    srv.shutdown()
    assistant._conn = None


# REQ-AI-07: voice notes
def _fake_groq(seen):
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            seen.setdefault(self.path, []).append(body)
            if self.path.endswith("/audio/transcriptions"):
                out = {"text": "spent 350 on chai from meezan, everyday"}
            else:
                out = {"choices": [{"message": {"tool_calls": [{"function": {"name": "record_spending", "arguments": json.dumps(
                    {"amount": 350, "account": "meezan", "payee": "Chai", "pot": "everyday"})}}]}}]}
            data = json.dumps(out).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_a_voice_note_becomes_drafts_in_one_request(ws):
    from app.config import get_settings
    from app.main import app
    client, h, a, n, savings, everyday = ws
    seen = {}
    srv = _fake_groq(seen)
    assistant._conn = None
    app.dependency_overrides[get_settings] = lambda: Settings(groq_api_key="k", groq_base_url=f"http://127.0.0.1:{srv.server_port}")
    try:
        r = client.post("/assistant/voice", content=b"\x1aE\xdf\xa3fake-opus", headers={**h, "Content-Type": "audio/webm;codecs=opus"})
        assert r.status_code == 200, r.text
        out = r.json()
        assert out["heard"].startswith("spent 350") and out["drafts"][0]["pot_id"] == everyday["id"]
        upload = seen["/audio/transcriptions"][0]
        assert b"whisper-large-v3-turbo" in upload and b"Meezan" in upload and b"fake-opus" in upload  # names as a spelling hint
        assert client.post("/assistant/voice", content=b"x", headers={**h, "Content-Type": "text/plain"}).status_code == 400
        big = b"0" * (assistant.MAX_AUDIO + 1)
        assert client.post("/assistant/voice", content=big, headers={**h, "Content-Type": "audio/webm"}).status_code in (400, 413)
        client.patch("/auth/me", json={"llm_opt_in": False}, headers=h)
        assert client.post("/assistant/voice", content=b"x", headers={**h, "Content-Type": "audio/webm"}).status_code == 403
    finally:
        srv.shutdown()
        assistant._conn = None
        app.dependency_overrides.pop(get_settings, None)
