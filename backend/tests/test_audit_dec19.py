"""Audit, 19 Dec 2026: units of work nest, and linking a transfer can't count spent money twice."""
from datetime import timedelta

import pytest

from app.models import Direction, Intent, Pot
from app.services import ledger
from tests.test_pots_transfers_loans import T0, setup  # noqa: F401 - fixture


def test_nested_units_commit_once_and_roll_back_together(db, setup):
    s = setup
    pot_id = s["food"].id
    with pytest.raises(RuntimeError):
        with ledger.atomic(db):
            db.get(Pot, pot_id).name = "Renamed"
            with ledger.atomic(db):   # an inner step that succeeds is not saved on its own
                db.get(Pot, s["mess"].id).name = "Also renamed"
            raise RuntimeError("a later step fails")
    db.expire_all()
    assert db.get(Pot, pot_id).name == "Food"
    assert db.get(Pot, s["mess"].id).name == "Mess"
    assert db.info.get("atomic_depth", 0) == 0


def test_link_as_transfer_refuses_when_the_income_was_already_spent(db, setup):
    s = setup
    u = s["u"].id
    out, _ = ledger.record_transaction(db, u, s["meezan"].id, 400_000, Direction.debit, T0 + timedelta(hours=2))
    ledger.assign_transaction(db, u, out.id, Intent.purchase, s["mess"].id)
    inc, _ = ledger.record_transaction(db, u, s["naya"].id, 400_000, Direction.credit, T0 + timedelta(hours=2, seconds=30))
    ledger.assign_transaction(db, u, inc.id, Intent.income, s["food"].id)
    # Food spends almost everything, including what came in
    spend, _ = ledger.record_transaction(db, u, s["naya"].id, 1_300_000, Direction.debit, T0 + timedelta(hours=3))
    ledger.assign_transaction(db, u, spend.id, Intent.purchase, s["food"].id)
    before = ledger.balances(db, u).pots
    with pytest.raises(ledger.InvalidOperation, match="count that money twice"):
        ledger.link_as_transfer(db, u, out.id, inc.id)
    db.expire_all()
    assert ledger.balances(db, u).pots == before                   # nothing half done
    assert db.get(type(out), out.id).intent == Intent.purchase     # first side still sorted, not left in Review
    assert db.get(type(inc), inc.id).related_txn_id is None
