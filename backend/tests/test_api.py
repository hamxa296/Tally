"""API-level tests: auth, per-user isolation, imports, protected pots, previews (SRS 4.1, 4.4, 4.8, 4.9)."""
from tests.conftest import first_account
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.db import get_db
from app.main import app
from app.security import ip_limiter, login_limiter


@pytest.fixture()
def client(engine):
    Session = sessionmaker(bind=engine, expire_on_commit=False)

    def _db():
        s = Session()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _db
    login_limiter.reset()
    ip_limiter.reset()
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def signup(client, email="me@example.com", password="password123"):
    r = client.post("/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def setup_workspace(client, h):
    a = client.post("/accounts", json={"name": "Meezan", "kind": "bank", "opening_balance": "30000",
                                       "identifier": "1234"}, headers=h).json()
    n = client.post("/accounts", json={"name": "NayaPay", "kind": "wallet", "opening_balance": "5000.50",
                                       "identifier": "9876"}, headers=h).json()
    pots = {p["name"]: p for p in client.get("/pots", headers=h).json()}
    savings = client.post("/pots", json={"account_id": first_account(client, h), "name": "Savings", "protected": True}, headers=h).json()
    everyday = client.post("/pots", json={"account_id": first_account(client, h), "name": "Everyday"}, headers=h).json()
    client.post("/reallocations", json={"from_pot": pots["Unallocated"]["id"], "to_pot": savings["id"],
                                        "amount": "20000"}, headers=h)
    client.post("/reallocations", json={"from_pot": pots["Unallocated"]["id"], "to_pot": everyday["id"],
                                        "amount": "15000.50"}, headers=h)
    return a, n, savings, everyday


def test_requires_auth(client):
    assert client.get("/accounts").status_code == 401
    assert client.get("/accounts", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_register_login_and_duplicate_email(client):
    signup(client)
    assert client.post("/auth/register", json={"email": "ME@example.com", "password": "password123"}).status_code == 409
    assert client.post("/auth/login", json={"email": "me@example.com", "password": "wrongpass1"}).status_code == 401
    assert client.post("/auth/login", json={"email": "me@example.com", "password": "password123"}).status_code == 200


def test_short_password_rejected(client):
    assert client.post("/auth/register", json={"email": "x@example.com", "password": "short"}).status_code == 422


def test_login_rate_limited(client):
    signup(client)
    codes = [client.post("/auth/login", json={"email": "me@example.com", "password": "wrongpass1"}).status_code
             for _ in range(11)]
    assert codes[:10] == [401] * 10 and codes[10] == 429
    # The real owner of another account on the same network is not locked out by it.
    signup(client, "other@example.com")
    assert client.post("/auth/login", json={"email": "other@example.com", "password": "password123"}).status_code == 200


def test_login_rate_limit_per_ip_across_emails(client):
    codes = [client.post("/auth/login", json={"email": f"u{i}@example.com", "password": "wrongpass1"}).status_code
             for i in range(61)]
    assert codes[:60] == [401] * 60 and codes[60] == 429


def test_vercel_client_ip_from_platform_header(monkeypatch):
    from types import SimpleNamespace
    from app.security import client_ip
    req = SimpleNamespace(headers={"x-real-ip": "203.0.113.7", "x-forwarded-for": "198.51.100.1, 10.0.0.1"},
                          client=SimpleNamespace(host="10.0.0.1"))
    assert client_ip(req) == "10.0.0.1"          # not on Vercel: forwarding headers are not trusted
    monkeypatch.setenv("VERCEL", "1")
    assert client_ip(req) == "203.0.113.7"


def test_summary_and_paisa_amounts(client):
    h = signup(client)
    setup_workspace(client, h)
    s = client.get("/summary", headers=h).json()
    assert s["combined_balance"] == "35000.50"
    assert s["reserved"] == "20000.00"
    assert s["available"] == "15000.50"
    assert s["unsorted_out"] == "0.00"


def test_free_to_spend_takes_off_unsorted_spending(client):
    """Unsorted payments sit as a minus in Pending; Free to spend must still drop by them. Unsorted income doesn't count."""
    h = signup(client)
    a, _, _, everyday = setup_workspace(client, h)
    def txn(amount, direction):
        r = client.post("/transactions", json={"account_id": a["id"], "amount": amount, "direction": direction,
                                               "occurred_at": "2026-11-12T10:00:00"}, headers=h)
        assert r.status_code == 201, r.text
        return r.json()["transaction"]
    spend = txn("2500", "debit")
    txn("1000", "credit")
    s = client.get("/summary", headers=h).json()
    assert spend["status"] == "pending"
    assert s["combined_balance"] == "33500.50"
    assert (s["available"], s["unsorted_out"]) == ("12500.50", "2500.00")
    assert client.get("/home", headers=h).json()["summary"]["available"] == "12500.50"
    # Sorting it into Everyday keeps Free to spend where it is and clears the gap.
    r = client.post(f"/transactions/{spend['id']}/assign", json={"intent": "purchase", "pot_id": everyday["id"]}, headers=h)
    assert r.status_code == 200, r.text
    s = client.get("/summary", headers=h).json()
    assert (s["available"], s["unsorted_out"]) == ("12500.50", "0.00")


def test_users_cannot_see_each_other(client):
    h1, h2 = signup(client, "one@example.com"), signup(client, "two@example.com")
    a, _, _, everyday = setup_workspace(client, h1)
    assert client.get("/accounts", headers=h2).json() == []
    r = client.post("/transactions", json={"account_id": a["id"], "amount": "100", "direction": "debit",
                                           "occurred_at": "2026-11-12T10:00:00"}, headers=h2)
    assert r.status_code == 404
    assert client.get(f"/preview/spend?pot_id={everyday['id']}&amount=10", headers=h2).status_code == 404


def test_protected_pot_flow(client):
    h = signup(client)
    _, _, savings, everyday = setup_workspace(client, h)
    body = {"from_pot": savings["id"], "to_pot": everyday["id"], "amount": "1000"}
    r = client.post("/reallocations", json=body, headers=h)
    assert r.status_code == 409 and r.json()["error"] == "protected_pot_confirmation_required"
    assert r.json()["balance_after_paisa"] == 1_900_000
    assert client.post("/reallocations", json=body | {"confirm_protected": True}, headers=h).status_code == 201


def test_csv_import_dedupe_and_review(client):
    h = signup(client)
    setup_workspace(client, h)
    csv = (
        "date,amount,direction,account,counterparty,reference\n"
        "2026-11-10T13:05:00,450,debit,1234,Cafe,FT001\n"
        "2026-11-10T13:05:00,450,debit,1234,Cafe,FT001\n"
        "2026-11-10T18:00:00,2000,credit,9876,Ali,\n"
        "2026-11-11T09:00:00,,debit,1234,Shop,\n"
        "2026-11-11T09:00:00,300,debit,0000,Shop,\n"
    )
    r = client.post("/imports/csv", content=csv, headers=h | {"Content-Type": "text/csv"})
    assert r.status_code == 200, r.text
    assert r.json() | {"transaction_ids": None} == {"posted": 2, "duplicates": 1, "sent_to_review": 2,
                                                     "transaction_ids": None}
    # re-uploading the same file posts nothing new
    r2 = client.post("/imports/csv", content=csv, headers=h | {"Content-Type": "text/csv"}).json()
    assert r2["posted"] == 0 and r2["duplicates"] == 3
    reasons = sorted(i["reason"] for i in client.get("/review", headers=h).json())
    assert reasons == ["missing_fields", "missing_fields", "unmatched_account", "unmatched_account"]
    assert len(client.get("/transactions?status=pending", headers=h).json()) == 2


def test_bad_csv_header(client):
    h = signup(client)
    r = client.post("/imports/csv", content="a,b\n1,2", headers=h | {"Content-Type": "text/csv"})
    assert r.status_code == 422


def test_assign_then_reassign_and_preview(client):
    h = signup(client)
    a, _, _, everyday = setup_workspace(client, h)
    other = client.post("/pots", json={"account_id": first_account(client, h), "name": "Clothing"}, headers=h).json()
    t = client.post("/transactions", json={"account_id": a["id"], "amount": "250", "direction": "debit",
                                           "occurred_at": "2026-11-12T10:00:00"}, headers=h).json()["transaction"]
    assert client.post(f"/transactions/{t['id']}/assign", json={"intent": "purchase", "pot_id": everyday["id"]},
                       headers=h).json()["status"] == "assigned"
    pots = {p["name"]: p["balance"] for p in client.get("/pots", headers=h).json()}
    assert pots["Everyday"] == "14750.50" and pots["Pending"] == "0.00"
    # Clothing has nothing, so it can't take the payment (REQ-LED-17); with money in it, it can
    r = client.post(f"/transactions/{t['id']}/reassign", json={"intent": "purchase", "pot_id": other["id"]}, headers=h)
    assert r.status_code == 400 and "Clothing only has PKR 0" in r.json()["detail"]
    client.post("/reallocations", json={"from_pot": everyday["id"], "to_pot": other["id"], "amount": "300"}, headers=h)
    client.post(f"/transactions/{t['id']}/reassign", json={"intent": "purchase", "pot_id": other["id"]}, headers=h)
    pots = {p["name"]: p["balance"] for p in client.get("/pots", headers=h).json()}
    assert pots["Everyday"] == "14700.50" and pots["Clothing"] == "50.00"
    p = client.get(f"/preview/spend?pot_id={everyday['id']}&amount=20000", headers=h).json()
    assert p["fits_in_pot"] is False and p["pot_balance_after"] == "-5299.50"


def test_invalid_amounts(client):
    h = signup(client)
    a, *_ = setup_workspace(client, h)
    for bad in ["-5", "0", "1.234", "abc"]:
        r = client.post("/transactions", json={"account_id": a["id"], "amount": bad, "direction": "debit",
                                               "occurred_at": "2026-11-12T10:00:00"}, headers=h)
        assert r.status_code == 422, bad


def test_delete_account(client):
    h = signup(client)
    setup_workspace(client, h)
    assert client.request("DELETE", "/auth/me", json={"confirm": "nope"}, headers=h).status_code == 400
    assert client.request("DELETE", "/auth/me", json={"confirm": "DELETE"}, headers=h).status_code == 204
    assert client.get("/auth/me", headers=h).status_code == 401


# REQ-SUG-09, REQ-AFF-05
def test_api_sort_mode_and_income_day(client):
    h = signup(client)
    me = client.get("/auth/me", headers=h).json()
    assert me["sort_mode"] == "ask" and me["income_day"] is None
    me = client.patch("/auth/me", json={"sort_mode": "off", "income_day": 5}, headers=h).json()
    assert me["sort_mode"] == "off" and me["income_day"] == 5
    a = client.post("/accounts", json={"name": "Cash", "kind": "cash", "opening_balance": "5000"}, headers=h).json()
    p = client.post("/pots", json={"account_id": first_account(client, h), "name": "Food"}, headers=h).json()
    un = next(x for x in client.get("/pots", headers=h).json() if x["kind"] == "unallocated")
    client.post("/reallocations", json={"from_pot": un["id"], "to_pot": p["id"], "amount": "1000"}, headers=h)
    for d in ("01", "02", "03"):
        t = client.post("/transactions", json={"account_id": a["id"], "amount": "100", "direction": "debit",
                                               "occurred_at": f"2026-11-{d}T10:00:00Z", "counterparty": "Canteen"}, headers=h).json()["transaction"]
        if d != "03":
            client.post(f"/transactions/{t['id']}/assign", json={"intent": "purchase", "pot_id": p["id"]}, headers=h)
    assert client.get("/suggestions", headers=h).json() == []                     # off: no suggestions at all
    client.patch("/auth/me", json={"sort_mode": "ask", "income_day": 0}, headers=h)
    assert client.get("/auth/me", headers=h).json()["income_day"] is None        # 0 clears the day
    assert len(client.get("/suggestions", headers=h).json()) == 1
    assert client.patch("/auth/me", json={"sort_mode": "always"}, headers=h).status_code == 422
    assert client.patch("/auth/me", json={"income_day": 32}, headers=h).status_code == 422


def test_api_split_payment(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    t = client.post("/transactions", json={"account_id": a["id"], "amount": "1000", "direction": "credit",
                                           "occurred_at": "2026-11-16T10:00:00", "counterparty": "Ali"}, headers=h).json()["transaction"]
    parts = [{"amount": "600", "intent": "income", "pot_id": savings["id"]},
             {"amount": "400", "intent": "income", "pot_id": everyday["id"]}]
    assert client.post(f"/transactions/{t['id']}/split", json={"parts": parts[:1] + [{**parts[1], "amount": "300"}]},
                       headers=h).status_code == 400
    r = client.post(f"/transactions/{t['id']}/split", json={"parts": parts}, headers=h)
    assert r.status_code == 200, r.text
    assert [p["amount"] for p in r.json()["parts"]] == ["600.00", "400.00"]
    rows = client.get("/transactions", headers=h).json()
    assert [x["id"] for x in rows].count(t["id"]) == 1 and len(rows) == 1  # parts are not listed on their own
    assert len(rows[0]["parts"]) == 2
    assert client.post(f"/transactions/{rows[0]['parts'][0]['id']}/unassign", headers=h).status_code == 400
    assert client.post(f"/transactions/{t['id']}/unassign", headers=h).status_code == 200
    assert client.get("/transactions", headers=h).json()[0]["parts"] == []


def test_api_people_net_and_labels(client):
    h = signup(client)
    new = lambda who, direction, amt: client.post("/loans", json={"direction": direction, "person": who, "amount": amt,
                                                                   "note": "burger at Tuck"}, headers=h).json()
    new("Hassan", "lent", "5000"); new("hassan", "borrowed", "1000"); new("Ali", "borrowed", "300")
    people = {p["name"]: p for p in client.get("/people", headers=h).json()}
    assert set(people) == {"Hassan", "Ali"}                      # typed twice, still one Hassan
    assert people["Hassan"]["net"] == "4000.00" and people["Hassan"]["loans"] == 2
    assert people["Ali"]["net"] == "-300.00"
    loan = client.get("/loans", headers=h).json()["loans"][0]
    r = client.post(f"/loans/{loan['id']}/payments", json={"amount": "100", "note": "lunch"}, headers=h)
    assert r.status_code == 201 and r.json()["payments"][0]["note"] == "lunch"
    r = client.patch(f"/people/{people['Ali']['id']}", json={"name": "Ali K"}, headers=h)
    assert r.status_code == 200 and r.json()["name"] == "Ali K"
    r = client.post(f"/people/{people['Ali']['id']}/merge", json={"into_id": people["Hassan"]["id"]}, headers=h)
    assert r.status_code == 200 and r.json()["loans"] == 3


def test_api_cannot_move_more_than_a_pot_holds_and_reversal_needs_an_original(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    r = client.post("/reallocations", json={"from_pot": savings["id"], "to_pot": everyday["id"], "amount": "99999999"}, headers=h)
    assert r.status_code == 400
    t = client.post("/transactions", json={"account_id": a["id"], "amount": "50", "direction": "credit",
                                           "occurred_at": "2026-11-16T10:00:00", "counterparty": "Ali"}, headers=h).json()["transaction"]
    assert client.post(f"/transactions/{t['id']}/assign", json={"intent": "reversal"}, headers=h).status_code == 400


def test_api_moves_list_and_done(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)   # Savings, Everyday are kept in the first account
    n_pot = client.post("/pots", json={"name": "Wallet", "account_id": n["id"]}, headers=h).json()
    client.post("/reallocations", json={"from_pot": everyday["id"], "to_pot": n_pot["id"], "amount": "500"}, headers=h)
    (m,) = client.get("/moves", headers=h).json()
    assert (m["from_account"], m["to_account"], m["amount"]) == ("Meezan", "NayaPay", "500.00")
    assert client.post(f"/moves/{m['id']}/done", headers=h).status_code == 200
    assert client.get("/moves", headers=h).json() == []
    assert client.post(f"/moves/{m['id']}/done", headers=h).status_code == 400



def test_pots_repair_finds_nothing_to_undo_in_a_clean_workspace(client):
    h = signup(client)
    r = client.post("/pots/repair", headers=h)
    assert r.status_code == 200 and r.json() == {"reversed": 0}
    assert client.post("/pots/repair").status_code == 401
