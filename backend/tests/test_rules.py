"""Approved categorisation rules (SRS 4.7, REQ-RUL-01..05)."""
from tests.conftest import first_account
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.db import get_db
from app.main import app
from app.models import PotKind, AccountKind, Direction, Intent, Rule, Transaction, TxnStatus
from app.security import ip_limiter, login_limiter
from app.services import imports, ledger, rules
from app.services.ledger import InvalidOperation
from app.schemas import ImportRecord
from tests.alerts import load
from tests.conftest import make_user
from app.services.ingest import ingest_email

T0 = datetime(2026, 11, 10, 9, 0, tzinfo=timezone.utc)


@pytest.fixture()
def w(db):
    u = make_user(db)
    acct = ledger.create_account(db, u.id, "Meezan", AccountKind.bank, 5_000_000, identifier="1111", institution="meezan")
    cash = ledger.create_account(db, u.id, "Cash", AccountKind.cash, 100_000)
    mess = ledger.create_pot(db, u.id, "Mess")
    savings = ledger.create_pot(db, u.id, "Savings", protected=True)
    unalloc_ = ledger.system_pot(db, u.id, PotKind.unallocated)
    for p in (mess, savings):  # pots need money to pay for things (REQ-LED-17)
        ledger.reallocate(db, u.id, unalloc_.id, p.id, 2_000_000)
    return type("W", (), dict(u=u, acct=acct, cash=cash, mess=mess, savings=savings))


def add_rule(db, uid, **kw):
    r = Rule(user_id=uid, priority=kw.pop("priority", rules.next_priority(db, uid)), **kw)
    rules.validate(db, uid, r)
    db.add(r)
    db.commit()
    return r


def txn(db, w, amount=45_000, who="Ali Store", direction=Direction.debit, account=None, source="manual", minute=0):
    t, _ = ledger.record_transaction(db, w.u.id, (account or w.acct).id, amount, direction,
                                     T0.replace(minute=minute), counterparty=who, source=source)
    return t


def test_matching_rule_sorts_new_transaction(db, w):
    r = add_rule(db, w.u.id, counterparty_text="ali store", direction=Direction.debit, intent=Intent.purchase, pot_id=w.mess.id)
    t = txn(db, w)
    assert rules.apply(db, w.u.id, t) is r
    assert t.status == TxnStatus.assigned and t.pot_id == w.mess.id and t.rule_id == r.id
    assert r.times_applied == 1
    assert ledger.balances(db, w.u.id).pots.get(w.mess.id, 0) == 2_000_000 - 45_000


@pytest.mark.parametrize("kw,ok", [
    (dict(min_amount=40_000, max_amount=50_000), True),
    (dict(min_amount=50_000), False),
    (dict(max_amount=40_000), False),
    (dict(direction=Direction.credit, counterparty_text="Ali"), False),
    (dict(source="email"), False),
    (dict(source="manual"), True),
    (dict(counterparty_text="Bilal"), False),
])
def test_conditions(db, w, kw, ok):
    add_rule(db, w.u.id, intent=Intent.purchase, pot_id=w.mess.id, **kw)
    assert (rules.apply(db, w.u.id, txn(db, w)) is not None) is ok


def test_source_prefix_and_account(db, w):
    add_rule(db, w.u.id, source="email", account_id=w.acct.id, intent=Intent.purchase, pot_id=w.mess.id)
    assert rules.apply(db, w.u.id, txn(db, w, source="email:meezan")) is not None
    assert rules.apply(db, w.u.id, txn(db, w, source="email:meezan", account=w.cash, minute=1)) is None


def test_first_matching_rule_by_priority_wins(db, w):
    other = ledger.create_pot(db, w.u.id, "Treats")
    add_rule(db, w.u.id, counterparty_text="Ali", intent=Intent.purchase, pot_id=other.id, priority=20)
    first = add_rule(db, w.u.id, counterparty_text="Ali", intent=Intent.purchase, pot_id=w.mess.id, priority=10)
    assert rules.apply(db, w.u.id, txn(db, w)) is first


def test_disabled_rule_is_skipped(db, w):
    add_rule(db, w.u.id, counterparty_text="Ali", intent=Intent.purchase, pot_id=w.mess.id, enabled=False)
    assert rules.apply(db, w.u.id, txn(db, w)) is None


@pytest.mark.parametrize("intent", [Intent.loan_given, Intent.loan_repayment])
def test_rules_can_never_assign_loans(db, w, intent):
    with pytest.raises(InvalidOperation, match="Loans"):
        add_rule(db, w.u.id, counterparty_text="Bilal", intent=intent, pot_id=w.mess.id)


def test_rule_cannot_spend_from_protected_pot(db, w):
    with pytest.raises(InvalidOperation, match="protected"):
        add_rule(db, w.u.id, counterparty_text="Ali", intent=Intent.purchase, pot_id=w.savings.id)
    # but putting money in is fine
    add_rule(db, w.u.id, counterparty_text="Salary", direction=Direction.credit, intent=Intent.income, pot_id=w.savings.id)


def test_pot_made_protected_later_stops_the_rule(db, w):
    add_rule(db, w.u.id, counterparty_text="Ali", intent=Intent.purchase, pot_id=w.mess.id)
    ledger.update_pot(db, w.u.id, w.mess.id, protected=True)
    t = txn(db, w)
    assert rules.apply(db, w.u.id, t) is None and t.status == TxnStatus.pending


def test_rule_needs_a_real_condition(db, w):
    with pytest.raises(InvalidOperation, match="condition"):
        add_rule(db, w.u.id, direction=Direction.debit, intent=Intent.purchase, pot_id=w.mess.id)


def test_own_transfer_can_never_be_a_rule(db, w):
    """A transfer needs its other side (REQ-CPY-09), which a rule cannot supply."""
    with pytest.raises(InvalidOperation):
        add_rule(db, w.u.id, counterparty_text="Me", intent=Intent.own_transfer)


def test_user_correction_clears_rule_link(db, w):
    add_rule(db, w.u.id, counterparty_text="Ali", intent=Intent.purchase, pot_id=w.mess.id)
    t = txn(db, w)
    rules.apply(db, w.u.id, t)
    ledger.unassign_transaction(db, w.u.id, t.id)
    assert t.rule_id is None and t.status == TxnStatus.pending


def test_rules_run_on_csv_import_and_email(db, w):
    add_rule(db, w.u.id, counterparty_text="Cafe", intent=Intent.purchase, pot_id=w.mess.id)
    out = imports.import_records(db, w.u.id, [ImportRecord(amount="320", direction="debit", account="1111",
                                                           occurred_at=T0, counterparty="GIKI Cafe")], source="csv")
    assert db.get(Transaction, out.transaction_ids[0]).rule_id is not None

    sender, subject, body = load("meezan_debit")
    add_rule(db, w.u.id, source="email:meezan", direction=Direction.debit, intent=Intent.purchase, pot_id=w.mess.id)
    res = ingest_email(db, w.u, sender, subject, body)
    assert db.get(Transaction, res.transaction_id).status == TxnStatus.assigned


def test_run_pending_sorts_existing(db, w):
    a, b = txn(db, w), txn(db, w, who="Bilal", minute=5)
    add_rule(db, w.u.id, counterparty_text="Ali", intent=Intent.purchase, pot_id=w.mess.id)
    assert rules.run_pending(db, w.u.id) == 1
    assert a.status == TxnStatus.assigned and b.status == TxnStatus.pending


def test_delete_rule_keeps_sorted_transactions(db, w):
    r = add_rule(db, w.u.id, counterparty_text="Ali", intent=Intent.purchase, pot_id=w.mess.id)
    t = txn(db, w)
    rules.apply(db, w.u.id, t)
    rules.delete(db, w.u.id, r.id)
    db.refresh(t)
    assert t.rule_id is None and t.status == TxnStatus.assigned and t.pot_id == w.mess.id


def test_delete_user_with_rules(db, w):
    add_rule(db, w.u.id, counterparty_text="Ali", intent=Intent.purchase, pot_id=w.mess.id)
    rules.apply(db, w.u.id, txn(db, w))
    ledger.delete_user(db, w.u.id)
    assert db.query(Rule).count() == 0


# ---------- API ----------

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
    r = c.post("/auth/register", json={"email": email, "password": "password123"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_rules_api_flow(client):
    h = _signup(client, "r@example.com")
    acct = client.post("/accounts", json={"name": "Cash", "kind": "cash", "opening_balance": "1000"}, headers=h).json()
    mess = client.post("/pots", json={"account_id": first_account(client, h), "name": "Mess"}, headers=h).json()
    un = next(p for p in client.get("/pots", headers=h).json() if p["kind"] == "unallocated")
    client.post("/reallocations", json={"from_pot": un["id"], "to_pot": mess["id"], "amount": "1000"}, headers=h)
    t = client.post("/transactions", json={"account_id": acct["id"], "amount": "450", "direction": "debit",
                                           "occurred_at": "2026-11-10T13:00:00", "counterparty": "Ali Store"}, headers=h).json()
    assert t["transaction"]["status"] == "pending"

    r = client.post("/rules", json={"counterparty_text": "Ali Store", "direction": "debit", "intent": "purchase",
                                    "pot_id": mess["id"]}, headers=h)
    assert r.status_code == 201 and r.json()["sorted_now"] == 1
    rid = r.json()["id"]

    t2 = client.post("/transactions", json={"account_id": acct["id"], "amount": "200", "direction": "debit",
                                            "occurred_at": "2026-11-11T13:00:00", "counterparty": "Ali Store"}, headers=h).json()
    assert t2["transaction"]["status"] == "assigned" and t2["transaction"]["rule_id"] == rid

    assert client.patch(f"/rules/{rid}", json={"enabled": False}, headers=h).json()["enabled"] is False
    assert client.post("/rules", json={"counterparty_text": "Bilal", "intent": "loan_given", "pot_id": mess["id"]},
                       headers=h).status_code == 400
    r2 = client.post("/rules", json={"counterparty_text": "Cafe", "intent": "purchase", "pot_id": mess["id"]}, headers=h).json()
    assert [x["id"] for x in client.post("/rules/reorder", json={"ids": [r2["id"], rid]}, headers=h).json()] == [r2["id"], rid]

    other = _signup(client, "x@example.com")
    assert client.patch(f"/rules/{rid}", json={"enabled": True}, headers=other).status_code == 404
    assert client.delete(f"/rules/{rid}", headers=other).status_code == 404
    assert client.post("/rules", json={"counterparty_text": "Ali", "intent": "purchase", "pot_id": mess["id"]},
                       headers=other).status_code == 404  # someone else's pot
    assert client.delete(f"/rules/{rid}", headers=h).status_code == 204
    assert len(client.get("/rules", headers=h).json()) == 1
