"""Pots with a home account, pot moves on own transfers, and registered loans (REQ-LED-12, REQ-CPY-06/07,
REQ-LON-04..08). SCL SC-06, 14 Nov 2026."""
from tests.conftest import first_account
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.models import AccountKind, Direction, Intent, LoanDirection, PotKind
from app.services import ingest, ledger, loans, moves
from tests.conftest import make_user

T0 = datetime(2026, 11, 14, 10, 0, tzinfo=timezone.utc)


def bal(db, uid):
    return ledger.balances(db, uid)


@pytest.fixture()
def setup(db, user):
    meezan = ledger.create_account(db, user.id, "Meezan", AccountKind.bank, 0)
    naya = ledger.create_account(db, user.id, "NayaPay", AccountKind.wallet, 0)
    mess = ledger.create_pot(db, user.id, "Mess", account_id=meezan.id)
    muhammad = ledger.create_pot(db, user.id, "Muhammad", account_id=meezan.id)
    food = ledger.create_pot(db, user.id, "Food", account_id=naya.id)
    # Meezan gets 20,000 income: 15,000 to Mess, 5,000 to Muhammad
    t, _ = ledger.record_transaction(db, user.id, meezan.id, 2_000_000, Direction.credit, T0)
    ledger.assign_transaction(db, user.id, t.id, Intent.income, mess.id)
    unalloc = ledger.system_pot(db, user.id, PotKind.unallocated)
    ledger.reallocate(db, user.id, mess.id, muhammad.id, 500_000)
    # NayaPay gets 10,000 into Food, so spending from Food has money to come from (REQ-LED-17)
    f, _ = ledger.record_transaction(db, user.id, naya.id, 1_000_000, Direction.credit, T0)
    ledger.assign_transaction(db, user.id, f.id, Intent.income, food.id)
    return dict(u=user, meezan=meezan, naya=naya, mess=mess, muhammad=muhammad, food=food, unalloc=unalloc)


def own_transfer(db, s, amount=300_000, at=T0 + timedelta(hours=1)):
    out, _ = ledger.record_transaction(db, s["u"].id, s["meezan"].id, amount, Direction.debit, at, counterparty="Me")
    inc, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, amount, Direction.credit,
                                       at + timedelta(seconds=20), counterparty="Me ")
    assert ingest.pair_own_transfer(db, s["u"].id, inc) == out.id
    db.refresh(out)
    return out, inc


# ---------------------------------------------------------------- home accounts
def test_pot_home_account_set_change_and_clear(db, setup):
    s = setup
    assert s["mess"].account_id == s["meezan"].id
    p = ledger.update_pot(db, s["u"].id, s["mess"].id, account_id=s["naya"].id)
    assert p.account_id == s["naya"].id
    p = ledger.update_pot(db, s["u"].id, s["mess"].id, name="Mess money")  # omitted: kept
    assert p.account_id == s["naya"].id
    assert ledger.update_pot(db, s["u"].id, s["mess"].id, account_id=None).account_id is None


def test_pot_cannot_live_in_someone_elses_account(db, setup):
    other = make_user(db, "b@example.com")
    theirs = ledger.create_account(db, other.id, "Theirs", AccountKind.bank, 0)
    with pytest.raises(ledger.NotFound):
        ledger.create_pot(db, setup["u"].id, "Sneaky", account_id=theirs.id)


# ---------------------------------------------------------------- own transfers move pots
def test_own_transfer_between_pot_accounts_asks_which_pots(db, setup):
    out, inc = own_transfer(db, setup)
    assert out.pot_move_pending is True and inc.pot_move_pending is False
    sug = ledger.suggest_transfer_pots(db, setup["u"].id, inc.id)
    assert (sug.from_pot, sug.to_pot, sug.amount) == (setup["mess"].id, setup["food"].id, 300_000)


def test_sorting_both_sides_by_hand_links_them_and_asks(db, setup):
    s = setup
    at = T0 + timedelta(hours=2)
    out, _ = ledger.record_transaction(db, s["u"].id, s["meezan"].id, 150_000, Direction.debit, at)
    inc, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 150_000, Direction.credit, at + timedelta(minutes=3))
    ledger.assign_transaction(db, s["u"].id, out.id, Intent.own_transfer)
    assert out.related_txn_id is None and out.pot_move_pending is False   # other side not sorted yet
    ledger.assign_transaction(db, s["u"].id, inc.id, Intent.own_transfer)
    db.refresh(out)
    assert out.related_txn_id == inc.id and out.pot_move_pending is True


def test_hand_sorted_sides_far_apart_are_not_linked(db, setup):
    s = setup
    out, _ = ledger.record_transaction(db, s["u"].id, s["meezan"].id, 150_000, Direction.debit, T0)
    inc, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 150_000, Direction.credit, T0 + timedelta(hours=5))
    for t in (out, inc):
        ledger.assign_transaction(db, s["u"].id, t.id, Intent.own_transfer)
    assert out.related_txn_id is None and inc.related_txn_id is None


def test_no_question_when_neither_account_holds_pots(db, user):
    a = ledger.create_account(db, user.id, "A", AccountKind.bank, 0)
    b = ledger.create_account(db, user.id, "B", AccountKind.wallet, 0)
    out, _ = ledger.record_transaction(db, user.id, a.id, 1000, Direction.debit, T0)
    inc, _ = ledger.record_transaction(db, user.id, b.id, 1000, Direction.credit, T0)
    ingest.pair_own_transfer(db, user.id, inc)
    db.refresh(out)
    assert out.intent == Intent.own_transfer and out.pot_move_pending is False


def test_moving_pots_shifts_money_and_keeps_totals(db, setup):
    s = setup
    out, _ = own_transfer(db, s)
    before = bal(db, s["u"].id)
    ledger.move_transfer_pots(db, s["u"].id, out.id, [ledger.PotMove(s["mess"].id, s["food"].id, 300_000)])
    after = bal(db, s["u"].id)
    assert after.pots[s["mess"].id] == before.pots[s["mess"].id] - 300_000
    assert after.pots[s["food"].id] == before.pots[s["food"].id] + 300_000
    assert after.accounts == before.accounts and after.total_accounts == after.total_pots
    db.refresh(out)
    assert out.pot_move_pending is False


def test_transfer_can_be_split_across_pots(db, setup):
    s = setup
    out, _ = own_transfer(db, s)
    ledger.move_transfer_pots(db, s["u"].id, out.id, [ledger.PotMove(s["mess"].id, s["food"].id, 200_000),
                                                     ledger.PotMove(s["muhammad"].id, s["unalloc"].id, 100_000)])
    b = bal(db, s["u"].id)
    assert b.pots[s["muhammad"].id] == 400_000 and b.pots[s["unalloc"].id] == 100_000


@pytest.mark.parametrize("bad", ["wrong_total", "wrong_source_account", "wrong_dest_account", "same_pot", "pending"])
def test_bad_pot_moves_are_refused(db, setup, bad):
    s = setup
    out, _ = own_transfer(db, s)
    pending = ledger.system_pot(db, s["u"].id, PotKind.pending)
    move = {
        "wrong_total": ledger.PotMove(s["mess"].id, s["food"].id, 100_000),
        "wrong_source_account": ledger.PotMove(s["food"].id, s["unalloc"].id, 300_000),   # Food is in NayaPay
        "wrong_dest_account": ledger.PotMove(s["mess"].id, s["muhammad"].id, 300_000),    # Muhammad is in Meezan
        "same_pot": ledger.PotMove(s["unalloc"].id, s["unalloc"].id, 300_000),
        "pending": ledger.PotMove(pending.id, s["food"].id, 300_000),
    }[bad]
    with pytest.raises(ledger.InvalidOperation):
        ledger.move_transfer_pots(db, s["u"].id, out.id, [move])
    db.refresh(out)
    assert out.pot_move_pending is True


def test_protected_pot_needs_confirmation(db, setup):
    s = setup
    ledger.update_pot(db, s["u"].id, s["muhammad"].id, protected=True)
    out, _ = own_transfer(db, s)
    move = [ledger.PotMove(s["muhammad"].id, s["food"].id, 300_000)]
    with pytest.raises(ledger.ProtectedPotError):
        ledger.move_transfer_pots(db, s["u"].id, out.id, move)
    ledger.move_transfer_pots(db, s["u"].id, out.id, move, confirm_protected=True)


def test_no_pot_changed_just_clears_the_question(db, setup):
    out, _ = own_transfer(db, setup)
    ledger.move_transfer_pots(db, setup["u"].id, out.id, [])
    db.refresh(out)
    assert out.pot_move_pending is False


def test_undo_reverses_moves_and_asks_again(db, setup):
    s = setup
    out, _ = own_transfer(db, s)
    before = bal(db, s["u"].id).pots
    ledger.move_transfer_pots(db, s["u"].id, out.id, [ledger.PotMove(s["mess"].id, s["food"].id, 300_000)])
    with pytest.raises(ledger.InvalidOperation):  # can't move twice
        ledger.move_transfer_pots(db, s["u"].id, out.id, [ledger.PotMove(s["mess"].id, s["food"].id, 300_000)])
    ledger.undo_transfer_pots(db, s["u"].id, out.id)
    assert bal(db, s["u"].id).pots == before
    db.refresh(out)
    assert out.pot_move_pending is True


def test_unsorting_a_transfer_undoes_its_pot_moves(db, setup):
    s = setup
    out, inc = own_transfer(db, s)
    before = bal(db, s["u"].id).pots
    ledger.move_transfer_pots(db, s["u"].id, out.id, [ledger.PotMove(s["mess"].id, s["food"].id, 300_000)])
    ledger.unassign_transaction(db, s["u"].id, out.id)
    assert bal(db, s["u"].id).pots[s["mess"].id] == before[s["mess"].id]
    db.refresh(out)
    assert out.pot_move_pending is False


def test_suggestion_remembers_the_last_transfer_between_the_same_accounts(db, setup):
    s = setup
    first, _ = own_transfer(db, s, at=T0 + timedelta(hours=1))
    ledger.move_transfer_pots(db, s["u"].id, first.id, [ledger.PotMove(s["muhammad"].id, s["food"].id, 300_000)])
    second, _ = own_transfer(db, s, amount=100_000, at=T0 + timedelta(hours=3))
    sug = ledger.suggest_transfer_pots(db, s["u"].id, second.id)
    assert (sug.from_pot, sug.to_pot, sug.amount) == (s["muhammad"].id, s["food"].id, 100_000)


# ---------------------------------------------------------------- registered loans
def test_borrowed_loan_shows_what_is_owed_out_of_its_pot(db, setup):
    s = setup
    v = loans.create_loan(db, s["u"].id, direction=LoanDirection.borrowed, person="Ali", principal=1_000_000,
                          started_at=T0, pot_id=s["mess"].id)
    assert v.outstanding == 1_000_000 and not v.settled
    assert loans.owed_by_pot(db, s["u"].id) == {s["mess"].id: 1_000_000}
    v = loans.add_payment(db, s["u"].id, v.loan.id, amount=400_000)
    assert v.outstanding == 600_000
    assert loans.owed_by_pot(db, s["u"].id) == {s["mess"].id: 600_000}
    v = loans.add_payment(db, s["u"].id, v.loan.id, amount=600_000)
    assert v.settled and loans.owed_by_pot(db, s["u"].id) == {}


def test_repaying_more_than_is_owed_leaves_the_extra_owed_back(db, setup):
    v = loans.create_loan(db, setup["u"].id, direction=LoanDirection.lent, person="Hassan", principal=50_000,
                          started_at=T0)
    v = loans.add_payment(db, setup["u"].id, v.loan.id, amount=60_000)
    assert v.settled and v.paid == 50_000
    extra = [x for x in loans.list_registered(db, setup["u"].id) if x.loan.id != v.loan.id]
    assert [(x.loan.direction, x.loan.person, x.outstanding) for x in extra] == [(LoanDirection.borrowed, "Hassan", 10_000)]


def test_linked_repayment_must_go_the_right_way_and_count_once(db, setup):
    s = setup
    lent = loans.create_loan(db, s["u"].id, direction=LoanDirection.lent, person="Hassan", principal=500_000,
                             started_at=T0)
    money_out, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 100_000, Direction.debit, T0)
    money_in, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 200_000, Direction.credit, T0)
    with pytest.raises(ledger.InvalidOperation):  # money out can't repay a loan you gave
        loans.add_payment(db, s["u"].id, lent.loan.id, transaction_id=money_out.id)
    v = loans.add_payment(db, s["u"].id, lent.loan.id, transaction_id=money_in.id)
    assert v.paid == 200_000 and v.loan.payments[0].paid_at is not None
    with pytest.raises(ledger.InvalidOperation):  # same transaction twice
        loans.add_payment(db, s["u"].id, lent.loan.id, transaction_id=money_in.id)
    v = loans.delete_payment(db, s["u"].id, lent.loan.id, v.loan.payments[0].id)
    assert v.paid == 0


def test_loan_amount_cannot_drop_below_repaid(db, setup):
    v = loans.create_loan(db, setup["u"].id, direction=LoanDirection.borrowed, person="Ali", principal=100_000,
                          started_at=T0)
    loans.add_payment(db, setup["u"].id, v.loan.id, amount=80_000)
    with pytest.raises(ledger.InvalidOperation):
        loans.update_loan(db, setup["u"].id, v.loan.id, principal=50_000)


def test_deleting_the_user_removes_loans(db, setup):
    loans.create_loan(db, setup["u"].id, direction=LoanDirection.borrowed, person="Ali", principal=100,
                      started_at=T0, pot_id=setup["mess"].id)
    ledger.delete_user(db, setup["u"].id)
    assert loans.list_registered(db, setup["u"].id) == []


# ---------------------------------------------------------------- API
@pytest.fixture()
def client(engine):
    from app.db import get_db
    from app.main import app
    from app.security import ip_limiter, login_limiter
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


def signup(c, email="me@example.com"):
    tok = c.post("/auth/register", json={"email": email, "password": "password123"}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


def test_api_pots_home_accounts_and_loans(client):
    h = signup(client)
    acc = client.post("/accounts", json={"name": "Meezan", "kind": "bank", "opening_balance": "20000"},
                      headers=h).json()
    pot = client.post("/pots", json={"account_id": first_account(client, h), "name": "Mess", "account_id": acc["id"]}, headers=h).json()
    assert pot["account_id"] == acc["id"]
    pots = {p["name"]: p for p in client.get("/pots", headers=h).json()}
    client.post("/reallocations", json={"from_pot": pots["Unallocated"]["id"], "to_pot": pot["id"], "amount": "8000"},
                headers=h)
    r = client.post("/loans", json={"direction": "borrowed", "person": "Ali", "amount": "3000", "pot_id": pot["id"]},
                    headers=h)
    assert r.status_code == 201 and r.json()["outstanding"] == "3000.00" and r.json()["pot_name"] == "Mess"
    mess = next(p for p in client.get("/pots", headers=h).json() if p["id"] == pot["id"])
    assert (mess["balance"], mess["owed"], mess["free"]) == ("8000.00", "3000.00", "5000.00")
    client.post("/loans", json={"direction": "lent", "person": "Hassan", "amount": "500"}, headers=h)
    summary = client.get("/loans", headers=h).json()
    assert (summary["i_owe"], summary["owed_to_me"]) == ("3000.00", "500.00")
    loan_id = r.json()["id"]
    r = client.post(f"/loans/{loan_id}/payments", json={"amount": "1000"}, headers=h)
    assert r.json()["outstanding"] == "2000.00"
    # clearing the home account with an explicit null
    assert client.patch(f"/pots/{pot['id']}", json={"account_id": None}, headers=h).json()["account_id"] is None
    # another user can't see or touch the loan
    h2 = signup(client, "other@example.com")
    assert client.get("/loans", headers=h2).json()["loans"] == []
    assert client.post(f"/loans/{loan_id}/payments", json={"amount": "1"}, headers=h2).status_code == 404
    assert client.get("/loans/from-transactions", headers=h).status_code == 200


def test_api_transfer_pot_question(client, engine):
    h = signup(client)
    a = client.post("/accounts", json={"name": "Meezan", "kind": "bank", "opening_balance": "10000"}, headers=h).json()
    b = client.post("/accounts", json={"name": "NayaPay", "kind": "wallet"}, headers=h).json()
    pots = {p["name"]: p for p in client.get("/pots", headers=h).json()}
    mess = client.post("/pots", json={"account_id": first_account(client, h), "name": "Mess", "account_id": a["id"]}, headers=h).json()
    food = client.post("/pots", json={"account_id": first_account(client, h), "name": "Food", "account_id": b["id"]}, headers=h).json()
    client.post("/reallocations", json={"from_pot": pots["Unallocated"]["id"], "to_pot": mess["id"],
                                        "amount": "10000"}, headers=h)
    when = "2026-11-14T15:00:00+05:00"
    out = client.post("/transactions", json={"account_id": a["id"], "amount": "2500", "direction": "debit",
                                             "occurred_at": when}, headers=h).json()["transaction"]
    inc = client.post("/transactions", json={"account_id": b["id"], "amount": "2500", "direction": "credit",
                                             "occurred_at": when}, headers=h).json()["transaction"]
    Session = sessionmaker(bind=engine)
    with Session() as db:
        from app.models import Transaction
        ingest.pair_own_transfer(db, db.get(Transaction, inc["id"]).user_id, db.get(Transaction, inc["id"]))
    waiting = client.get("/transfers/pending-pots", headers=h).json()
    assert len(waiting) == 1 and waiting[0]["suggestion"]["from_pot"] == mess["id"]
    assert waiting[0]["suggestion"]["to_pot"] == food["id"] and waiting[0]["amount"] == "2500.00"
    r = client.post(f"/transactions/{out['id']}/transfer-pots",
                    json={"moves": [{"from_pot": mess["id"], "to_pot": food["id"], "amount": "2500"}]}, headers=h)
    assert r.status_code == 200 and r.json()["pot_move_pending"] is False
    assert client.get("/transfers/pending-pots", headers=h).json() == []
    pots = {p["name"]: p["balance"] for p in client.get("/pots", headers=h).json()}
    assert (pots["Mess"], pots["Food"]) == ("7500.00", "2500.00")
    assert client.delete(f"/transactions/{out['id']}/transfer-pots", headers=h).json()["pot_move_pending"] is True


# ---------------------------------------------------------------- sorting a transaction as a loan (REQ-LON-09)
from app.services.loans import LoanAction  # noqa: E402


def test_money_out_sorted_as_lent_creates_the_loan(db, setup):
    s = setup
    t, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 50_000, Direction.debit, T0, counterparty="Hassan")
    v = loans.sort_as_loan(db, s["u"].id, t.id, action=LoanAction.lend, pot_id=s["food"].id)
    assert (v.loan.direction, v.loan.person, v.loan.principal, v.loan.transaction_id) == (
        LoanDirection.lent, "Hassan", 50_000, t.id)
    db.refresh(t)
    assert (t.intent, t.pot_id) == (Intent.loan_given, s["food"].id)
    assert loans.balances(db, s["u"].id) == []  # nothing left in the old, unlinked list


def test_money_in_sorted_as_borrowed_shows_owed_on_its_pot(db, setup):
    s = setup
    t, _ = ledger.record_transaction(db, s["u"].id, s["meezan"].id, 300_000, Direction.credit, T0, counterparty="Ali")
    v = loans.sort_as_loan(db, s["u"].id, t.id, action=LoanAction.borrow, pot_id=s["mess"].id, person="Ali Khan")
    assert v.loan.direction == LoanDirection.borrowed and v.loan.person == "Ali Khan"
    assert loans.owed_by_pot(db, s["u"].id) == {s["mess"].id: 300_000}


def test_repayment_sorted_in_review_is_recorded_on_the_loan(db, setup):
    s = setup
    borrowed = loans.create_loan(db, s["u"].id, direction=LoanDirection.borrowed, person="Ali", principal=300_000,
                                 started_at=T0, pot_id=s["mess"].id)
    t, _ = ledger.record_transaction(db, s["u"].id, s["meezan"].id, 100_000, Direction.debit, T0 + timedelta(days=1))
    v = loans.sort_as_loan(db, s["u"].id, t.id, action=LoanAction.repay, pot_id=s["mess"].id, loan_id=borrowed.loan.id)
    assert v.paid == 100_000 and v.loan.payments[0].transaction_id == t.id
    assert loans.owed_by_pot(db, s["u"].id) == {s["mess"].id: 200_000}


@pytest.mark.parametrize("case", ["lend_money_in", "borrow_money_out", "repay_wrong_way", "repay_no_loan"])
def test_loan_sorting_mistakes_are_refused_and_change_nothing(db, setup, case):
    s = setup
    lent = loans.create_loan(db, s["u"].id, direction=LoanDirection.lent, person="Hassan", principal=10_000, started_at=T0)
    out, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 20_000, Direction.debit, T0, counterparty="X")
    inc, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 20_000, Direction.credit, T0, counterparty="X")
    txn, kw = {
        "lend_money_in": (inc, dict(action=LoanAction.lend)),
        "borrow_money_out": (out, dict(action=LoanAction.borrow)),
        "repay_wrong_way": (out, dict(action=LoanAction.repay, loan_id=lent.loan.id)),  # money out can't repay a loan you gave
        "repay_no_loan": (inc, dict(action=LoanAction.repay)),
    }[case]
    with pytest.raises(ledger.InvalidOperation):
        loans.sort_as_loan(db, s["u"].id, txn.id, pot_id=s["food"].id, **kw)
    db.refresh(txn)
    assert txn.intent is None and len(loans.list_registered(db, s["u"].id)) == 1


def test_unsorting_a_loan_transaction_undoes_the_loan(db, setup):
    s = setup
    t, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 50_000, Direction.debit, T0, counterparty="Hassan")
    v = loans.sort_as_loan(db, s["u"].id, t.id, action=LoanAction.lend, pot_id=s["food"].id)
    back, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 20_000, Direction.credit, T0, counterparty="Hassan")
    loans.sort_as_loan(db, s["u"].id, back.id, action=LoanAction.repay, pot_id=s["food"].id, loan_id=v.loan.id)
    with pytest.raises(ledger.InvalidOperation):  # the loan has a repayment: remove that first
        ledger.unassign_transaction(db, s["u"].id, t.id)
    ledger.unassign_transaction(db, s["u"].id, back.id)
    assert loans.list_registered(db, s["u"].id)[0].paid == 0
    ledger.unassign_transaction(db, s["u"].id, t.id)
    assert loans.list_registered(db, s["u"].id) == []


def test_resorting_a_spend_as_a_loan(db, setup):
    s = setup
    t, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 50_000, Direction.debit, T0, counterparty="Hassan")
    ledger.assign_transaction(db, s["u"].id, t.id, Intent.purchase, s["food"].id)
    loans.sort_as_loan(db, s["u"].id, t.id, action=LoanAction.lend, pot_id=s["food"].id)
    db.refresh(t)
    assert t.intent == Intent.loan_given and len(loans.list_registered(db, s["u"].id)) == 1
    assert ledger.balances(db, s["u"].id).total_accounts == ledger.balances(db, s["u"].id).total_pots


def test_api_loans_only_through_the_loan_route(client):
    h = signup(client)
    a = client.post("/accounts", json={"name": "NayaPay", "kind": "wallet", "opening_balance": "1000"}, headers=h).json()
    pot = client.post("/pots", json={"account_id": first_account(client, h), "name": "Food"}, headers=h).json()
    un = next(p for p in client.get("/pots", headers=h).json() if p["kind"] == "unallocated")
    client.post("/reallocations", json={"from_pot": un["id"], "to_pot": pot["id"], "amount": "1000"}, headers=h)
    t = client.post("/transactions", json={"account_id": a["id"], "amount": "500", "direction": "debit",
                                           "occurred_at": "2026-11-14T12:00:00+05:00", "counterparty": "Hassan"},
                    headers=h).json()["transaction"]
    r = client.post(f"/transactions/{t['id']}/assign", json={"intent": "loan_given", "pot_id": pot["id"]}, headers=h)
    assert r.status_code == 422
    r = client.post(f"/transactions/{t['id']}/loan", json={"action": "lend", "pot_id": pot["id"],
                                                            "due_at": "2026-12-01T00:00:00"}, headers=h)
    assert r.status_code == 200
    body = r.json()
    assert body["transaction"]["intent"] == "loan_given" and body["loan"]["person"] == "Hassan"
    assert body["loan"]["transaction_id"] == t["id"] and body["loan"]["outstanding"] == "500.00"
    assert client.get("/loans", headers=h).json()["owed_to_me"] == "500.00"
    assert client.get("/loans/from-transactions", headers=h).json() == []


# ---------------------------------------------------------------- repayment guesses (REQ-LON-10) and older loans
from app.services import suggest  # noqa: E402


def test_money_back_from_the_same_person_is_guessed_as_repayment(db, setup):
    s = setup
    out, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 330_000, Direction.debit, T0, counterparty="Hassan Raza")
    lent = loans.sort_as_loan(db, s["u"].id, out.id, action=LoanAction.lend, pot_id=s["food"].id)
    back, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 330_000, Direction.credit,
                                        T0 + timedelta(days=3), counterparty="HASSAN RAZA")
    other, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 330_000, Direction.credit,
                                         T0 + timedelta(days=3), counterparty="Bilal")
    sug = {x.transaction_id: x for x in suggest.suggest_pending(db, s["u"].id)}
    g = sug[back.id]
    assert (g.loan_id, g.loan_action, g.intent, g.pot_id) == (lent.loan.id, "repay", Intent.loan_repayment, s["food"].id)
    assert "loan" in g.flags and "in full" in g.explanation and g.confidence > 0.8
    assert other.id not in sug or sug[other.id].loan_id is None   # different person: no guess
    db.refresh(back)
    assert back.intent is None   # a guess never sorts anything by itself (REQ-LON-03)


def test_partial_repayment_is_guessed_but_too_much_is_not(db, setup):
    s = setup
    loans.create_loan(db, s["u"].id, direction=LoanDirection.lent, person="Hassan", principal=100_000, started_at=T0)
    part, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 40_000, Direction.credit, T0, counterparty="Hassan")
    more, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 150_000, Direction.credit, T0, counterparty="Hassan")
    sug = {x.transaction_id: x for x in suggest.suggest_pending(db, s["u"].id)}
    assert sug[part.id].loan_id is not None and "leave Rs 600" in sug[part.id].explanation
    assert more.id not in sug or sug[more.id].loan_id is None


def test_paying_back_what_you_borrowed_is_guessed_too(db, setup):
    s = setup
    b = loans.create_loan(db, s["u"].id, direction=LoanDirection.borrowed, person="Ali", principal=50_000, started_at=T0)
    t, _ = ledger.record_transaction(db, s["u"].id, s["meezan"].id, 50_000, Direction.debit, T0, counterparty="ALI")
    g = {x.transaction_id: x for x in suggest.suggest_pending(db, s["u"].id)}[t.id]
    assert g.loan_id == b.loan.id and g.intent == Intent.loan_given


def test_a_shop_named_after_someone_is_not_their_repayment(db, setup):
    s = setup
    loans.create_loan(db, s["u"].id, direction=LoanDirection.borrowed, person="Ali", principal=300_000, started_at=T0)
    shop, _ = ledger.record_transaction(db, s["u"].id, s["meezan"].id, 45_000, Direction.debit, T0, counterparty="Ali Store")
    full, _ = ledger.record_transaction(db, s["u"].id, s["meezan"].id, 45_000, Direction.debit, T0, counterparty="ALI KHAN")
    sug = {x.transaction_id: x for x in suggest.suggest_pending(db, s["u"].id)}
    assert shop.id not in sug or sug[shop.id].loan_id is None
    assert sug[full.id].loan_id is not None


def test_older_loan_transactions_become_real_loans(db, setup):
    s = setup
    gave, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 330_000, Direction.debit, T0, counterparty="Hassan")
    back, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 100_000, Direction.credit, T0 + timedelta(days=1), counterparty="Hassan")
    stray, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 5_000, Direction.credit, T0, counterparty="Zain")
    ledger.assign_transaction(db, s["u"].id, gave.id, Intent.loan_given, s["food"].id)   # sorted the old way
    for t in (back, stray):
        ledger.assign_transaction(db, s["u"].id, t.id, Intent.loan_repayment, s["food"].id)
    assert loans.adopt_sorted_loans(db, s["u"].id) == (1, 1, 1)
    [v] = loans.list_registered(db, s["u"].id)
    assert (v.loan.person, v.loan.principal, v.paid, v.loan.transaction_id) == ("Hassan", 330_000, 100_000, gave.id)
    db.refresh(stray)   # fitted no loan: back in Review to sort again, not left on the old list
    assert stray.status == TxnStatus.pending and loans.balances(db, s["u"].id) == []
    assert loans.adopt_sorted_loans(db, s["u"].id) == (0, 0, 0)          # running again changes nothing


def test_one_old_loan_row_can_be_added_on_its_own(db, setup):
    s = setup
    hassan, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 24_000, Direction.debit, T0, counterparty="Hassan")
    petrol, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 500_000, Direction.debit, T0, counterparty="Petrol")
    for t in (hassan, petrol):
        ledger.assign_transaction(db, s["u"].id, t.id, Intent.loan_given, s["food"].id)
    assert loans.adopt_sorted_loans(db, s["u"].id, {hassan.id}) == (1, 0, 0)
    assert [v.loan.person for v in loans.list_registered(db, s["u"].id)] == ["Hassan"]
    ledger.unassign_transaction(db, s["u"].id, petrol.id)               # "Not a loan": back to Review
    assert loans.balances(db, s["u"].id) == []


# ---------------------------------------------------------------- a transfer always has both sides (REQ-CPY-09, -10)
from app.models import TxnStatus  # noqa: E402
from app.parsers.base import ParsedAlert  # noqa: E402


def test_transfer_with_no_other_side_is_refused_and_stays_in_review(db, setup):
    s = setup
    out, _ = ledger.record_transaction(db, s["u"].id, s["meezan"].id, 300_000, Direction.debit, T0, counterparty="H.ARIF")
    with pytest.raises(ledger.TransferNeedsOtherSide):
        ledger.complete_transfer(db, s["u"].id, out.id)
    db.refresh(out)
    assert out.status == TxnStatus.pending and out.intent is None


def test_choosing_the_account_adds_the_missing_side_and_asks_about_pots(db, setup):
    s = setup
    before = bal(db, s["u"].id)
    out, _ = ledger.record_transaction(db, s["u"].id, s["meezan"].id, 300_000, Direction.debit, T0, counterparty="H.ARIF")
    ledger.complete_transfer(db, s["u"].id, out.id, s["naya"].id)
    db.refresh(out)
    other = db.get(type(out), out.related_txn_id)
    assert (other.account_id, other.direction, other.amount, other.source) == (
        s["naya"].id, Direction.credit, 300_000, ledger.TRANSFER_LEG_SOURCE)
    assert out.intent == other.intent == Intent.own_transfer and out.pot_move_pending is True
    after = bal(db, s["u"].id)
    assert after.accounts[s["meezan"].id] == before.accounts[s["meezan"].id] - 300_000
    assert after.accounts[s["naya"].id] == before.accounts[s["naya"].id] + 300_000
    pending = ledger.system_pot(db, s["u"].id, PotKind.pending)
    assert after.pots.get(pending.id, 0) == before.pots.get(pending.id, 0)   # the two sides cancel out
    assert after.total_accounts == after.total_pots and ledger.unpaired_transfers(db, s["u"].id) == []


def test_choosing_the_account_links_a_side_already_in_tally_instead_of_adding_one(db, setup):
    s = setup
    out, _ = ledger.record_transaction(db, s["u"].id, s["meezan"].id, 300_000, Direction.debit, T0)
    inc, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 300_000, Direction.credit, T0 + timedelta(hours=3))
    before = db.query(type(out)).filter_by(user_id=s["u"].id, account_id=s["naya"].id).count()
    ledger.complete_transfer(db, s["u"].id, out.id, s["naya"].id)
    db.refresh(out)
    assert out.related_txn_id == inc.id
    n = db.query(type(out)).filter_by(user_id=s["u"].id, account_id=s["naya"].id).count()
    assert n == before   # nothing added


def test_late_alert_is_matched_to_the_side_added_by_hand_not_counted_twice(db, setup):
    s = setup
    out, _ = ledger.record_transaction(db, s["u"].id, s["meezan"].id, 300_000, Direction.debit, T0)
    ledger.complete_transfer(db, s["u"].id, out.id, s["naya"].id)
    balance = bal(db, s["u"].id).accounts[s["naya"].id]
    s["naya"].institution = "nayapay"
    db.commit()
    alert = ParsedAlert(source="email:nayapay", institution="nayapay", kind="received", amount=300_000,
                        direction=Direction.credit, occurred_at=T0 + timedelta(hours=2), reference="NP123")
    r = ingest.post_alert(db, s["u"], alert)
    assert r.outcome == ingest.Outcome.duplicate and r.transaction_id == out.related_txn_id
    assert bal(db, s["u"].id).accounts[s["naya"].id] == balance
    leg = db.get(type(out), out.related_txn_id)
    assert (leg.source, leg.external_ref) == ("email:nayapay", "NP123")
    assert ingest.post_alert(db, s["u"], alert).outcome == ingest.Outcome.duplicate   # and the same alert again
    assert bal(db, s["u"].id).accounts[s["naya"].id] == balance


def test_one_sided_transfers_from_before_are_listed_and_can_be_completed(db, setup):
    s = setup
    out, _ = ledger.record_transaction(db, s["u"].id, s["meezan"].id, 300_000, Direction.debit, T0)
    ledger.assign_transaction(db, s["u"].id, out.id, Intent.own_transfer)   # the old, one-sided way
    assert [t.id for t in ledger.unpaired_transfers(db, s["u"].id)] == [out.id]
    ledger.complete_transfer(db, s["u"].id, out.id, s["naya"].id)
    assert ledger.unpaired_transfers(db, s["u"].id) == []
    with pytest.raises(ledger.InvalidOperation):
        ledger.complete_transfer(db, s["u"].id, out.id, s["naya"].id)   # already linked


def test_transfer_cannot_go_to_its_own_account_or_someone_elses(db, setup):
    s = setup
    out, _ = ledger.record_transaction(db, s["u"].id, s["meezan"].id, 1000, Direction.debit, T0)
    with pytest.raises(ledger.InvalidOperation):
        ledger.complete_transfer(db, s["u"].id, out.id, s["meezan"].id)
    theirs = ledger.create_account(db, make_user(db, "c@example.com").id, "Theirs", AccountKind.bank, 0)
    with pytest.raises(ledger.NotFound):
        ledger.complete_transfer(db, s["u"].id, out.id, theirs.id)


def test_api_own_transfer_needs_its_other_side(client):
    h = signup(client)
    a = client.post("/accounts", json={"name": "Meezan", "kind": "bank", "opening_balance": "10000"}, headers=h).json()
    b = client.post("/accounts", json={"name": "NayaPay", "kind": "wallet"}, headers=h).json()
    t = client.post("/transactions", json={"account_id": a["id"], "amount": "3000", "direction": "debit",
                                           "occurred_at": "2026-11-15T01:03:00+05:00"}, headers=h).json()["transaction"]
    r = client.post(f"/transactions/{t['id']}/assign", json={"intent": "own_transfer"}, headers=h)
    assert r.status_code == 400 and "other side" in r.json()["detail"]
    assert client.post("/rules", json={"counterparty_text": "Me", "intent": "own_transfer"}, headers=h).status_code == 400
    r = client.post(f"/transactions/{t['id']}/transfer", json={"other_account_id": b["id"]}, headers=h)
    assert r.status_code == 200 and r.json()["intent"] == "own_transfer" and r.json()["related_txn_id"]
    bals = {x["name"]: x["balance"] for x in client.get("/accounts", headers=h).json()}
    assert bals == {"Meezan": "7000.00", "NayaPay": "3000.00"}
    assert client.get("/transfers/unpaired", headers=h).json() == []


# ---------------------------------------------------------------- settling up with a person (REQ-LON-14)
def test_paying_the_overall_difference_is_guessed_as_settling_up(db, setup):
    s = setup
    owe = loans.create_loan(db, s["u"].id, direction=LoanDirection.borrowed, person="Hassan Raza", principal=17_000, started_at=T0)
    owed = loans.create_loan(db, s["u"].id, direction=LoanDirection.lent, person="Hassan Raza", principal=7_000, started_at=T0)
    t, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 10_000, Direction.debit, T0, counterparty="Hassan Raza Shaikh")
    part, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 17_000, Direction.debit, T0, counterparty="Hassan Raza")
    sug = {x.transaction_id: x for x in suggest.suggest_pending(db, s["u"].id)}
    g = sug[t.id]
    assert (g.loan_action, g.person_id, g.loan_id) == ("settle", owe.loan.person_id, None)
    assert "Rs 100 overall" in g.explanation and "Settles everything" in g.explanation
    assert sug[part.id].loan_action == "repay" and sug[part.id].loan_id == owe.loan.id   # 170 still matches the one loan
    # sorting it clears both loans; the 100 is the only money that moved
    loans.sort_as_loan(db, s["u"].id, t.id, action=LoanAction.settle, pot_id=s["food"].id, person_id=g.person_id)
    db.expire_all()
    views = {v.loan.id: v for v in loans.list_registered(db, s["u"].id)}
    assert views[owe.loan.id].settled and views[owed.loan.id].settled
    # undoing the sort puts both loans back
    ledger.unassign_transaction(db, s["u"].id, t.id)
    db.expire_all()
    views = {v.loan.id: v for v in loans.list_registered(db, s["u"].id)}
    assert views[owe.loan.id].outstanding == 17_000 and views[owed.loan.id].outstanding == 7_000


def test_settling_up_needs_the_exact_net(db, setup):
    s = setup
    a = loans.create_loan(db, s["u"].id, direction=LoanDirection.borrowed, person="Sara", principal=17_000, started_at=T0)
    loans.create_loan(db, s["u"].id, direction=LoanDirection.lent, person="Sara", principal=7_000, started_at=T0)
    t, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 9_000, Direction.debit, T0, counterparty="Sara")
    with pytest.raises(ledger.InvalidOperation, match="needs exactly PKR 100"):
        loans.sort_as_loan(db, s["u"].id, t.id, action=LoanAction.settle, pot_id=s["food"].id, person_id=a.loan.person_id)
    back, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 10_000, Direction.credit, T0, counterparty="Sara")
    with pytest.raises(ledger.InvalidOperation, match="other way"):
        loans.sort_as_loan(db, s["u"].id, back.id, action=LoanAction.settle, pot_id=s["food"].id, person_id=a.loan.person_id)


# ---------------------------------------------------------------- pots can't pay what they don't hold (REQ-LED-17)
def test_an_empty_pot_cannot_pay_and_a_failed_resort_changes_nothing(db, setup):
    s = setup
    empty = ledger.create_pot(db, s["u"].id, "Empty", account_id=s["naya"].id)
    t, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 14_000, Direction.debit, T0, counterparty="Hassan")
    with pytest.raises(ledger.InvalidOperation, match="Empty only has PKR 0, so it can't pay PKR 140"):
        ledger.assign_transaction(db, s["u"].id, t.id, Intent.purchase, empty.id)
    with pytest.raises(ledger.InvalidOperation, match="Empty only has PKR 0"):
        loans.sort_as_loan(db, s["u"].id, t.id, action=LoanAction.lend, pot_id=empty.id)
    ledger.assign_transaction(db, s["u"].id, t.id, Intent.purchase, s["food"].id)
    for attempt in (lambda: ledger.reassign_transaction(db, s["u"].id, t.id, Intent.purchase, empty.id),
                    lambda: loans.sort_as_loan(db, s["u"].id, t.id, action=LoanAction.lend, pot_id=empty.id)):
        with pytest.raises(ledger.InvalidOperation):
            attempt()
        db.refresh(t)
        assert t.status == TxnStatus.assigned and t.pot_id == s["food"].id      # still sorted where it was
    # re-sorting within the same pot uses the money the payment already took
    ledger.reallocate(db, s["u"].id, s["food"].id, s["unalloc"].id, ledger.balances(db, s["u"].id).pots[s["food"].id])
    loans.sort_as_loan(db, s["u"].id, t.id, action=LoanAction.lend, pot_id=s["food"].id)
    ledger.check_invariant(db, s["u"].id)


# ---------------------------------------------------------------- correcting transfers sorted the wrong way
def test_sending_one_side_of_a_transfer_back_sends_both(db, setup):
    s = setup
    out, inc = own_transfer(db, s)
    ledger.unassign_transaction(db, s["u"].id, inc.id)
    db.refresh(out), db.refresh(inc)
    for t in (out, inc):
        assert t.status == TxnStatus.pending and t.intent is None and t.related_txn_id is None
    ledger.complete_transfer(db, s["u"].id, out.id)   # sorting it again links the same two sides
    db.refresh(out), db.refresh(inc)
    assert out.related_txn_id == inc.id and inc.intent == Intent.own_transfer


def test_resending_a_transfer_with_a_side_tally_added_does_not_add_another(db, setup):
    s = setup
    out, _ = ledger.record_transaction(db, s["u"].id, s["meezan"].id, 300_000, Direction.debit, T0)
    ledger.complete_transfer(db, s["u"].id, out.id, s["naya"].id)
    db.refresh(out)
    leg_id = out.related_txn_id
    ledger.unassign_transaction(db, s["u"].id, out.id)
    n = db.query(type(out)).filter_by(user_id=s["u"].id, account_id=s["naya"].id).count()
    ledger.complete_transfer(db, s["u"].id, out.id, s["naya"].id)
    db.refresh(out)
    assert out.related_txn_id == leg_id
    assert db.query(type(out)).filter_by(user_id=s["u"].id, account_id=s["naya"].id).count() == n


def test_transfer_sorted_as_spending_and_income_is_found_and_fixed(db, setup):
    s = setup
    before = bal(db, s["u"].id)
    out, _ = ledger.record_transaction(db, s["u"].id, s["meezan"].id, 300_000, Direction.debit, T0 + timedelta(hours=1))
    inc, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 300_000, Direction.credit,
                                       T0 + timedelta(hours=1, minutes=2))
    ledger.assign_transaction(db, s["u"].id, out.id, Intent.purchase, s["mess"].id)
    ledger.assign_transaction(db, s["u"].id, inc.id, Intent.income, s["food"].id)
    assert [(a.id, b.id) for a, b in ledger.suspected_transfers(db, s["u"].id)] == [(out.id, inc.id)]
    ledger.link_as_transfer(db, s["u"].id, out.id, inc.id)
    db.refresh(out), db.refresh(inc)
    assert out.intent == inc.intent == Intent.own_transfer and out.related_txn_id == inc.id
    after = bal(db, s["u"].id)
    assert after.pots[s["mess"].id] == before.pots[s["mess"].id]   # the "spending" is given back
    assert after.pots[s["food"].id] == before.pots[s["food"].id]   # and the "income" taken out
    assert ledger.suspected_transfers(db, s["u"].id) == []


def test_sorting_one_side_as_transfer_moves_the_other_side_out_of_income(db, setup):
    s = setup
    out, _ = ledger.record_transaction(db, s["u"].id, s["meezan"].id, 300_000, Direction.debit, T0 + timedelta(hours=1))
    inc, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 300_000, Direction.credit,
                                       T0 + timedelta(hours=1, minutes=2))
    ledger.assign_transaction(db, s["u"].id, inc.id, Intent.income, s["food"].id)
    n = db.query(type(out)).filter_by(user_id=s["u"].id, account_id=s["naya"].id).count()
    ledger.complete_transfer(db, s["u"].id, out.id)
    db.refresh(inc)
    assert inc.intent == Intent.own_transfer and inc.related_txn_id == out.id
    assert db.query(type(out)).filter_by(user_id=s["u"].id, account_id=s["naya"].id).count() == n


def test_ambiguous_or_mismatched_pairs_are_not_suggested(db, setup):
    s = setup
    at = T0 + timedelta(hours=1)
    out, _ = ledger.record_transaction(db, s["u"].id, s["meezan"].id, 300_000, Direction.debit, at)
    ledger.assign_transaction(db, s["u"].id, out.id, Intent.purchase, s["mess"].id)
    for k in (1, 2):   # two possible incoming sides: leave it to the user
        i, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 300_000, Direction.credit,
                                         at + timedelta(minutes=k), counterparty=f"x{k}")
        ledger.assign_transaction(db, s["u"].id, i.id, Intent.income, s["food"].id)
    assert ledger.suspected_transfers(db, s["u"].id) == []
    with pytest.raises(ledger.InvalidOperation):
        ledger.link_as_transfer(db, s["u"].id, out.id, out.id)


def _old_style_sent_back(db, s, side, other):
    """What sending one side back to Review did before 24 Nov: that side pending, the other side
    still sorted as a transfer, and the two still linked."""
    ledger.unassign_transaction(db, s["u"].id, side.id)   # (now sends both back)
    side.related_txn_id, other.related_txn_id = other.id, side.id
    ledger.assign_transaction(db, s["u"].id, other.id, Intent.own_transfer)
    db.commit()


def test_side_left_linked_by_the_old_send_back_can_be_sorted_again_and_asks_about_pots(db, setup):
    s = setup
    out, inc = own_transfer(db, s)
    _old_style_sent_back(db, s, inc, out)
    ledger.complete_transfer(db, s["u"].id, inc.id, s["meezan"].id)   # was: "already linked to another one"
    db.refresh(out), db.refresh(inc)
    assert inc.intent == out.intent == Intent.own_transfer and inc.related_txn_id == out.id
    assert out.pot_move_pending is True   # the pot question comes back
    n = db.query(type(out)).filter_by(user_id=s["u"].id).count()
    assert ledger.unpaired_transfers(db, s["u"].id) == [] and n == db.query(type(out)).filter_by(user_id=s["u"].id).count()


def test_stale_link_to_a_different_account_is_undone_and_the_old_side_goes_to_review(db, setup):
    s = setup
    askari = ledger.create_account(db, s["u"].id, "Askari", AccountKind.bank, 0)
    out, inc = own_transfer(db, s)
    _old_style_sent_back(db, s, inc, out)
    ledger.complete_transfer(db, s["u"].id, inc.id, askari.id)   # it really came from Askari
    db.refresh(out), db.refresh(inc)
    assert out.status == TxnStatus.pending and out.related_txn_id is None   # the Meezan side is back in Review
    other = db.get(type(out), inc.related_txn_id)
    assert other.account_id == askari.id and inc.intent == Intent.own_transfer


# ---------------------------------------------------------------- pots moved first, bank transfer after
def _two_reserves(db):
    u = make_user(db, "reserve@example.com")
    a = ledger.create_account(db, u.id, "Askari", AccountKind.bank, 2_000_000)
    n = ledger.create_account(db, u.id, "NayaPay", AccountKind.wallet, 0)
    ra = ledger.create_pot(db, u.id, "Reserve A", protected=True, account_id=a.id)
    rn = ledger.create_pot(db, u.id, "Reserve N", protected=True, account_id=n.id)
    ledger.reallocate(db, u.id, ledger.system_pot(db, u.id, PotKind.unallocated).id, ra.id, 1_500_000)
    return u, a, n, ra, rn


def _bank_transfer(db, u, a, n, amount=1_000_000):
    out, _ = ledger.record_transaction(db, u.id, a.id, amount, Direction.debit, T0)
    ledger.record_transaction(db, u.id, n.id, amount, Direction.credit, T0 + timedelta(minutes=1))
    ledger.complete_transfer(db, u.id, out.id)
    db.refresh(out)
    return out


def test_transfer_after_pot_move_closes_the_todo_and_asks_nothing(db):
    u, a, n, ra, rn = _two_reserves(db)
    ledger.reallocate(db, u.id, ra.id, rn.id, 1_000_000, confirm_protected=True)
    assert len(moves.open_moves(db, u.id)) == 1          # "move PKR 10,000 from Askari to NayaPay"
    out = _bank_transfer(db, u, a, n)
    assert out.pot_move_pending is False                  # pots already moved: not asked twice
    assert moves.open_moves(db, u.id) == []
    b = bal(db, u.id)
    assert (b.pots[ra.id], b.pots[rn.id]) == (500_000, 1_000_000)
    assert (b.accounts[a.id], b.accounts[n.id]) == (1_000_000, 1_000_000)


def test_transfer_pot_move_cannot_take_more_than_the_pot_holds(db):
    u, a, n, ra, rn = _two_reserves(db)
    out = _bank_transfer(db, u, a, n, 2_000_000)
    with pytest.raises(ledger.InvalidOperation, match="only has PKR 15,000"):
        ledger.move_transfer_pots(db, u.id, out.id, [ledger.PotMove(ra.id, rn.id, 2_000_000)], confirm_protected=True)
    with pytest.raises(ledger.InvalidOperation):   # split rows from the same pot count together
        ledger.move_transfer_pots(db, u.id, out.id, [ledger.PotMove(ra.id, rn.id, 1_000_000),
                                                     ledger.PotMove(ra.id, rn.id, 1_000_000)], confirm_protected=True)


# ---------------------------------------------------------------- failsafe: undone transfers never leave pot moves behind
def _askari_meezan(db):
    u = make_user(db, "undo@example.com")
    a = ledger.create_account(db, u.id, "Askari", AccountKind.bank, 0)
    m = ledger.create_account(db, u.id, "Meezan", AccountKind.bank, 0)
    pa = ledger.create_pot(db, u.id, "Savings A", account_id=a.id)
    pm = ledger.create_pot(db, u.id, "Savings M", account_id=m.id)
    t, _ = ledger.record_transaction(db, u.id, a.id, 5_000_000, Direction.credit, T0)
    ledger.assign_transaction(db, u.id, t.id, Intent.income, pa.id)
    out, _ = ledger.record_transaction(db, u.id, a.id, 1_000_000, Direction.debit, T0 + timedelta(hours=1))
    inc, _ = ledger.record_transaction(db, u.id, m.id, 1_000_000, Direction.credit, T0 + timedelta(hours=1, minutes=1))
    ledger.complete_transfer(db, u.id, out.id)
    db.refresh(out)
    ledger.move_transfer_pots(db, u.id, out.id, [ledger.PotMove(pa.id, pm.id, 1_000_000)])
    return u, a, m, pa, pm, out, inc


def _pots_match_accounts(db, u, a, m, pa, pm):
    b = bal(db, u.id)
    return b.accounts[a.id] == b.pots[pa.id] and b.accounts[m.id] == b.pots[pm.id]


def test_undo_then_sort_again_and_move_pots_again_counts_once(db):
    u, a, m, pa, pm, out, inc = _askari_meezan(db)
    ledger.unassign_transaction(db, u.id, inc.id)          # undo from the receiving side
    ledger.complete_transfer(db, u.id, inc.id)
    db.refresh(out)
    assert out.pot_move_pending is True
    ledger.move_transfer_pots(db, u.id, out.id, [ledger.PotMove(pa.id, pm.id, 1_000_000)])
    assert _pots_match_accounts(db, u, a, m, pa, pm)
    assert ledger.repair_transfer_pots(db, u.id) == 0


def test_pot_moves_of_a_transfer_that_no_longer_stands_are_reversed(db):
    """A link broken outside the normal undo (older data, a bug) leaves pot moves behind: the
    failsafe reverses them, and pots match their accounts again."""
    u, a, m, pa, pm, out, inc = _askari_meezan(db)
    out.related_txn_id = inc.related_txn_id = None        # simulate the old bug
    out.status = inc.status = ledger.TxnStatus.pending
    db.commit()
    assert ledger.repair_transfer_pots(db, u.id) == 1
    b = bal(db, u.id)
    assert (b.pots[pa.id], b.pots[pm.id]) == (5_000_000, 0)
    assert ledger.repair_transfer_pots(db, u.id) == 0      # nothing twice


def test_discarding_a_side_takes_its_pot_moves_with_it(db):
    u, a, m, pa, pm, out, inc = _askari_meezan(db)
    ledger.unassign_transaction(db, u.id, out.id)
    ledger.discard_transaction(db, u.id, inc.id)
    b = bal(db, u.id)
    assert (b.pots[pa.id], b.pots[pm.id]) == (5_000_000, 0)


def test_moving_pots_back_cancels_the_open_move_money_todo(db):
    u = make_user(db, "back@example.com")
    a = ledger.create_account(db, u.id, "Askari", AccountKind.bank, 0)
    m = ledger.create_account(db, u.id, "Meezan", AccountKind.bank, 0)
    pa = ledger.create_pot(db, u.id, "A", account_id=a.id)
    pm = ledger.create_pot(db, u.id, "M", account_id=m.id)
    t, _ = ledger.record_transaction(db, u.id, a.id, 3_000_000, Direction.credit, T0)
    ledger.assign_transaction(db, u.id, t.id, Intent.income, pa.id)
    ledger.reallocate(db, u.id, pa.id, pm.id, 1_000_000)   # to-do: move 10,000 Askari -> Meezan
    ledger.reallocate(db, u.id, pm.id, pa.id, 1_000_000)   # changed my mind: moved the pots back
    assert moves.open_moves(db, u.id) == []
    ledger.reallocate(db, u.id, pa.id, pm.id, 1_000_000)
    ledger.reallocate(db, u.id, pm.id, pa.id, 400_000)
    assert [(x.from_account_id, x.to_account_id, x.amount) for x in moves.open_moves(db, u.id)] == [(a.id, m.id, 600_000)]


# ---------------------------------------------------------------- undoing a sort keeps pots in step (Dec 2026)
def test_income_already_moved_on_cannot_be_sent_back_to_review(db, setup):
    """The income went into Mess and 5,000 of it moved on to Muhammad: taking 20,000 back out of Mess
    would leave Mess at -5,000 while Muhammad still has the 5,000, so the pots would hold more than Meezan."""
    s, uid = setup, setup["u"].id
    from app.models import Transaction
    t = db.query(Transaction).filter_by(account_id=s["meezan"].id).one()
    with pytest.raises(ledger.InvalidOperation, match="count that money twice"):
        ledger.check_unsort_cover(db, uid, t)
    # re-sorting it into another pot would count it twice as well
    with pytest.raises(ledger.InvalidOperation, match="Mess"):
        ledger.reassign_transaction(db, uid, t.id, Intent.income, s["muhammad"].id)
    # once the money is back in Mess it can be sent back to Review
    ledger.reallocate(db, uid, s["muhammad"].id, s["mess"].id, 500_000)
    ledger.check_unsort_cover(db, uid, t)
    ledger.unassign_transaction(db, uid, t.id)
    b = bal(db, uid)
    assert b.pots[s["mess"].id] == 0 and b.total_accounts == b.total_pots


def test_resorting_income_into_the_same_pot_is_always_fine(db, setup):
    s, uid = setup, setup["u"].id
    from app.models import Transaction
    t = db.query(Transaction).filter_by(account_id=s["meezan"].id).one()
    ledger.reassign_transaction(db, uid, t.id, Intent.other, s["mess"].id)
    assert bal(db, uid).pots[s["mess"].id] == 1_500_000


def test_spending_can_always_go_back_to_review(db, setup):
    s, uid = setup, setup["u"].id
    t, _ = ledger.record_transaction(db, uid, s["naya"].id, 100_000, Direction.debit, T0 + timedelta(hours=2))
    ledger.assign_transaction(db, uid, t.id, Intent.purchase, s["food"].id)
    ledger.check_unsort_cover(db, uid, t)
    ledger.unassign_transaction(db, uid, t.id)
    assert ledger.pending_by_account(db, uid) == {s["naya"].id: -100_000}


def test_set_pot_balances_starts_fresh_and_keeps_totals(db, setup):
    s, uid = setup, setup["u"].id
    # simulate the out-of-step state: Mess claims 6,000 that Meezan doesn't have (Not in a pot goes -6,000)
    ledger._post(db, uid, "broken", ledger.EntryKind.reallocation, [],
                 [(s["mess"].id, 600_000), (s["unalloc"].id, -600_000)])
    db.commit()
    b = bal(db, uid)
    assert b.pots[s["unalloc"].id] == -600_000
    ledger.set_pot_balances(db, uid, {s["mess"].id: 1_500_000, s["muhammad"].id: 500_000})
    b = bal(db, uid)
    assert b.pots[s["mess"].id] == 1_500_000 and b.pots[s["unalloc"].id] == 0
    assert b.total_accounts == b.total_pots
    # can't claim more than Meezan has
    with pytest.raises(ledger.InvalidOperation, match="Meezan"):
        ledger.set_pot_balances(db, uid, {s["mess"].id: 1_600_000})
    # protected pots need a yes before they go down
    ledger.update_pot(db, uid, s["muhammad"].id, protected=True)
    with pytest.raises(ledger.ProtectedPotError):
        ledger.set_pot_balances(db, uid, {s["muhammad"].id: 0})
    ledger.set_pot_balances(db, uid, {s["muhammad"].id: 0}, confirm_protected=True)
    assert bal(db, uid).pots[s["unalloc"].id] == 500_000


def test_api_set_pot_balances_and_unsort_guard(client):
    h = signup(client)
    acct = client.post("/accounts", json={"name": "Meezan", "kind": "bank", "opening_balance": "1000"}, headers=h).json()
    pot = client.post("/pots", json={"name": "Savings", "account_id": acct["id"]}, headers=h).json()
    r = client.post("/pots/balances", json={"pots": [{"pot_id": pot["id"], "amount": "400"}]}, headers=h)
    assert r.status_code == 200 and r.json() == {"changed": True}
    assert client.post("/pots/balances", json={"pots": [{"pot_id": pot["id"], "amount": "5000"}]},
                       headers=h).status_code >= 400
    accts = client.get("/accounts", headers=h).json()
    assert accts[0]["unsorted"] == "0.00"


def test_old_loan_sorts_can_be_cleared_without_changing_them(db, setup):
    s = setup
    a, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 24_000, Direction.debit, T0, counterparty="Hassan")
    b, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, 35_000, Direction.debit, T0, counterparty="Campus Store")
    for t in (a, b):
        ledger.assign_transaction(db, s["u"].id, t.id, Intent.loan_given, s["food"].id)
    assert loans.hide_old_loans(db, s["u"].id, {a.id}) == 1
    assert [x.name for x in loans.balances(db, s["u"].id)] == ["Campus Store"]
    assert loans.hide_old_loans(db, s["u"].id) == 1
    assert loans.balances(db, s["u"].id) == []
    db.refresh(a)
    assert a.intent == Intent.loan_given and a.pot_id == s["food"].id   # still sorted, not sent to Review
    assert loans.adopt_sorted_loans(db, s["u"].id) == (0, 0, 0)          # and Add all leaves them alone
