"""Loans page clean-up (Dec 2026): picking people, overpayments, and nothing left behind as an old loan."""
from datetime import timedelta

import pytest

from app.models import Direction, Intent, LoanDirection, Person, TxnStatus
from app.services import ledger, loans, suggest
from app.services.loans import LoanAction
from tests.test_pots_transfers_loans import T0, setup  # noqa: F401 - fixture


def _out(db, s, amount, who="HASSAN RAZA SHAIKH", days=0):
    t, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, amount, Direction.debit, T0 + timedelta(days=days), counterparty=who)
    return t


def _in(db, s, amount, who="HASSAN RAZA SHAIKH", days=1):
    t, _ = ledger.record_transaction(db, s["u"].id, s["naya"].id, amount, Direction.credit, T0 + timedelta(days=days), counterparty=who)
    return t


def test_new_loan_can_go_to_someone_already_on_the_list(db, setup):
    s = setup
    hassan = loans.create_loan(db, s["u"].id, direction=LoanDirection.lent, person="Hassan Raza", principal=10_000, started_at=T0)
    v = loans.sort_as_loan(db, s["u"].id, _out(db, s, 20_000).id, action=LoanAction.lend, pot_id=s["food"].id,
                           person_id=hassan.loan.person_id)
    assert (v.loan.person, v.loan.person_id) == ("Hassan Raza", hassan.loan.person_id)
    assert db.query(Person).count() == 1   # the bank's "HASSAN RAZA SHAIKH" never became a second Hassan


def test_overpaid_repayment_keeps_the_loan_and_owes_the_extra_back(db, setup):
    s = setup
    lent = loans.sort_as_loan(db, s["u"].id, _out(db, s, 68_500).id, action=LoanAction.lend, pot_id=s["food"].id, person="Hassan")
    back = _in(db, s, 70_000)
    loans.sort_as_loan(db, s["u"].id, back.id, action=LoanAction.repay, pot_id=s["food"].id, loan_id=lent.loan.id)
    views = {v.loan.direction: v for v in loans.list_registered(db, s["u"].id)}
    assert views[LoanDirection.lent].settled and views[LoanDirection.lent].paid == 68_500
    extra = views[LoanDirection.borrowed]
    assert (extra.loan.person, extra.outstanding, extra.loan.note) == ("Hassan", 1_500, loans.EXTRA_NOTE)
    # undoing the repayment undoes the extra too
    ledger.unassign_transaction(db, s["u"].id, back.id)
    assert [(v.loan.direction, v.outstanding) for v in loans.list_registered(db, s["u"].id)] == [(LoanDirection.lent, 68_500)]


def test_overpaid_repayment_extra_can_be_kept_in_a_pot(db, setup):
    s = setup
    lent = loans.sort_as_loan(db, s["u"].id, _out(db, s, 68_500).id, action=LoanAction.lend, pot_id=s["food"].id, person="Hassan")
    back = _in(db, s, 70_000)
    before = ledger.balances(db, s["u"].id).pots
    v = loans.sort_as_loan(db, s["u"].id, back.id, action=LoanAction.repay, pot_id=s["food"].id, loan_id=lent.loan.id,
                           keep_extra=True, extra_pot_id=s["unalloc"].id)
    assert v.settled and v.paid == 68_500
    # nothing is owed back: the only loan is the paid-off one
    assert [x.loan.direction for x in loans.list_registered(db, s["u"].id)] == [LoanDirection.lent]
    from app.services import splits
    parts = splits.parts_of(db, back)
    assert sorted((p.intent, p.pot_id, p.amount) for p in parts) == sorted(
        [(Intent.loan_repayment, s["food"].id, 68_500), (Intent.other, s["unalloc"].id, 1_500)])
    after = ledger.balances(db, s["u"].id).pots
    assert (after[s["unalloc"].id] - before[s["unalloc"].id], after[s["food"].id] - before[s["food"].id]) == (1_500, 68_500)
    # undoing the sort undoes both parts and the repayment
    ledger.unassign_transaction(db, s["u"].id, back.id)
    assert [(x.loan.direction, x.outstanding) for x in loans.list_registered(db, s["u"].id)] == [(LoanDirection.lent, 68_500)]


def test_keeping_the_extra_needs_something_still_owed(db, setup):
    s = setup
    lent = loans.sort_as_loan(db, s["u"].id, _out(db, s, 68_500).id, action=LoanAction.lend, pot_id=s["food"].id, person="Hassan")
    loans.sort_as_loan(db, s["u"].id, _in(db, s, 68_500).id, action=LoanAction.repay, pot_id=s["food"].id, loan_id=lent.loan.id)
    with pytest.raises(ledger.InvalidOperation, match="Nothing is left"):
        loans.sort_as_loan(db, s["u"].id, _in(db, s, 1_000, days=2).id, action=LoanAction.repay, pot_id=s["food"].id,
                           loan_id=lent.loan.id, keep_extra=True)


def test_a_rounded_up_repayment_is_still_guessed(db, setup):
    s = setup
    lent = loans.create_loan(db, s["u"].id, direction=LoanDirection.lent, person="Hassan Raza", principal=68_500, started_at=T0)
    back = _in(db, s, 70_000, who="HASSAN RAZA")
    g = {x.transaction_id: x for x in suggest.suggest_pending(db, s["u"].id)}[back.id]
    assert g.loan_id == lent.loan.id and "Rs 15 extra" in g.explanation


def test_deleting_a_loan_sends_its_transactions_back_to_review(db, setup):
    s = setup
    gave = _out(db, s, 50_000)
    v = loans.sort_as_loan(db, s["u"].id, gave.id, action=LoanAction.lend, pot_id=s["food"].id, person="Qudsia")
    back = _in(db, s, 20_000)
    loans.sort_as_loan(db, s["u"].id, back.id, action=LoanAction.repay, pot_id=s["food"].id, loan_id=v.loan.id)
    assert loans.delete_loan(db, s["u"].id, v.loan.id) == 2
    for t in (gave, back):
        db.refresh(t)
        assert t.status == TxnStatus.pending and t.intent is None
    assert loans.balances(db, s["u"].id) == []   # not left behind under "Sorted as loans before"


def test_removing_a_repayment_sends_it_back_to_review(db, setup):
    s = setup
    v = loans.sort_as_loan(db, s["u"].id, _out(db, s, 50_000).id, action=LoanAction.lend, pot_id=s["food"].id, person="Ali")
    back = _in(db, s, 20_000)
    v = loans.sort_as_loan(db, s["u"].id, back.id, action=LoanAction.repay, pot_id=s["food"].id, loan_id=v.loan.id)
    v = loans.delete_payment(db, s["u"].id, v.loan.id, v.loan.payments[0].id)
    db.refresh(back)
    assert v.paid == 0 and back.status == TxnStatus.pending and loans.balances(db, s["u"].id) == []


def test_settle_up_payment_is_not_an_old_loan(db, setup):
    s = setup
    a = loans.create_loan(db, s["u"].id, direction=LoanDirection.lent, person="Malik", principal=30_000, started_at=T0)
    loans.create_loan(db, s["u"].id, direction=LoanDirection.borrowed, person="Malik", principal=10_000, started_at=T0)
    t = _in(db, s, 20_000, who="MALIK")
    loans.sort_as_loan(db, s["u"].id, t.id, action=LoanAction.settle, pot_id=s["food"].id, person_id=a.loan.person_id)
    assert loans.balances(db, s["u"].id) == []


def test_not_a_loan_removes_a_shop_and_sends_its_payments_back(db, setup):
    s = setup
    fee = _out(db, s, 35_000, who="GHULAM ISHAQ KHAN IN SWABI PK")
    v = loans.sort_as_loan(db, s["u"].id, fee.id, action=LoanAction.lend, pot_id=s["food"].id)
    loans.create_loan(db, s["u"].id, direction=LoanDirection.lent, person=v.loan.person, principal=1_000, started_at=T0)
    assert loans.clear_person(db, s["u"].id, v.loan.person_id) == 1
    db.refresh(fee)
    assert fee.status == TxnStatus.pending and loans.list_registered(db, s["u"].id) == []
    assert db.query(Person).count() == 0


def test_old_rows_can_be_added_to_someone_already_there(db, setup):
    s = setup
    hassan = loans.create_loan(db, s["u"].id, direction=LoanDirection.lent, person="Hassan Raza", principal=10_000, started_at=T0)
    old = _out(db, s, 2_000)
    ledger.assign_transaction(db, s["u"].id, old.id, Intent.loan_given, s["food"].id)   # sorted the old way
    assert loans.adopt_sorted_loans(db, s["u"].id, {old.id}, person_id=hassan.loan.person_id) == (1, 0, 0)
    assert {v.loan.person for v in loans.list_registered(db, s["u"].id)} == {"Hassan Raza"}
    assert db.query(Person).count() == 1


def test_old_repayment_with_no_loan_goes_back_to_review(db, setup):
    s = setup
    stray = _in(db, s, 45_000, who="Unknown")
    ledger.assign_transaction(db, s["u"].id, stray.id, Intent.loan_repayment, s["food"].id)
    assert loans.adopt_sorted_loans(db, s["u"].id, {stray.id}) == (0, 0, 1)
    db.refresh(stray)
    assert stray.status == TxnStatus.pending


def test_linked_person_cannot_be_cleared(db, setup):
    s = setup
    v = loans.create_loan(db, s["u"].id, direction=LoanDirection.lent, person="Malik", principal=1_000, started_at=T0)
    p = db.get(Person, v.loan.person_id)
    other = Person(user_id=s["u"].id, name="Me", name_key="me")
    db.add(other)
    db.flush()
    p.peer_person_id = other.id
    db.commit()
    with pytest.raises(ledger.InvalidOperation):
        loans.clear_person(db, s["u"].id, p.id)


def test_settled_outside_tally_zeroes_everything_with_a_person_without_touching_pots(db, setup):
    s = setup
    a = loans.create_loan(db, s["u"].id, direction=LoanDirection.lent, person="Hassan", principal=50_000, started_at=T0)
    loans.create_loan(db, s["u"].id, direction=LoanDirection.borrowed, person="Hassan", principal=20_000, started_at=T0)
    loans.add_payment(db, s["u"].id, a.loan.id, amount=10_000, paid_at=T0)
    before = ledger.balances(db, s["u"].id)
    assert loans.settle_offline(db, s["u"].id, a.loan.person_id) == 2
    views = loans.list_registered(db, s["u"].id)
    assert all(v.settled for v in views)
    assert {p.note for v in views for p in v.loan.payments if p.amount in (40_000, 20_000)} == {loans.OFFLINE_NOTE}
    after = ledger.balances(db, s["u"].id)
    assert (after.pots, after.accounts) == (before.pots, before.accounts)
    assert loans.settle_offline(db, s["u"].id, a.loan.person_id) == 0
