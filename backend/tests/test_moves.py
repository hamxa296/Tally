"""Accounts for parts, and money to move between accounts (REQ-LED-14..16, REQ-REV-09, -10). SCL SC-10."""
from datetime import datetime, timezone

import pytest

from app.models import AccountKind, Direction, Intent, PotKind
from app.services import ledger, moves
from app.services.ledger import InvalidOperation
from app.services.splits import Part, split_transaction

T0 = datetime(2026, 11, 16, 9, 0, tzinfo=timezone.utc)


@pytest.fixture()
def w(db, user):
    nay = ledger.create_account(db, user.id, "NayaPay", AccountKind.wallet, 0)
    mez = ledger.create_account(db, user.id, "Meezan", AccountKind.bank, 0)
    rent = ledger.create_pot(db, user.id, "Rent", account_id=mez.id)
    food = ledger.create_pot(db, user.id, "Food", account_id=nay.id)
    loose = ledger.create_pot(db, user.id, "Loose")  # no home
    return dict(u=user, nay=nay, mez=mez, rent=rent, food=food, loose=loose)


def incoming(db, w, amount=13_000_00):
    t, _ = ledger.record_transaction(db, w["u"].id, w["nay"].id, amount, Direction.credit, T0, counterparty="Boss")
    return t


def bal(db, w, acct):
    return ledger.balances(db, w["u"].id).accounts[acct.id]


def test_sorting_into_a_pot_kept_elsewhere_creates_a_move_to_do(db, w):
    t = incoming(db, w)
    ledger.assign_transaction(db, w["u"].id, t.id, Intent.income, w["rent"].id)   # Rent lives in Meezan
    (m,) = moves.open_moves(db, w["u"].id)
    assert (m.from_account_id, m.to_account_id, m.amount) == (w["nay"].id, w["mez"].id, 13_000_00)
    assert bal(db, w, w["nay"]) == 13_000_00 and bal(db, w, w["mez"]) == 0   # nothing moved in the books yet


def test_pot_in_the_same_account_needs_no_move(db, w):
    ledger.assign_transaction(db, w["u"].id, incoming(db, w).id, Intent.income, w["food"].id)
    assert moves.open_moves(db, w["u"].id) == []


def test_i_have_moved_it_records_both_sides_and_trusts_the_user(db, w):
    ledger.assign_transaction(db, w["u"].id, incoming(db, w).id, Intent.income, w["rent"].id)
    (m,) = moves.open_moves(db, w["u"].id)
    moves.mark_done(db, w["u"].id, m.id)
    assert bal(db, w, w["nay"]) == 0 and bal(db, w, w["mez"]) == 13_000_00
    assert moves.open_moves(db, w["u"].id) == []
    ledger.check_invariant(db, w["u"].id)
    with pytest.raises(InvalidOperation, match="already"):
        moves.mark_done(db, w["u"].id, m.id)


def test_a_late_bank_alert_attaches_to_the_move_instead_of_counting_twice(db, w):
    ledger.assign_transaction(db, w["u"].id, incoming(db, w).id, Intent.income, w["rent"].id)
    (m,) = moves.open_moves(db, w["u"].id)
    moves.mark_done(db, w["u"].id, m.id)
    leg = ledger.adopt_transfer_leg(db, w["u"].id, w["mez"].id, 13_000_00, Direction.credit, datetime.now(timezone.utc), source="email:meezan",
                                    external_ref="ABC", counterparty="Nayapay", counterparty_id=None)
    assert leg is not None and bal(db, w, w["mez"]) == 13_000_00


def test_undoing_the_sort_drops_an_open_move(db, w):
    t = incoming(db, w)
    ledger.assign_transaction(db, w["u"].id, t.id, Intent.income, w["rent"].id)
    ledger.unassign_transaction(db, w["u"].id, t.id)
    assert moves.open_moves(db, w["u"].id) == []


def test_keep_in_account_for_now(db, w):
    t = incoming(db, w)
    unalloc = ledger.system_pot(db, w["u"].id, PotKind.unallocated)
    ledger.assign_transaction(db, w["u"].id, t.id, Intent.income, unalloc.id, to_account_id=w["mez"].id)
    assert [(m.to_account_id) for m in moves.open_moves(db, w["u"].id)] == [w["mez"].id]


def test_split_parts_take_their_pots_account_and_ask_when_it_is_unclear(db, w):
    t = incoming(db, w, 10_000_00)
    with pytest.raises(InvalidOperation, match="Choose which account part 2"):
        split_transaction(db, w["u"].id, t.id, [Part(6_000_00, Intent.income, w["rent"].id),
                                                Part(4_000_00, Intent.income, w["loose"].id)])
    with pytest.raises(InvalidOperation, match="kept in another account"):
        split_transaction(db, w["u"].id, t.id, [Part(6_000_00, Intent.income, w["rent"].id, account_id=w["nay"].id),
                                                Part(4_000_00, Intent.income, w["food"].id)])
    split_transaction(db, w["u"].id, t.id, [Part(6_000_00, Intent.income, w["rent"].id),
                                            Part(4_000_00, Intent.income, w["loose"].id, account_id=w["nay"].id)])
    (m,) = moves.open_moves(db, w["u"].id)       # only the Rent part is in the wrong account
    assert (m.to_account_id, m.amount) == (w["mez"].id, 6_000_00)


def test_with_one_account_everything_is_automatic(db, user):
    only = ledger.create_account(db, user.id, "Meezan", AccountKind.bank, 0)
    pot = ledger.create_pot(db, user.id, "Loose")
    other = ledger.create_pot(db, user.id, "Other")
    t, _ = ledger.record_transaction(db, user.id, only.id, 10_000, Direction.credit, T0, counterparty="X")
    split_transaction(db, user.id, t.id, [Part(6_000, Intent.income, pot.id), Part(4_000, Intent.income, other.id)])
    assert moves.open_moves(db, user.id) == []


def test_reallocation_cannot_exceed_the_pot_balance(db, w):
    ledger.assign_transaction(db, w["u"].id, incoming(db, w, 100_00).id, Intent.income, w["food"].id)
    with pytest.raises(InvalidOperation, match="holds"):
        ledger.reallocate(db, w["u"].id, w["food"].id, w["rent"].id, 101_00)
    ledger.reallocate(db, w["u"].id, w["food"].id, w["rent"].id, 100_00)


def test_reversal_needs_an_original(db, w):
    t = incoming(db, w, 5_00)
    with pytest.raises(InvalidOperation, match="needs the payment it cancels"):
        ledger.assign_transaction(db, w["u"].id, t.id, Intent.reversal)


def test_moving_pot_money_between_accounts_creates_a_move(db, w):
    ledger.assign_transaction(db, w["u"].id, incoming(db, w, 100_00).id, Intent.income, w["food"].id)   # Food in NayaPay
    ledger.reallocate(db, w["u"].id, w["food"].id, w["rent"].id, 40_00)                                     # Rent in Meezan
    (m,) = moves.open_moves(db, w["u"].id)
    assert (m.from_account_id, m.to_account_id, m.amount) == (w["nay"].id, w["mez"].id, 40_00)


# ---------------------------------------------------------------- alerts that came before "I've moved it"
def _now():
    return datetime.now(timezone.utc)


def _count(db, w):
    from app.models import Transaction, TxnStatus
    return db.query(Transaction).filter(Transaction.user_id == w["u"].id, Transaction.status != TxnStatus.discarded).count()


def _planned_move(db, w):
    ledger.assign_transaction(db, w["u"].id, incoming(db, w).id, Intent.income, w["rent"].id)
    (m,) = moves.open_moves(db, w["u"].id)
    return m


def test_alerts_already_in_review_become_the_move_instead_of_adding_two_more(db, w):
    m = _planned_move(db, w)
    out, _ = ledger.record_transaction(db, w["u"].id, w["nay"].id, 13_000_00, Direction.debit, _now(), counterparty="H.ARIF")
    inc, _ = ledger.record_transaction(db, w["u"].id, w["mez"].id, 13_000_00, Direction.credit, _now(), counterparty="H.ARIF")
    n = _count(db, w)
    moves.mark_done(db, w["u"].id, m.id)
    assert _count(db, w) == n
    db.refresh(out), db.refresh(inc)
    assert out.intent == inc.intent == Intent.own_transfer and out.related_txn_id == inc.id
    assert bal(db, w, w["nay"]) == 0 and bal(db, w, w["mez"]) == 13_000_00
    ledger.check_invariant(db, w["u"].id)


def test_alerts_already_paired_as_a_transfer_add_nothing(db, w):
    from app.services import ingest
    m = _planned_move(db, w)
    out, _ = ledger.record_transaction(db, w["u"].id, w["nay"].id, 13_000_00, Direction.debit, _now())
    inc, _ = ledger.record_transaction(db, w["u"].id, w["mez"].id, 13_000_00, Direction.credit, _now())
    assert ingest.pair_own_transfer(db, w["u"].id, inc) == out.id
    # The paired alerts are the move: the to-do closes by itself and nothing is added.
    db.refresh(m)
    assert m.done_at is not None and moves.open_moves(db, w["u"].id) == []
    assert bal(db, w, w["mez"]) == 13_000_00


def test_only_the_sending_alert_came_so_the_other_side_is_added(db, w):
    m = _planned_move(db, w)
    out, _ = ledger.record_transaction(db, w["u"].id, w["nay"].id, 13_000_00, Direction.debit, _now())
    moves.mark_done(db, w["u"].id, m.id)
    db.refresh(out)
    leg = db.get(type(out), out.related_txn_id)
    assert (leg.account_id, leg.source) == (w["mez"].id, ledger.TRANSFER_LEG_SOURCE)
    assert bal(db, w, w["mez"]) == 13_000_00 and bal(db, w, w["nay"]) == 0


def test_income_of_the_same_amount_is_never_taken_over(db, w):
    m = _planned_move(db, w)
    salary, _ = ledger.record_transaction(db, w["u"].id, w["mez"].id, 13_000_00, Direction.credit, _now(), counterparty="Payroll")
    ledger.assign_transaction(db, w["u"].id, salary.id, Intent.income, w["rent"].id)
    moves.mark_done(db, w["u"].id, m.id)
    db.refresh(salary)
    assert salary.intent == Intent.income and salary.related_txn_id is None


def test_late_alert_with_a_fee_attaches_and_the_fee_is_kept_apart(db, w):
    m = _planned_move(db, w)
    moves.mark_done(db, w["u"].id, m.id)
    leg = ledger.adopt_transfer_leg(db, w["u"].id, w["nay"].id, 13_000_00 + 15_00, Direction.debit, _now(),
                                    source="email:nayapay", external_ref="NP9", counterparty="Meezan",
                                    counterparty_id=None, fee=15_00)
    assert leg is not None and leg.amount == 13_000_00
    from app.models import Transaction, TxnStatus
    fee = db.query(Transaction).filter_by(user_id=w["u"].id, external_ref="NP9:fee").one()
    assert fee.amount == 15_00 and fee.status == TxnStatus.pending
    assert bal(db, w, w["nay"]) == -15_00   # the 13,000 left, plus the bank's fee


# ---------------------------------------------------------------- discarding from Review
def test_discard_takes_the_money_back_and_restore_puts_it_back(db, w):
    from app.models import TxnStatus
    t, _ = ledger.record_transaction(db, w["u"].id, w["nay"].id, 500_00, Direction.credit, _now(), counterparty="Test",
                                     source="email:nayapay", external_ref="NP-DUP")
    assert bal(db, w, w["nay"]) == 500_00
    ledger.discard_transaction(db, w["u"].id, t.id)
    assert t.status == TxnStatus.discarded and bal(db, w, w["nay"]) == 0
    ledger.check_invariant(db, w["u"].id)
    again, created = ledger.record_transaction(db, w["u"].id, w["nay"].id, 500_00, Direction.credit, t.occurred_at,
                                               counterparty="Test", source="email:nayapay", external_ref="NP-DUP")
    assert not created and again.id == t.id   # the same alert again is not added back
    ledger.restore_transaction(db, w["u"].id, t.id)
    assert t.status == TxnStatus.pending and bal(db, w, w["nay"]) == 500_00
    ledger.check_invariant(db, w["u"].id)


def test_only_transactions_in_review_can_be_discarded(db, w):
    t = incoming(db, w)
    ledger.assign_transaction(db, w["u"].id, t.id, Intent.income, w["food"].id)
    with pytest.raises(InvalidOperation, match="Review"):
        ledger.discard_transaction(db, w["u"].id, t.id)
