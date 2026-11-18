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
