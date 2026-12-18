"""Splitting one payment into several parts (REQ-REV-06..08). SCL SC-09, 16 Nov 2026."""
from datetime import datetime, timezone

import pytest

from app.models import AccountKind, Direction, Intent, LoanDirection, PotKind, Transaction, TxnStatus
from app.services import ledger, loans
from app.services.splits import Part, parts_of, split_transaction
from tests.conftest import make_user

T0 = datetime(2026, 11, 16, 9, 0, tzinfo=timezone.utc)


@pytest.fixture()
def s(db, user):
    acc = ledger.create_account(db, user.id, "Meezan", AccountKind.bank, 0)
    daily = ledger.create_pot(db, user.id, "Daily")
    rent = ledger.create_pot(db, user.id, "Rent")
    return dict(u=user, acc=acc, daily=daily, rent=rent, pending=ledger.system_pot(db, user.id, PotKind.pending))


def incoming(db, s, amount=10_000, who="Ali"):
    t, _ = ledger.record_transaction(db, s["u"].id, s["acc"].id, amount, Direction.credit, T0, counterparty=who)
    return t


def pot_bal(db, s, pot):
    return ledger.balances(db, s["u"].id).pots.get(pot.id, 0)


def test_split_income_into_two_pots(db, s):
    t = incoming(db, s)
    split_transaction(db, s["u"].id, t.id, [Part(6_000, Intent.income, s["rent"].id), Part(4_000, Intent.income, s["daily"].id)])
    assert (pot_bal(db, s, s["rent"]), pot_bal(db, s, s["daily"]), pot_bal(db, s, s["pending"])) == (6_000, 4_000, 0)
    ledger.check_invariant(db, s["u"].id)
    db.refresh(t)
    assert t.status == TxnStatus.assigned and len(parts_of(db, t)) == 2


def test_parts_must_add_up_and_be_positive(db, s):
    t = incoming(db, s)
    with pytest.raises(ledger.InvalidOperation, match="add up"):
        split_transaction(db, s["u"].id, t.id, [Part(6_000, Intent.income, s["rent"].id), Part(3_000, Intent.income, s["daily"].id)])
    with pytest.raises(ledger.InvalidOperation, match="more than zero"):
        split_transaction(db, s["u"].id, t.id, [Part(10_000, Intent.income, s["rent"].id), Part(0, Intent.income, s["daily"].id)])
    with pytest.raises(ledger.InvalidOperation, match="between"):
        split_transaction(db, s["u"].id, t.id, [Part(10_000, Intent.income, s["rent"].id)])
    assert pot_bal(db, s, s["pending"]) == 10_000  # nothing moved


def test_one_payment_repays_two_loans(db, s):
    a = loans.create_loan(db, s["u"].id, direction=LoanDirection.lent, person="Ali", principal=4_000, started_at=T0)
    b = loans.create_loan(db, s["u"].id, direction=LoanDirection.lent, person="Ali", principal=3_000, started_at=T0)
    t = incoming(db, s, 10_000)
    split_transaction(db, s["u"].id, t.id, [
        Part(4_000, Intent.loan_repayment, s["daily"].id, a.loan.id),
        Part(3_000, Intent.loan_repayment, s["daily"].id, b.loan.id),
        Part(3_000, Intent.income, s["rent"].id)])
    assert pot_bal(db, s, s["daily"]) == 7_000 and pot_bal(db, s, s["rent"]) == 3_000
    assert all(v.settled for v in loans.list_registered(db, s["u"].id))


def test_loan_part_over_what_is_owed_or_the_wrong_way(db, s):
    a = loans.create_loan(db, s["u"].id, direction=LoanDirection.lent, person="Ali", principal=4_000, started_at=T0)
    borrowed = loans.create_loan(db, s["u"].id, direction=LoanDirection.borrowed, person="Sam", principal=9_000, started_at=T0)
    t = incoming(db, s, 10_000)
    with pytest.raises(ledger.InvalidOperation, match="money in repays"):
        split_transaction(db, s["u"].id, t.id, [Part(5_000, Intent.loan_repayment, s["daily"].id, borrowed.loan.id), Part(5_000, Intent.income, s["rent"].id)])
    with pytest.raises(ledger.InvalidOperation, match="Choose which loan"):
        split_transaction(db, s["u"].id, t.id, [Part(5_000, Intent.loan_repayment, s["daily"].id), Part(5_000, Intent.income, s["rent"].id)])
    # Ali owed 40 and sent 50: paid off, and the 10 extra is owed back to Ali
    split_transaction(db, s["u"].id, t.id, [Part(5_000, Intent.loan_repayment, s["daily"].id, a.loan.id), Part(5_000, Intent.income, s["rent"].id)])
    ali = [v for v in loans.list_registered(db, s["u"].id) if v.loan.person == "Ali"]
    assert sorted((v.loan.direction.value, v.outstanding) for v in ali) == [("borrowed", 1_000), ("lent", 0)]


def test_undo_split_restores_pending_and_loans(db, s):
    a = loans.create_loan(db, s["u"].id, direction=LoanDirection.lent, person="Ali", principal=4_000, started_at=T0)
    t = incoming(db, s, 10_000)
    split_transaction(db, s["u"].id, t.id, [Part(4_000, Intent.loan_repayment, s["daily"].id, a.loan.id), Part(6_000, Intent.income, s["rent"].id)])
    ledger.unassign_transaction(db, s["u"].id, t.id)
    db.expire_all()  # the API reads with a fresh session per request
    assert pot_bal(db, s, s["pending"]) == 10_000 and pot_bal(db, s, s["daily"]) == 0 == pot_bal(db, s, s["rent"])
    assert parts_of(db, t) == [] and loans.list_registered(db, s["u"].id)[0].outstanding == 4_000
    ledger.check_invariant(db, s["u"].id)


def test_resplit_replaces_the_old_split_and_parts_cannot_be_undone_alone(db, s):
    t = incoming(db, s)
    split_transaction(db, s["u"].id, t.id, [Part(6_000, Intent.income, s["rent"].id), Part(4_000, Intent.income, s["daily"].id)])
    part = parts_of(db, t)[0]
    with pytest.raises(ledger.InvalidOperation, match="part of a split"):
        ledger.unassign_transaction(db, s["u"].id, part.id)
    split_transaction(db, s["u"].id, t.id, [Part(2_000, Intent.income, s["rent"].id), Part(8_000, Intent.income, s["daily"].id)])
    assert (pot_bal(db, s, s["rent"]), pot_bal(db, s, s["daily"])) == (2_000, 8_000) and len(parts_of(db, t)) == 2


def test_split_money_out(db, s):
    ledger.assign_transaction(db, s["u"].id, incoming(db, s, 50_000, "Boss").id, Intent.income, s["daily"].id)
    t, _ = ledger.record_transaction(db, s["u"].id, s["acc"].id, 9_000, Direction.debit, T0, counterparty="Shop")
    parts = [Part(6_000, Intent.purchase, s["daily"].id), Part(3_000, Intent.purchase, s["rent"].id)]
    with pytest.raises(ledger.InvalidOperation, match="Rent only has PKR 0"):   # REQ-LED-17
        split_transaction(db, s["u"].id, t.id, parts)
    ledger.reallocate(db, s["u"].id, s["daily"].id, s["rent"].id, 5_000)
    split_transaction(db, s["u"].id, t.id, parts)
    assert (pot_bal(db, s, s["daily"]), pot_bal(db, s, s["rent"])) == (39_000, 2_000)
    ledger.check_invariant(db, s["u"].id)


def test_transfers_and_other_users_pots_are_refused(db, s):
    other = make_user(db, "b@example.com")
    theirs = ledger.create_pot(db, other.id, "Theirs")
    t = incoming(db, s)
    with pytest.raises(ledger.InvalidOperation, match="doesn't fit"):
        split_transaction(db, s["u"].id, t.id, [Part(5_000, Intent.own_transfer, s["rent"].id), Part(5_000, Intent.income, s["daily"].id)])
    with pytest.raises(ledger.NotFound):
        split_transaction(db, s["u"].id, t.id, [Part(5_000, Intent.income, theirs.id), Part(5_000, Intent.income, s["daily"].id)])
