"""Commitments, spending limits and the affordability preview (SRS 4.8, 4.9)."""
from tests.conftest import first_account
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.db import get_db
from app.main import app
from app.models import PotKind, AccountKind, Direction, Intent, JournalEntry, LimitPeriod
from app.security import ip_limiter, login_limiter
from app.services import budget, ledger
from app.services.ledger import InvalidOperation
from tests.conftest import make_user


@pytest.fixture()
def w(db):
    u = make_user(db)
    acct = ledger.create_account(db, u.id, "Meezan", AccountKind.bank, 5_000_000)
    mess = ledger.create_pot(db, u.id, "Mess")
    treats = ledger.create_pot(db, u.id, "Treats")
    unalloc_ = ledger.system_pot(db, u.id, PotKind.unallocated)
    for p in (mess, treats):  # pots need money to pay for things (REQ-LED-17)
        ledger.reallocate(db, u.id, unalloc_.id, p.id, 2_000_000)
    return type("W", (), dict(u=u, acct=acct, mess=mess, treats=treats))


def spend(db, w, amount, pot=None, intent=Intent.purchase, when=None, direction=Direction.debit, who="Shop"):
    when = when or datetime.now(timezone.utc) - timedelta(minutes=1)
    t, _ = ledger.record_transaction(db, w.u.id, w.acct.id, amount, direction, when, counterparty=who)
    if pot is not None or intent in ledger.NO_POT_INTENTS:
        ledger.assign_transaction(db, w.u.id, t.id, intent, pot.id if pot else None)
    return t


def test_limit_levels_warn_at_80_and_100_percent(db, w):
    budget.set_limit(db, w.u.id, LimitPeriod.month, 1_000_000, w.mess.id)
    spend(db, w, 700_000, w.mess, who="a")
    [s] = budget.limit_statuses(db, w.u.id)
    assert (s.spent, s.level) == (700_000, "ok")
    spend(db, w, 100_000, w.mess, who="b")
    assert budget.limit_statuses(db, w.u.id)[0].level == "warn"
    spend(db, w, 200_000, w.mess, who="c")
    assert budget.limit_statuses(db, w.u.id)[0].level == "over"


def test_only_real_spending_counts(db, w):
    budget.set_limit(db, w.u.id, LimitPeriod.month, 1_000_000, None)
    spend(db, w, 100_000, w.mess, who="a")                         # purchase: counts
    spend(db, w, 50_000, who="b")                                  # pending debit: counts overall
    spend(db, w, 300_000, intent=Intent.own_transfer, who="c")    # own transfer: no
    spend(db, w, 200_000, w.treats, intent=Intent.loan_given, who="d")  # loan: no
    spend(db, w, 400_000, w.mess, intent=Intent.income, direction=Direction.credit, who="e")  # money in: no
    assert budget.limit_statuses(db, w.u.id)[0].spent == 150_000


def test_pot_limit_counts_only_that_pot(db, w):
    budget.set_limit(db, w.u.id, LimitPeriod.month, 1_000_000, w.mess.id)
    spend(db, w, 100_000, w.mess, who="a")
    spend(db, w, 500_000, w.treats, who="b")
    spend(db, w, 70_000, who="c")  # pending: no pot yet
    assert budget.limit_statuses(db, w.u.id)[0].spent == 100_000


def test_daily_limit_ignores_yesterday(db, w):
    budget.set_limit(db, w.u.id, LimitPeriod.day, 100_000, None)
    start = budget.period_start(LimitPeriod.day, budget.today())
    spend(db, w, 90_000, w.mess, when=start - timedelta(minutes=5), who="a")
    spend(db, w, 10_000, w.mess, when=start + timedelta(minutes=5), who="b")
    assert budget.limit_statuses(db, w.u.id)[0].spent == 10_000


def test_set_limit_updates_instead_of_duplicating(db, w):
    a = budget.set_limit(db, w.u.id, LimitPeriod.month, 100, None)
    b = budget.set_limit(db, w.u.id, LimitPeriod.month, 200, None)
    assert a.id == b.id and len(budget.limit_statuses(db, w.u.id)) == 1
    with pytest.raises(InvalidOperation):
        budget.set_limit(db, w.u.id, LimitPeriod.month, 0, None)


def test_hypothetical_spend_in_status(db, w):
    budget.set_limit(db, w.u.id, LimitPeriod.month, 1_000_000, w.mess.id)
    spend(db, w, 700_000, w.mess)
    [s] = budget.limit_statuses(db, w.u.id, extra=200_000, extra_pot=w.mess.id)
    assert s.spent == 900_000 and s.level == "warn"
    [s] = budget.limit_statuses(db, w.u.id, extra=200_000, extra_pot=w.treats.id)
    assert s.spent == 700_000


def test_upcoming_commitments(db, w):
    t = budget.today()
    budget.add_commitment(db, w.u.id, "Mess bill", 1_200_000, t + timedelta(days=5), w.mess.id)
    budget.add_commitment(db, w.u.id, "Late fee", 50_000, t - timedelta(days=2), w.mess.id)      # overdue: still shown
    budget.add_commitment(db, w.u.id, "Next term", 9_000_000, t + timedelta(days=90), w.mess.id)  # too far
    budget.add_commitment(db, w.u.id, "Bus pass", 200_000, t + timedelta(days=3), w.treats.id)
    assert [c.name for c in budget.upcoming(db, w.u.id, 30, w.mess.id)] == ["Late fee", "Mess bill"]
    assert len(budget.upcoming(db, w.u.id)) == 3


def test_delete_user_removes_budget_data(db, w):
    budget.set_limit(db, w.u.id, LimitPeriod.day, 100, w.mess.id)
    budget.add_commitment(db, w.u.id, "Bill", 100, budget.today(), w.mess.id)
    ledger.delete_user(db, w.u.id)


@pytest.fixture()
def client(engine):
    S = sessionmaker(bind=engine, expire_on_commit=False)

    def _db():
        s = S()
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


def _signup(c, email):
    return {"Authorization": "Bearer " + c.post("/auth/register", json={"email": email, "password": "password123"}).json()["access_token"]}


def test_budget_api_and_preview(client, engine):
    h = _signup(client, "b@example.com")
    acct = client.post("/accounts", json={"name": "Cash", "kind": "cash", "opening_balance": "20000"}, headers=h).json()
    mess = client.post("/pots", json={"account_id": first_account(client, h), "name": "Mess"}, headers=h).json()
    un = next(p for p in client.get("/pots", headers=h).json() if p["kind"] == "unallocated")
    client.post("/reallocations", json={"from_pot": un["id"], "to_pot": mess["id"], "amount": "15000"}, headers=h)

    assert client.put("/limits", json={"pot_id": mess["id"], "period": "month", "amount": "10000"}, headers=h).status_code == 200
    t = client.post("/transactions", json={"account_id": acct["id"], "amount": "7000", "direction": "debit",
                                           "occurred_at": datetime.now(timezone.utc).isoformat(), "counterparty": "Mess"}, headers=h).json()
    client.post(f"/transactions/{t['transaction']['id']}/assign", json={"intent": "purchase", "pot_id": mess["id"]}, headers=h)
    [lim] = client.get("/limits", headers=h).json()
    assert lim["spent"] == "7000.00" and lim["level"] == "ok"

    due = (budget.today() + timedelta(days=4)).isoformat()
    c = client.post("/commitments", json={"name": "Mess bill", "amount": "6000", "due_date": due, "pot_id": mess["id"]}, headers=h)
    assert c.status_code == 201

    with sessionmaker(bind=engine)() as s:
        before = s.query(JournalEntry).count()
    p = client.get(f"/preview/spend?pot_id={mess['id']}&amount=1500", headers=h).json()
    assert p["pot_balance_after"] == "6500.00" and p["fits_in_pot"]
    assert p["limits_after"][0]["spent"] == "8500.00" and p["limits_after"][0]["level"] == "warn"
    assert [x["name"] for x in p["commitments_due"]] == ["Mess bill"] and p["pot_after_commitments"] == "500.00"
    with sessionmaker(bind=engine)() as s:
        assert s.query(JournalEntry).count() == before  # preview is read-only (REQ-AFF-02)

    cid = c.json()["id"]
    assert client.patch(f"/commitments/{cid}", json={"done": True}, headers=h).json()["done"] is True
    assert client.get("/commitments", headers=h).json() == []
    assert len(client.get("/commitments?include_done=true", headers=h).json()) == 1

    other = _signup(client, "o@example.com")
    assert client.patch(f"/commitments/{cid}", json={"done": False}, headers=other).status_code == 404
    assert client.delete(f"/limits/{lim['id']}", headers=other).status_code == 404
    assert client.put("/limits", json={"pot_id": mess["id"], "period": "day", "amount": "1"}, headers=other).status_code == 404
    assert client.delete(f"/limits/{lim['id']}", headers=h).status_code == 204
    assert client.delete(f"/commitments/{cid}", headers=h).status_code == 204


def test_loans_outstanding_per_person(db, w):
    from app.services import loans
    a = spend(db, w, 500_000, w.mess, intent=Intent.loan_given, who="Bilal")
    spend(db, w, 200_000, w.mess, intent=Intent.loan_repayment, direction=Direction.credit, who="Bilal")
    spend(db, w, 100_000, w.mess, intent=Intent.loan_given, who="Sara")
    spend(db, w, 300_000, direction=Direction.credit, who="Bilal")  # matching-ish money in, not confirmed: ignored
    got = {b.name: (b.lent, b.repaid, b.outstanding) for b in loans.balances(db, w.u.id)}
    assert got == {"Bilal": (500_000, 200_000, 300_000), "Sara": (100_000, 0, 100_000)}
    assert a.id in loans.balances(db, w.u.id)[0].transaction_ids
