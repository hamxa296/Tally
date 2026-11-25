"""Request cost on the free tier: Home's query count must not grow with loans, listing transactions must not
write, and pots carry what was spent from them this month (NFR-PRF-04)."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from sqlalchemy import event, text

from app.models import TxnStatus
from tests.test_api import client, setup_workspace, signup  # noqa: F401
from tests.test_labels_reports import _close_sessions, _spend  # noqa: F401


@contextmanager
def count_queries(engine):
    n = [0]

    def _count(*_):
        n[0] += 1
    event.listen(engine, "before_cursor_execute", _count)
    try:
        yield n
    finally:
        event.remove(engine, "before_cursor_execute", _count)


def _home_queries(client, engine, h) -> int:
    with count_queries(engine) as n:
        assert client.get("/home", headers=h).status_code == 200
    return n[0]


def test_home_does_not_query_once_per_loan(client, engine):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    for i in range(2):
        client.post("/loans", json={"direction": "borrowed", "person": f"Friend {i}", "amount": "100",
                                    "pot_id": everyday["id"]}, headers=h)
    few = _home_queries(client, engine, h)
    for i in range(2, 12):
        r = client.post("/loans", json={"direction": "lent" if i % 2 else "borrowed", "person": f"Friend {i}",
                                        "amount": "100", "pot_id": everyday["id"]}, headers=h)
        assert r.status_code == 201, r.text
        client.post(f"/loans/{r.json()['id']}/payments", json={"amount": "10"}, headers=h)
    assert _home_queries(client, engine, h) == few


def test_home_numbers_match_the_separate_endpoints(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    client.post("/loans", json={"direction": "borrowed", "person": "Ali", "amount": "300", "pot_id": everyday["id"]},
                headers=h)
    _spend(client, h, a["id"], everyday["id"], "250")
    home = client.get("/home", headers=h).json()
    assert home["summary"] == client.get("/summary", headers=h).json()
    assert home["accounts"] == client.get("/accounts", headers=h).json()
    assert home["pots"] == client.get("/pots", headers=h).json()
    pot = next(p for p in home["pots"] if p["id"] == everyday["id"])
    assert pot["owed"] == "300.00" and pot["spent_month"] == "250.00"


def test_spent_this_month_counts_spending_only(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    _spend(client, h, a["id"], everyday["id"], "120")
    _spend(client, h, a["id"], everyday["id"], "80")
    _spend(client, h, a["id"], everyday["id"], "999", when=datetime.now(timezone.utc) - timedelta(days=40))  # last month
    _spend(client, h, a["id"], None, "50")   # still in Review: not from any pot yet
    pots = {p["id"]: p for p in client.get("/pots", headers=h).json()}
    assert pots[everyday["id"]]["spent_month"] == "200.00"
    assert pots[savings["id"]]["spent_month"] == "0.00"


def test_listing_transactions_never_sorts_or_writes(client, engine):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    for d in (3, 2):   # history enough for a sure suggestion
        _spend(client, h, a["id"], everyday["id"], "40", who="Cafe", when=datetime.now(timezone.utc) - timedelta(days=d))
    client.patch("/auth/me", json={"sort_mode": "auto"}, headers=h)
    t = _spend(client, h, a["id"], None, "50", who="Cafe")
    with engine.begin() as c:   # Tally saw it two days ago, so it is due for auto-sorting
        c.execute(text("UPDATE transactions SET created_at = :at WHERE id = :id"),
                  {"at": datetime.now(timezone.utc) - timedelta(days=2), "id": t["id"]})
    writes = []

    def _seen(_conn, _cur, statement, *_):
        if statement.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE")):
            writes.append(statement)
    event.listen(engine, "before_cursor_execute", _seen)
    try:
        rows = client.get("/transactions", headers=h).json()
    finally:
        event.remove(engine, "before_cursor_execute", _seen)
    assert writes == []
    assert next(r for r in rows if r["id"] == t["id"])["status"] == TxnStatus.pending.value
