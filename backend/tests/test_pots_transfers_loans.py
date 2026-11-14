"""Pots with a home account, pot moves on own transfers, and registered loans (REQ-POT-08, REQ-TRF-04/05,
REQ-LON-06..10). Product-owner feedback, 14 Nov 2026."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.models import AccountKind, Direction, Intent, LoanDirection, PotKind
from app.services import ingest, ledger, loans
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


def test_repayment_cannot_exceed_what_is_owed(db, setup):
    v = loans.create_loan(db, setup["u"].id, direction=LoanDirection.lent, person="Hassan", principal=50_000,
                          started_at=T0)
    with pytest.raises(ledger.InvalidOperation):
        loans.add_payment(db, setup["u"].id, v.loan.id, amount=60_000)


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
    pot = client.post("/pots", json={"name": "Mess", "account_id": acc["id"]}, headers=h).json()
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
    mess = client.post("/pots", json={"name": "Mess", "account_id": a["id"]}, headers=h).json()
    food = client.post("/pots", json={"name": "Food", "account_id": b["id"]}, headers=h).json()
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
