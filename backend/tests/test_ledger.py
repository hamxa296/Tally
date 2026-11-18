"""Ledger invariants and behaviours (SRS 4.2, 4.6, 4.8, 4.9, 4.10)."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.models import AccountKind, Direction, Intent, JournalEntry, PotKind, TxnStatus
from app.services import ledger
from tests.conftest import make_user

T0 = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)


@pytest.fixture()
def ws(db, user):
    """Feasibility Report A.1 example: three accounts, five pots, PKR 75,000."""
    a = ledger.create_account(db, user.id, "Account A", AccountKind.bank, 3_000_000, identifier="1111", as_of=T0)
    b = ledger.create_account(db, user.id, "Account B", AccountKind.wallet, 2_500_000, identifier="2222", as_of=T0)
    c = ledger.create_account(db, user.id, "Account C", AccountKind.bank, 2_000_000, identifier="3333", as_of=T0)
    unalloc = ledger.system_pot(db, user.id, PotKind.unallocated)
    pots = {}
    for name, amt, prot in [("Mess", 1_000_000, True), ("Education", 1_000_000, True), ("Clothing", 2_500_000, False),
                            ("Savings", 2_500_000, True), ("Everyday", 500_000, False)]:
        p = ledger.create_pot(db, user.id, name, protected=prot)
        ledger.reallocate(db, user.id, unalloc.id, p.id, amt)
        pots[name] = p
    return {"user": user, "a": a, "b": b, "c": c, "pots": pots, "unalloc": unalloc,
            "pending": ledger.system_pot(db, user.id, PotKind.pending)}


def bal(db, uid):
    b = ledger.balances(db, uid)
    assert b.total_accounts == b.total_pots  # REQ-LED-04 checked everywhere
    return b


def test_example_setup_balances(db, ws):
    b = bal(db, ws["user"].id)
    assert b.total_accounts == 7_500_000
    assert b.pots[ws["unalloc"].id] == 0
    assert b.pots[ws["pots"]["Everyday"].id] == 500_000


def test_purchase_reduces_account_and_pot(db, ws):
    uid = ws["user"].id
    txn, created = ledger.record_transaction(db, uid, ws["a"].id, 25_000, Direction.debit, T0 + timedelta(hours=1),
                                             counterparty="Cafe")
    assert created and txn.status == TxnStatus.pending
    b = bal(db, uid)
    assert b.accounts[ws["a"].id] == 2_975_000
    assert b.pots[ws["pending"].id] == -25_000
    ledger.assign_transaction(db, uid, txn.id, Intent.purchase, ws["pots"]["Everyday"].id)
    b = bal(db, uid)
    assert b.pots[ws["pending"].id] == 0
    assert b.pots[ws["pots"]["Everyday"].id] == 475_000  # FSR A.1: PKR 4,750


def test_own_transfer_changes_nothing_but_accounts(db, ws):
    uid = ws["user"].id
    before = bal(db, uid)
    ledger.transfer(db, uid, ws["a"].id, ws["c"].id, 200_000)
    after = bal(db, uid)
    assert after.total_accounts == before.total_accounts
    assert after.pots == before.pots
    assert after.accounts[ws["c"].id] == 2_200_000


def test_imported_own_transfer_legs_cancel_in_pending(db, ws):
    uid = ws["user"].id
    out, _ = ledger.record_transaction(db, uid, ws["a"].id, 200_000, Direction.debit, T0, counterparty="Self")
    inn, _ = ledger.record_transaction(db, uid, ws["c"].id, 200_000, Direction.credit, T0, counterparty="Self")
    for t in (out, inn):
        ledger.assign_transaction(db, uid, t.id, Intent.own_transfer)
    b = bal(db, uid)
    assert b.pots[ws["pending"].id] == 0
    assert b.total_accounts == 7_500_000


def test_reallocation_changes_no_account(db, ws):
    uid = ws["user"].id
    before = bal(db, uid)
    ledger.reallocate(db, uid, ws["pots"]["Clothing"].id, ws["pots"]["Everyday"].id, 100_000)
    after = bal(db, uid)
    assert after.accounts == before.accounts
    assert after.pots[ws["pots"]["Everyday"].id] == 600_000


def test_protected_pot_requires_confirmation(db, ws):
    uid = ws["user"].id
    savings, everyday = ws["pots"]["Savings"], ws["pots"]["Everyday"]
    before = bal(db, uid)
    with pytest.raises(ledger.ProtectedPotError) as exc:
        ledger.reallocate(db, uid, savings.id, everyday.id, 100_000)
    assert exc.value.balance_after == 2_400_000
    assert bal(db, uid).pots == before.pots  # nothing changed
    ledger.reallocate(db, uid, savings.id, everyday.id, 100_000, confirm_protected=True)
    assert bal(db, uid).pots[savings.id] == 2_400_000


def test_duplicate_alert_not_posted_twice(db, ws):
    uid = ws["user"].id
    t1, c1 = ledger.record_transaction(db, uid, ws["a"].id, 50_000, Direction.debit, T0, external_ref="FT123")
    t2, c2 = ledger.record_transaction(db, uid, ws["a"].id, 50_000, Direction.debit, T0, external_ref="ft123 ")
    assert c1 and not c2 and t1.id == t2.id
    assert bal(db, uid).accounts[ws["a"].id] == 2_950_000


def test_duplicate_without_reference_uses_content(db, ws):
    uid = ws["user"].id
    _, c1 = ledger.record_transaction(db, uid, ws["a"].id, 50_000, Direction.debit, T0, counterparty="Ali  Khan", source="email:meezan")
    _, c2 = ledger.record_transaction(db, uid, ws["a"].id, 50_000, Direction.debit, T0, counterparty="ali khan", source="email:meezan")
    _, c3 = ledger.record_transaction(db, uid, ws["a"].id, 50_000, Direction.debit, T0 + timedelta(minutes=5),
                                      counterparty="Ali Khan", source="email:meezan")
    assert c1 and not c2 and c3


def test_repeated_operation_id_is_idempotent(db, ws):
    uid = ws["user"].id
    e1 = ledger.transfer(db, uid, ws["a"].id, ws["b"].id, 10_000, operation_id="op-1")
    e2 = ledger.transfer(db, uid, ws["a"].id, ws["b"].id, 10_000, operation_id="op-1")
    assert e1.id == e2.id
    assert bal(db, uid).accounts[ws["a"].id] == 2_990_000


def test_reassign_is_reversible_and_journaled(db, ws):
    uid = ws["user"].id
    txn, _ = ledger.record_transaction(db, uid, ws["a"].id, 30_000, Direction.debit, T0)
    ledger.assign_transaction(db, uid, txn.id, Intent.purchase, ws["pots"]["Clothing"].id)
    ledger.reassign_transaction(db, uid, txn.id, Intent.purchase, ws["pots"]["Everyday"].id)
    b = bal(db, uid)
    assert b.pots[ws["pots"]["Clothing"].id] == 2_500_000
    assert b.pots[ws["pots"]["Everyday"].id] == 470_000
    kinds = [e.kind.value for e in db.scalars(select(JournalEntry).where(JournalEntry.transaction_id == txn.id)
                                              .order_by(JournalEntry.id))]
    assert kinds == ["transaction", "assignment", "reversal", "assignment"]


def test_entry_cannot_be_reversed_twice(db, ws):
    uid = ws["user"].id
    e = ledger.transfer(db, uid, ws["a"].id, ws["b"].id, 10_000)
    ledger.reverse_entry(db, uid, e.id)
    with pytest.raises(ledger.InvalidOperation):
        ledger.reverse_entry(db, uid, e.id)
    assert bal(db, uid).accounts[ws["a"].id] == 3_000_000


def test_preview_is_read_only(db, ws):
    uid = ws["user"].id
    n_before = db.scalar(select(func.count()).select_from(JournalEntry))
    before = bal(db, uid)
    p = ledger.preview_spend(db, uid, ws["pots"]["Clothing"].id, 300_000)
    assert p.pot_balance_after == 2_200_000
    assert p.available_total == 3_000_000  # Clothing + Everyday (protected pots excluded)
    assert bal(db, uid) == before
    assert db.scalar(select(func.count()).select_from(JournalEntry)) == n_before


def test_reconciliation_with_adjustment(db, ws):
    uid = ws["user"].id
    rec = ledger.reconcile(db, uid, ws["a"].id, 2_990_000, adjust=True)
    assert rec.recorded_balance == 3_000_000
    b = bal(db, uid)
    assert b.accounts[ws["a"].id] == 2_990_000
    assert b.pots[ws["unalloc"].id] == -10_000


def test_unbalanced_entry_is_refused(db, ws):
    uid = ws["user"].id
    with pytest.raises(ledger.InvariantViolation):
        with ledger.atomic(db):
            ledger._post(db, uid, "bad", ledger.EntryKind.adjustment, [(ws["a"].id, 100)], [(ws["unalloc"].id, 99)])
    bal(db, uid)


def test_other_users_data_is_not_found(db, ws):
    other = make_user(db, "b@example.com")
    with pytest.raises(ledger.NotFound):
        ledger.transfer(db, other.id, ws["a"].id, ws["b"].id, 100)
    with pytest.raises(ledger.NotFound):
        ledger.preview_spend(db, other.id, ws["pots"]["Everyday"].id, 100)


def test_delete_user_removes_everything(db, ws):
    uid = ws["user"].id
    ledger.record_transaction(db, uid, ws["a"].id, 1000, Direction.debit, T0)
    ledger.delete_user(db, uid)
    assert db.scalar(select(func.count()).select_from(JournalEntry)) == 0
