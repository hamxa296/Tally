"""A payment bigger than any one pot, paid by several pots together at sorting time (REQ-REV-15)."""
from datetime import timedelta

import pytest

from app.models import AccountMove, Direction, Intent, LoanDirection, PotKind, TxnStatus
from app.services import labels, ledger, loans, reports
from app.services.loans import LoanAction
from app.services.splits import parts_of, pay_from_pots
from tests.test_api import client, setup_workspace, signup  # noqa: F401 - fixture
from tests.test_pots_transfers_loans import T0, setup  # noqa: F401 - fixture

# setup: Mess 15,000 and Muhammad 5,000 (kept in Meezan), Food 10,000 (kept in NayaPay)


def _out(db, s, amount, who="GIKI Events", acct="meezan", days=0):
    t, _ = ledger.record_transaction(db, s["u"].id, s[acct].id, amount, Direction.debit, T0 + timedelta(days=days), counterparty=who)
    return t


def _pots(db, s):
    b = ledger.balances(db, s["u"].id).pots
    return tuple(b.get(s[k].id, 0) for k in ("mess", "muhammad", "food"))


def test_several_pots_pay_for_one_purchase(db, setup):
    s = setup
    t = _out(db, s, 1_800_000)
    with pytest.raises(ledger.InvalidOperation, match="Mess only has"):   # no single pot can
        ledger.assign_transaction(db, s["u"].id, t.id, Intent.purchase, s["mess"].id)
    pay_from_pots(db, s["u"].id, t.id, Intent.purchase, [(s["mess"].id, 1_500_000), (s["muhammad"].id, 300_000)])
    assert _pots(db, s) == (0, 200_000, 1_000_000)
    assert db.query(AccountMove).count() == 0   # both pots are kept in the account that paid
    ledger.check_invariant(db, s["u"].id)
    ledger.unassign_transaction(db, s["u"].id, t.id)
    assert _pots(db, s) == (1_500_000, 500_000, 1_000_000) and parts_of(db, t) == []


def test_bad_shares_change_nothing(db, setup):
    s = setup
    t, before = _out(db, s, 1_800_000), _pots(db, s)
    m, h = s["mess"].id, s["muhammad"].id
    for shares, msg in [([(m, 1_500_000), (h, 200_000)], "add up"), ([(m, 1_200_000), (h, 600_000)], "Muhammad only has"),
                        ([(m, 900_000), (m, 900_000)], "only be used once"), ([(m, 1_800_000), (h, 0)], "more than zero")]:
        with pytest.raises(ledger.InvalidOperation, match=msg):
            pay_from_pots(db, s["u"].id, t.id, Intent.purchase, shares)
    inc, _ = ledger.record_transaction(db, s["u"].id, s["meezan"].id, 1_000, Direction.credit, T0)
    with pytest.raises(ledger.InvalidOperation, match="going out"):
        pay_from_pots(db, s["u"].id, inc.id, Intent.income, [(m, 500), (h, 500)])
    db.refresh(t)
    assert _pots(db, s) == before and t.status == TxnStatus.pending


def test_a_pot_kept_in_another_account_becomes_a_move(db, setup):
    s = setup
    t = _out(db, s, 2_000_000)
    pay_from_pots(db, s["u"].id, t.id, Intent.purchase, [(s["mess"].id, 1_500_000), (s["food"].id, 500_000)])
    mv = db.query(AccountMove).one()
    assert (mv.from_account_id, mv.to_account_id, mv.amount) == (s["naya"].id, s["meezan"].id, 500_000)


def test_lending_from_several_pots_is_one_loan(db, setup):
    s, uid = setup, setup["u"].id
    t = _out(db, s, 1_800_000, "HASSAN RAZA")
    v = loans.sort_as_loan(db, uid, t.id, action=LoanAction.lend, person="Hassan",
                           shares=[(s["mess"].id, 1_500_000), (s["muhammad"].id, 300_000)])
    assert (v.loan.principal, v.loan.transaction_id, v.loan.pot_id) == (1_800_000, t.id, s["mess"].id)
    assert len(loans.list_registered(db, uid)) == 1 and _pots(db, s) == (0, 200_000, 1_000_000)
    assert loans.balances(db, uid) == []                       # never an "old loan sort to check"
    assert loans.adopt_sorted_loans(db, uid) == (0, 0, 0)      # nor adopted a second time
    # sorting it again, with other shares, replaces the loan and gives the pots back first
    loans.sort_as_loan(db, uid, t.id, action=LoanAction.lend, person="Hassan",
                       shares=[(s["mess"].id, 1_300_000), (s["muhammad"].id, 500_000)])
    assert _pots(db, s) == (200_000, 0, 1_000_000)
    [v] = loans.list_registered(db, uid)
    # deleting the loan sends the payment back to Review
    assert loans.delete_loan(db, uid, v.loan.id) == 1
    db.refresh(t)
    assert t.status == TxnStatus.pending and parts_of(db, t) == [] and _pots(db, s) == (1_500_000, 500_000, 1_000_000)
    ledger.check_invariant(db, uid)


def test_undo_removes_the_loan_unless_it_has_repayments(db, setup):
    s, uid = setup, setup["u"].id
    t = _out(db, s, 1_800_000)
    shares = [(s["mess"].id, 1_500_000), (s["muhammad"].id, 300_000)]
    v = loans.sort_as_loan(db, uid, t.id, action=LoanAction.lend, person="Hassan", shares=shares)
    p = loans.add_payment(db, uid, v.loan.id, amount=100_000)
    with pytest.raises(ledger.InvalidOperation, match="already has repayments"):
        ledger.unassign_transaction(db, uid, t.id)
    assert len(parts_of(db, t)) == 2
    loans.delete_payment(db, uid, v.loan.id, p.loan.payments[0].id)
    ledger.unassign_transaction(db, uid, t.id)
    assert loans.list_registered(db, uid) == [] and _pots(db, s)[:2] == (1_500_000, 500_000)


@pytest.mark.parametrize("keep", [False, True])
def test_paying_back_a_loan_from_several_pots(db, setup, keep):
    s, uid = setup, setup["u"].id
    b = loans.create_loan(db, uid, direction=LoanDirection.borrowed, person="Sam", principal=1_700_000, started_at=T0)
    t = _out(db, s, 1_800_000, "Sam")
    v = loans.sort_as_loan(db, uid, t.id, action=LoanAction.repay, loan_id=b.loan.id, keep_extra=keep,
                           shares=[(s["mess"].id, 1_500_000), (s["muhammad"].id, 300_000)])
    assert v.settled and [p.amount for p in v.loan.payments] == [1_700_000]   # one repayment, not one per pot
    owed_back = [x.outstanding for x in loans.list_registered(db, uid) if x.loan.direction == LoanDirection.lent]
    assert owed_back == ([] if keep else [100_000])
    spent = sum(p.amount for p in parts_of(db, t) if p.intent == Intent.other)
    assert spent == (100_000 if keep else 0) and _pots(db, s) == (0, 200_000, 1_000_000)
    assert loans.balances(db, uid) == []
    loans.delete_payment(db, uid, b.loan.id, v.loan.payments[0].id)   # the payment goes back to Review
    db.refresh(t)
    [left] = loans.list_registered(db, uid)
    assert t.status == TxnStatus.pending and left.outstanding == 1_700_000 and _pots(db, s)[:2] == (1_500_000, 500_000)


def test_settling_up_from_several_pots(db, setup):
    s, uid = setup, setup["u"].id
    a = loans.create_loan(db, uid, direction=LoanDirection.borrowed, person="Sam", principal=2_000_000, started_at=T0)
    loans.create_loan(db, uid, direction=LoanDirection.lent, person="Sam", principal=200_000, started_at=T0)
    t = _out(db, s, 1_800_000, "Sam")
    loans.sort_as_loan(db, uid, t.id, action=LoanAction.settle, person_id=a.loan.person_id,
                       shares=[(s["mess"].id, 1_500_000), (s["muhammad"].id, 300_000)])
    assert all(v.settled for v in loans.list_registered(db, uid)) and loans.balances(db, uid) == []
    ledger.unassign_transaction(db, uid, t.id)
    db.expire_all()
    assert sorted(v.outstanding for v in loans.list_registered(db, uid)) == [200_000, 2_000_000]


def test_it_counts_as_one_payment_with_its_label(db, setup):
    s, uid = setup, setup["u"].id
    t = _out(db, s, 1_800_000)
    food, other = labels.create(db, uid, "Event").id, labels.create(db, uid, "Society").id
    labels.set_label(db, uid, t.id, food)
    pay_from_pots(db, uid, t.id, Intent.purchase, [(s["mess"].id, 1_500_000), (s["muhammad"].id, 300_000)])
    r = reports.build(db, uid, "month", T0.date())
    assert (r.spent, r.count, r.biggest["amount"], r.biggest["transaction_id"]) == (1_800_000, 1, 1_800_000, t.id)
    assert [(x["label_id"], x["amount"], x["count"]) for x in r.by_label] == [(food, 1_800_000, 1)]
    labels.set_label(db, uid, t.id, other)   # changing it later reaches the reviews too
    assert [x["label_id"] for x in reports.build(db, uid, "month", T0.date()).by_label] == [other]


def test_api_pays_from_several_pots(client):
    h = signup(client)
    a, n, savings, everyday = setup_workspace(client, h)
    bal = {p["id"]: float(p["balance"]) for p in client.get("/pots", headers=h).json()}
    s0, e0 = bal[savings["id"]], bal[everyday["id"]]
    total = max(s0, e0) + min(s0, e0) / 2
    shares = [{"pot_id": savings["id"], "amount": f"{s0 if s0 >= e0 else s0 / 2:.2f}"},
              {"pot_id": everyday["id"], "amount": f"{e0 if e0 > s0 else e0 / 2:.2f}"}]
    new = lambda: client.post("/transactions", json={  # noqa: E731
        "account_id": a["id"], "amount": f"{total:.2f}", "direction": "debit", "occurred_at": "2026-11-16T10:00:00",
        "counterparty": "GIKI Events"}, headers=h).json()["transaction"]
    t = new()
    body = {"intent": "purchase", "pots": shares, "operation_id": "op-1"}
    r = client.post(f"/transactions/{t['id']}/assign", json=body, headers=h)
    assert r.status_code == 200, r.text
    assert [p["amount"] for p in r.json()["parts"]] == [x["amount"] for x in shares]
    again = client.post(f"/transactions/{t['id']}/assign", json=body, headers=h)   # a retry sorts it once
    assert again.status_code == 200 and [p["id"] for p in again.json()["parts"]] == [p["id"] for p in r.json()["parts"]]
    assert client.post(f"/transactions/{t['id']}/unassign", headers=h).status_code == 200
    r = client.post(f"/transactions/{t['id']}/loan", json={"action": "lend", "person": "Hassan", "pots": shares}, headers=h)
    assert r.status_code == 200, r.text
    row = next(x for x in client.get("/transactions", headers=h).json() if x["id"] == t["id"])
    assert [p["loan_person"] for p in row["parts"]] == ["Hassan", "Hassan"]
    assert client.post(f"/transactions/{t['id']}/loan", json={"action": "lend", "person": "Hassan"}, headers=h).status_code == 400
